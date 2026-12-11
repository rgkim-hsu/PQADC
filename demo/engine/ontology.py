# -*- coding: utf-8 -*-
"""온톨로지 계층: 구조 검색(SPARQL)과 SPARQL 근거 조회. 2026-11-23 추가.

- 구조 검색: 문서의 보조 텍스트에서 SAREF4AGRI 개념을 인식하고 SPARQL로 조회해 프롬프트의 제약 섹션을 만든다
  (논문 제3장 제5절 2항, 그림 5-2의 ② 컨텍스트 구성).
- SPARQL 근거 조회: 관계 규칙(R01~R03)의 판정에서 잡힌 주체, 대상, 관계가 온톨로지에 선언된 항목인지 조회해
  근거 여부를 기록한다(표 4-1의 SPARQL 질의기). 규칙의 적용, 통과, C, hard 판정은 바꾸지 않는다.
rdflib 가 없거나 온톨로지 파일을 읽지 못하면 두 기능을 끄고 사유만 알린다(나머지 동작은 그대로).
"""
from __future__ import annotations
import sys, threading
from .config import CFG, DATA_DIR

_DIR = DATA_DIR / "structure_search"
_TTL = _DIR / "saref4agri_v1.1.2.ttl"
_lock = threading.RLock()
_st: dict = {"loaded": False, "ss": None, "rc": None, "err": None}


def _load() -> None:
    with _lock:
        if _st["loaded"]:
            return
        _st["loaded"] = True
        try:
            if str(_DIR) not in sys.path:
                sys.path.insert(0, str(_DIR))
            import structure_search, sparql_rule_check  # noqa: E402
            _st["ss"] = structure_search.StructureSearch(str(_TTL))
            _st["rc"] = sparql_rule_check.SparqlRuleCheck(str(_TTL))
        except Exception as e:  # rdflib 미설치, 파일 없음 등
            _st["err"] = f"{type(e).__name__}: {e}"[:200]


def status() -> str:
    _load()
    if _st["err"]:
        return "사용 안 함 (" + _st["err"] + ")"
    return "준비됨 (SAREF4AGRI V1.1.2, 트리플 %d개, sha256 %s)" % (len(_st["ss"].g), _st["ss"].sha256[:16])


def info() -> dict:
    """실행 기록에 남길 버전 식별자. 온톨로지 파일의 해시와 rdflib 판본이 없으면 근거 조회 결과를 재현할 수 없다(논문 제3장 제5절)."""
    _load()
    out = {"status": status(), "file": _TTL.name, "ttl_sha256": None, "triples": None, "rdflib": None,
           "grounding_error": _st.get("g_err")}
    if _st["ss"] is not None:
        out.update(ttl_sha256=_st["ss"].sha256, triples=len(_st["ss"].g))
        try:
            import rdflib
            out["rdflib"] = rdflib.__version__
        except Exception:
            pass
    return out


def injects() -> bool:
    """구조 검색의 제약 섹션이 LIVE 생성 프롬프트에 실제로 들어가는가(설정이 켜져 있고 쓸 수 있을 때)."""
    return bool(CFG.get("structure_search", False)) and enabled()


def enabled() -> bool:
    _load()
    return _st["ss"] is not None


def constraint_section(text: str) -> dict | None:
    """구조 검색 결과. 기본은 꺼져 있다(생성에는 온톨로지를 넣지 않는다). 설정에서 켜지 않았거나 쓸 수 없으면 None. section 이 빈 문자열이면 인식된 개념이 없다는 뜻이다."""
    if not CFG.get("structure_search", False) or not enabled():
        return None
    with _lock:
        try:
            r = _st["ss"].search(text or "")
        except Exception as e:
            return {"section": "", "entities": [], "n_lines": 0, "error": str(e)[:200]}
    return {"section": r["section"] if r["lines"] else "", "entities": [[c, h] for c, h in r["entities"]],
            "n_lines": len(r["lines"]), "lines": r["lines"]}


def _why(rc, M, x: dict) -> tuple[str | None, str]:
    """근거가 없는 판정의 사유. 반환: (사유 코드, 화면에 보일 설명). 세 경우를 구분한다.
      relation_undeclared  관계 속성이 불러온 온톨로지 파일에 선언되어 있지 않다
      subject / object     문서에서 잡힌 주체(대상) 어휘 가운데 온톨로지 항목에 닿는 것이 없다
                           (대응 IRI 를 두지 않은 어휘이거나, 대응 항목이 속성(saref:Property) 계열이 아니다)"""
    if x["grounded"]:
        return None, ""
    code, parts = None, []
    if not x["relation_declared"]:
        code = "relation_undeclared"
        msg = f"관계 {x['relation_iri']} 가 불러온 온톨로지 파일({_TTL.name} 한 개)에 선언되어 있지 않음"
        if any(k in str(x["relation_iri"]) for k in ("consistsOf", "hasPart")):
            alts = rc.composition_properties()
            if alts:
                msg += " · 이 파일에 선언된 구성 관계: " + ", ".join(alts)
        parts.append(msg)
    for role, ko in (("subject", "주체"), ("object", "대상")):
        terms = x[role]
        if any(t["grounded"] for t in terms):
            continue
        code = code or role
        seg, nomap = [], []
        for t in terms:
            if not t["iri"]:
                if t["term"] not in nomap:
                    nomap.append(t["term"])
                continue
            lk = rc.lookup(t["iri"])
            if not lk["declared"]:
                seg.append(f"{t['term']} → {t['iri']} 선언 없음")
            elif role == "object" and x["id"] in M.EXPECT_OBJECT_PROPERTY_KIND and not lk["property_kind"]:
                seg.append(f"{t['term']} → {t['iri']} 는 속성(saref:Property) 계열이 아님")
        if nomap:
            seg.insert(0, "대응 IRI 를 두지 않은 어휘 " + ", ".join(nomap))
        parts.append(f"{ko}: " + (" / ".join(seg) if seg else "근거 있는 어휘 없음"))
    return code, " · ".join(parts)


def grounding(text: str, rules: list[dict]) -> dict:
    """관계 규칙별 온톨로지 근거. {규칙 ID: {grounded, relation_iri, relation_declared, subject, object, reason, detail}}
    reason, detail 은 근거가 없을 때의 사유다(_why). 규칙의 적용, 통과, C, hard 판정에는 쓰지 않는다."""
    if not enabled() or _st["rc"] is None:
        return {}
    rc = _st["rc"]
    with _lock:
        try:
            import sparql_rule_check as M
            # 관계 속성 대응(RULE_RELATION)이 없는 관계 규칙은 질의기에 넘기지 않는다(넘기면 예외로 다른 규칙의 근거까지 사라진다)
            known = [r for r in rules if r.get("type") != "relation" or r.get("id") in M.RULE_RELATION]
            out = {}
            for x in rc.document_report(text or "", known):
                code, detail = _why(rc, M, x)
                out[x["id"]] = {"grounded": x["grounded"], "relation_iri": x["relation_iri"], "relation_declared": x["relation_declared"],
                                "subject": [t for t in x["subject"] if t["grounded"]], "object": [t for t in x["object"] if t["grounded"]],
                                "reason": code, "detail": detail}
            for r in rules:
                if r.get("type") == "relation" and r.get("id") not in M.RULE_RELATION:
                    out[r["id"]] = {"grounded": False, "relation_iri": None, "relation_declared": False, "subject": [], "object": [],
                                    "reason": "rule_unmapped", "detail": "이 규칙에 대응하는 관계 속성이 정해져 있지 않음 (sparql_rule_check.RULE_RELATION)"}
            _st["g_err"] = None
            return out
        except Exception as e:      # 근거 조회가 실패해도 판정은 그대로 진행한다. 사유는 info() 에 남긴다
            _st["g_err"] = f"{type(e).__name__}: {e}"[:200]
            return {}
