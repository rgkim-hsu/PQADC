# -*- coding: utf-8 -*-
"""
adrcheck.py — 탭 1 'ADR 문서 검증' (생성 없이, 이미 만들어진 ADR 1건의 의사결정 기록 품질을 판정)

목적
  어떤 LLM(또는 사람)이 만든 ADR 이든, 중간 의사결정의 매개체로 쓰기 전에 같은 관문으로 자동 검증한다.
  - 계측기·규칙은 논문 그대로: measure_signals.py(Q·S), rule_validator.py + 규칙 v1.0(C·hard), 정의 3.5 Acc(D)
  - 생성이 없으므로 PQADC 의 재시도·앙상블은 적용할 수 없고, V(불안정성)는 단일 문서에서 정의되지 않는다.
    관문 결과는 '통과 / 보완 요청 / 상향 위임(hard 위반)' 으로 귀결시키고 검토 큐(사람)가 확정한다.
  - 코드와의 대조(정적 분석)는 하지 않는다 — 그것은 탭 2(GitHub 폐쇄 루프)의 일이다.

형식 의존성
  Q 의 5요소와 S 는 논문 ADR 템플릿(| 상황 | … 표 행, ## …위험 절, # …분석 보고서)을 전제한다.
  다른 형식(Nygard·MADR·영문 머리)의 ADR 은 내용과 무관하게 형식 때문에 미달할 수 있으므로,
  기존 절을 템플릿 표 행으로 '옮기기만' 하는 형식 정규화본을 함께 계측해 형식 미준수와 내용 미달을 구분한다.
  정규화는 내용을 만들어 넣지 않는다(없는 요소는 빠진 채로 둔다).
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime
from pathlib import Path

from .config import RUNS_DIR

ADR_DIR = RUNS_DIR / "adr_inputs"
MAX_CHARS = 400_000

# ── 저장 ────────────────────────────────────────────────────────────────
def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def save(text: str, filename: str = "", origin: str = "") -> dict:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ValueError("빈 파일입니다")
    if len(text) > MAX_CHARS:
        raise ValueError("ADR 파일이 너무 큽니다 (40만 자 초과)")
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    for m in list_all():                      # 같은 본문은 한 번만 저장
        if m["sha256"] == sha:
            if origin and m.get("origin") != origin:
                m["origin"] = origin[:80]
                _write_meta(m["id"], m)
            return m
    stem = re.sub(r"[^0-9A-Za-z가-힣._-]+", "_", Path(filename or "ADR").stem)[:40] or "ADR"
    aid = datetime.now().strftime("%m%d%H%M%S") + "-" + uuid.uuid4().hex[:4]
    d = ADR_DIR / aid
    d.mkdir(parents=True, exist_ok=True)
    (d / "ADR.md").write_text(text, encoding="utf-8")
    fmt = detect_format(text)
    meta = {"id": aid, "name": stem, "file": filename or "ADR.md", "origin": (origin or "")[:80], "sha256": sha,
            "chars": len(text), "words": len(text.split()), "format": fmt["format"], "format_ko": fmt["label"],
            "n_items": len(items(text)), "at": _now()}
    _write_meta(aid, meta)
    return meta


def _write_meta(aid: str, meta: dict) -> None:
    (ADR_DIR / aid / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def load(aid: str) -> tuple[dict, str]:
    d = ADR_DIR / aid
    if not (d / "ADR.md").exists():
        raise FileNotFoundError(f"입력 ADR 없음: {aid}")
    return json.loads((d / "meta.json").read_text(encoding="utf-8")), (d / "ADR.md").read_text(encoding="utf-8")


def list_all() -> list[dict]:
    out = []
    if ADR_DIR.exists():
        for d in sorted(ADR_DIR.iterdir(), reverse=True):
            f = d / "meta.json"
            if f.exists():
                try:
                    out.append(json.loads(f.read_text(encoding="utf-8")))
                except Exception:
                    pass
    return out


# ── 항목·형식 ────────────────────────────────────────────────────────────
_ADR_HEAD = re.compile(r"^(#{1,4})\s*[^\w\n]*ADR[\s\-_#]?0*(\d{1,4})\s*[:：.\-–—)]?\s*(.*?)\s*$", re.M | re.I)

# 템플릿 5요소 ← 흔한 ADR 절 이름 (Nygard·MADR·Y-statement·국문)
FIELD_ALIASES = {
    "상황": ["상황", "맥락", "배경", "문제", "문제 정의", "context", "context and problem statement", "problem statement",
           "background", "problem", "issue", "situation", "forces"],
    "결정": ["결정", "결정 사항", "decision", "decision outcome", "chosen option", "outcome", "resolution"],
    "근거": ["근거", "이유", "결정 근거", "결정 동인", "rationale", "decision drivers", "justification", "reasons", "reasoning",
           "argument", "why"],
    "결과": ["결과", "영향", "결과 및 영향", "consequences", "implications", "impact", "positive consequences",
           "negative consequences", "effects"],
    "트레이드오프": ["트레이드오프", "트레이드 오프", "장단점", "대안", "고려한 대안", "검토한 대안", "trade-offs", "tradeoffs",
                "trade offs", "pros and cons", "pros and cons of the options", "considered options", "alternatives",
                "options considered"],
}
EN_LABEL = {"상황": "Context", "결정": "Decision", "근거": "Rationale", "결과": "Consequences", "트레이드오프": "Trade-offs"}
RISK_HEADS = ["위험", "리스크", "risk", "risks", "risk analysis"]
RISK_FIELD_MAP = {"설명": ["설명", "description", "desc"], "심각도": ["심각도", "severity", "impact"],
                  "발생 가능성": ["발생 가능성", "가능성", "likelihood", "probability"],
                  "대응 방안": ["대응 방안", "대응", "완화", "mitigation", "response", "countermeasure"]}


def _norm_key(s: str) -> str:
    s = re.sub(r"[*_`#>:：\[\]()（）0-9.]+", " ", s.lower())
    s = re.sub(r"[^\w가-힣\- ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _field_of(heading: str) -> str | None:
    """정확히 같은 별칭을 먼저, 없으면 가장 긴 별칭이 포함된 요소를 고른다 (Decision Drivers → 근거, Decision → 결정)."""
    k = _norm_key(heading)
    if not k:
        return None
    for f, al in FIELD_ALIASES.items():
        if k in al:
            return f
    best, blen = None, 0
    for f, al in FIELD_ALIASES.items():
        for a in al:
            if (k.startswith(a + " ") or k.endswith(" " + a) or (len(a) > 3 and a in k)) and len(a) > blen:
                best, blen = f, len(a)
    return best


def items(text: str) -> list[dict]:
    hs = list(_ADR_HEAD.finditer(text))
    if not hs:
        return [{"adr": "ADR-001", "no": 1, "title": _doc_title(text)[:120], "implicit": True}]
    return [{"adr": f"ADR-{int(m.group(2)):03d}", "no": int(m.group(2)), "title": (m.group(3) or "").strip()[:120]} for m in hs]


def _doc_title(text: str) -> str:
    t = re.search(r"^#\s+(.+)$", text, re.M)
    if t:
        return t.group(1).strip()
    first = next((l.strip() for l in text.splitlines() if l.strip()), "")
    first = re.sub(r"^(ADR[\s\-_#0-9]*[:：.\-–—)]?\s*)", "", first, flags=re.I).strip(" *#")
    return first if first and not first.startswith("**") else "(제목 없음)"


def hangul_ratio(text: str) -> float:
    letters = re.findall(r"[A-Za-z가-힣]", text)
    return sum(1 for c in letters if "가" <= c <= "힣") / len(letters) if letters else 0.0


def detect_format(text: str) -> dict:
    MS_like = {
        "h1_report": bool(re.search(r"^#\s+.*(아키텍처|분석 보고서)", text, re.M)),
        "adr_table": bool(re.search(r"^\|.*항목.*\|.*내용.*\|", text, re.M)),
        "five_rows": sum(1 for e in FIELD_ALIASES if re.search(rf"\|\s*\*{{0,2}}\s*{e}", text)),
    }
    heads = [h.group(2) for h in re.finditer(r"^(#{2,5})\s+(.+)$", text, re.M)]
    hf = {_field_of(h) for h in heads} - {None}
    bold = {_field_of(b) for b in re.findall(r"^\s*(?:[-*]\s*)?\*\*([^*\n]{2,40})\*\*\s*[:：]?", text, re.M)} - {None}
    if MS_like["adr_table"] and MS_like["five_rows"] >= 3:
        fmt, label = "thesis", "논문 템플릿 (| 항목 | 내용 | 표)"
    elif re.search(r"^#{2,4}\s*(considered options|decision drivers|decision outcome)", text, re.M | re.I):
        fmt, label = "madr", "MADR (Decision Drivers·Considered Options·Decision Outcome)"
    elif len(hf) >= 2:
        fmt, label = "sections", "절 머리 형식 (Context/Decision/Consequences 계열 · Nygard 등)"
    elif len(bold) >= 2:
        fmt, label = "bold", "굵은 글씨 라벨 형식 (**Context**: …)"
    else:
        fmt, label = "unknown", "인식하지 못한 형식 (자유 서술)"
    return {"format": fmt, "label": label, "checks": MS_like, "fields_by_heading": sorted(hf), "fields_by_bold": sorted(bold)}


def _cell(s: str) -> str:
    s = re.sub(r"\n{2,}", "\n", s.strip())
    s = re.sub(r"^\s*[-*]\s+", "• ", s, flags=re.M)
    return s.replace("|", "／").replace("\n", "<br>")[:2000]


def _blocks(body: str) -> list[tuple[str, str]]:
    """ADR 한 항목 본문을 (머리, 내용) 블록으로 나눈다 — 절 머리(##~#####) 또는 줄머리 굵은 라벨."""
    pat = re.compile(r"^(?:#{2,6}\s+(?P<h>.+?)\s*$|\s*(?:[-*]\s*)?\*\*(?P<b>[^*\n]{2,40})\*\*\s*[:：]?\s*(?P<rest>.*)$)", re.M)
    out, last, cur_h, pre = [], 0, None, ""
    for m in pat.finditer(body):
        seg = body[last:m.start()]
        if cur_h is None:
            pre += seg
        else:
            out[-1] = (out[-1][0], out[-1][1] + seg)
        h = m.group("h") or m.group("b")
        out.append((h.strip(), (m.group("rest") or "") + "\n" if m.group("b") else ""))
        cur_h = h
        last = m.end()
    if cur_h is None:
        pre += body[last:]
    else:
        out[-1] = (out[-1][0], out[-1][1] + body[last:])
    if pre.strip():
        out.insert(0, ("", pre))
    return out


def normalize(text: str) -> dict:
    """형식 정규화: 기존 절의 내용을 템플릿 표 행·위험 절로 옮긴다. 없는 요소는 만들지 않는다."""
    if detect_format(text)["format"] == "thesis":
        return {"text": text, "changed": False, "moves": [], "missing": {}}
    title = _doc_title(text)
    title = "입력 ADR" if title == "(제목 없음)" else title
    hs = list(_ADR_HEAD.finditer(text))
    spans = ([(m, m.end(), hs[i + 1].start() if i + 1 < len(hs) else len(text)) for i, m in enumerate(hs)]
             if hs else [(None, (title and re.search(r"^#\s+.+$", text, re.M).end()) if re.search(r"^#\s+.+$", text, re.M) else 0, len(text))])
    bare_title = re.sub(r"^(아키텍처 분석 보고서\s*[:：]\s*)", "", title)
    lines = [f"# 아키텍처 분석 보고서: {bare_title}", ""]
    moves, missing, risks = [], {}, []
    for m, s, e in spans:
        no = int(m.group(2)) if m else 1
        head = (m.group(3) or "").strip() if m else title
        fields: dict[str, list[str]] = {}
        for h, body in _blocks(text[s:e]):
            f = _field_of(h) if h else None
            if h and _norm_key(h) in RISK_HEADS or (h and any(_norm_key(h).startswith(r) for r in RISK_HEADS)):
                risks.append(body)
                moves.append({"adr": f"ADR-{no:03d}", "from": h, "to": "위험 절"})
                continue
            if f:
                fields.setdefault(f, []).append(body)
                moves.append({"adr": f"ADR-{no:03d}", "from": h, "to": f})
        lines += [f"## ADR-{no:03d}: {head}", "", "| 항목 | 내용 |", "|---|---|"]
        for f in FIELD_ALIASES:
            if fields.get(f) and any(x.strip() for x in fields[f]):
                lines.append(f"| **{f}({EN_LABEL[f]})** | {_cell(chr(10).join(fields[f]))} |")
        missing[f"ADR-{no:03d}"] = [f for f in FIELD_ALIASES if not (fields.get(f) and any(x.strip() for x in fields[f]))]
        lines.append("")
    # 문서 끝의 위험 절(항목 밖)도 옮긴다
    tail_risk = re.search(r"^(#{1,3})\s*[^\n]*(위험|리스크|risks?\b)[^\n]*$", text, re.M | re.I)
    if tail_risk and not risks:
        nxt = re.search(rf"^#{{1,{len(tail_risk.group(1))}}}\s", text[tail_risk.end():], re.M)
        risks.append(text[tail_risk.end(): tail_risk.end() + (nxt.start() if nxt else len(text))])
        moves.append({"adr": "-", "from": tail_risk.group(0).strip("# ").strip(), "to": "위험 절"})
    if risks:
        lines += ["## 위험 분석", ""]
        n = 0
        for body in risks:
            subs = _blocks(body)
            named = [(h, b) for h, b in subs if h and not any(_norm_key(h) == a for al in RISK_FIELD_MAP.values() for a in al)]
            if not named:   # 번호 목록 '1. 제목' 을 항목으로
                for mm in re.finditer(r"^\s*\d+[.)]\s+(.+)$", body, re.M):
                    n += 1
                    lines.append(f"### {n}. {mm.group(1).strip()}")
                continue
            for h, b in named:
                n += 1
                rh = re.sub(r"^[0-9.)\s]+", "", h)
                lines.append(f"### {n}. {rh}")
                for fk, al in RISK_FIELD_MAP.items():
                    mm = re.search(rf"\*\*\s*({'|'.join(map(re.escape, al))})\s*\*\*\s*[:：]?\s*(.+)", b, re.I)
                    if mm:
                        lines.append(f"- **{fk}**: {mm.group(2).strip()}")
                lines.append("")
    return {"text": "\n".join(lines).rstrip() + "\n", "changed": True, "moves": moves, "missing": missing}


# ── 판정 ────────────────────────────────────────────────────────────────
S_KO = {"h1_report": "보고서 제목(# …아키텍처/분석 보고서)", "adr_section": "ADR 절(## ADR…)", "adr_table": "ADR 표(| 항목 | 내용 |)",
        "risk_section": "위험 절(## …위험)", "risk_count_5": "위험 항목 5개 이상(### n.)"}


def verdict(sig: dict, acc: dict, tau: dict, sig_norm: dict | None = None, acc_norm: dict | None = None,
            basis: str = "raw", hangul: float | None = None) -> dict:
    """관문 귀결: pass(통과) / revise(보완 요청) / escalate_hard(상향 위임). 미달 사유를 형식·분량·의미로 나눈다."""
    use_sig, use_acc = (sig_norm, acc_norm) if basis == "norm" and sig_norm else (sig, acc)
    reasons = []
    if not use_acc["Q_ok"]:
        # Q = 0.5·풍부도 + 0.5·5요소 비율 — 미달 원인을 구성(5요소)과 분량(풍부도)으로 나눈다
        fe, rich = use_sig["five_elements"], use_sig["richness"]
        fe_norm = sig_norm["five_elements"] if (sig_norm and basis == "raw") else fe
        head = f"Q {use_sig['Q']:.3f} < τ_Q {tau['tau_Q']:.3f}"
        if fe < 5:
            if fe_norm > fe:
                reasons.append({"signal": "Q", "kind": "형식", "msg": f"{head} — 5요소 표 행 {fe}/5 (형식 정규화 시 {fe_norm}/5: 요소는 있으나 템플릿 표 행이 아님)"})
            if fe_norm < 5:
                reasons.append({"signal": "Q", "kind": "내용", "msg": f"{head} — 의사결정 5요소 중 {5 - fe_norm}개가 문서에 없음 (상황·결정·근거·결과·트레이드오프)"})
        if rich < 1.0:
            reasons.append({"signal": "Q", "kind": "분량", "msg": f"{head} — 풍부도 {rich:.2f} (단어 {use_sig['words']} / W_ref, 기준 문서 대비 서술 분량 부족)"})
    if not use_acc["S_ok"]:
        fails = [S_KO[k] for k, v in use_sig["s_checks"].items() if not v]
        reasons.append({"signal": "S", "kind": "형식", "msg": f"S {use_sig['S']:.3f} < τ_S {tau['tau_S']:.3f} — 미충족: " + ", ".join(fails)})
    if not use_acc["C_ok"]:
        vids = ", ".join(v.get("rule_id") or v.get("id") or "?" for v in use_sig.get("violations") or [])
        reasons.append({"signal": "C", "kind": "의미", "msg": f"C {use_sig['C']:.3f} < τ_C {tau['tau_C']:.3f} — 위반 규칙 {vids or '–'}"})
    if use_sig["hard"]:
        path, label = "escalate_hard", "상향 위임 (hard 위반 — 사람 검토 필수)"
    elif all(use_acc.values()):
        path, label = "pass", "통과 (수용 조건 Acc(D)=1)"
    else:
        path, label = "revise", "보완 요청 (수용 조건 미달)"
    format_only = (basis == "raw" and sig_norm is not None and acc_norm is not None and not all(acc.values())
                   and all(acc_norm.values()) and not sig["hard"])
    notes = []
    if sig["n_applicable"] == 0:
        notes.append("의미 규칙 v1.0 이 하나도 적용되지 않음 — C=1.0 은 정의상 값일 뿐 의미 검증 근거가 없음(스마트팜 IoT 도메인 규칙)")
    elif sig["n_applicable"] <= 2:
        notes.append(f"적용 규칙 {sig['n_applicable']}개 — C 는 거친 값(부록 6, 분모 2~6)")
    notes.append("V(불안정성)는 같은 입력의 반복 생성이 있어야 정의되므로 단일 입력 ADR 에는 적용하지 않음")
    if hangul is not None and hangul < 0.3:
        notes.append(f"본문 한글 비율 {hangul:.0%} — 의미 규칙 v1.0 의 트리거·요구 어휘가 국문이라 영문 ADR 의 C 는 근거가 약함")
    return {"path": path, "label": label, "reasons": reasons, "format_only": format_only, "basis": basis, "notes": notes}


def report_md(meta: dict, fmt: dict, sig: dict, acc: dict, tau: dict, v: dict, sig_norm: dict | None, norm: dict | None,
              review: dict, m_label: str, run_id: str) -> str:
    ck = lambda b: "충족" if b else "미달"
    L = [f"# ADR 문서 검증 보고서 — {meta.get('name')}", "",
         f"- 실행: {run_id} · {_now()}", f"- 입력: {meta.get('file')} · sha256 {meta['sha256'][:16]} · {meta['chars']:,}자"
         + (f" · 출처 {meta['origin']}" if meta.get("origin") else ""),
         f"- 형식: {fmt['label']}", f"- 임계값: {m_label} τ* 작동점 (τ_Q {tau['tau_Q']:.4f} · τ_S {tau['tau_S']:.4f} · τ_C {tau['tau_C']:.4f})"
         " — 논문 생성 풀에서 정한 값을 입력 ADR 에 외삽 적용", "",
         "## 관문 판정", "", f"**{v['label']}**" + (" — 형식 정규화본은 통과(형식 미준수가 원인)" if v["format_only"] else ""), ""]
    for r in v["reasons"]:
        L.append(f"- [{r['kind']}] {r['msg']}")
    L += ["", "## 신호", "", "| 신호 | 원문 계측 | 판정 |" + (" 형식 정규화본 |" if sig_norm else ""), "|---|---|---|" + ("---|" if sig_norm else "")]
    for k in ("Q", "S", "C"):
        L.append(f"| {k} | {sig[k]:.4f} | {ck(acc[k + '_ok'])} |" + (f" {sig_norm[k]:.4f} |" if sig_norm else ""))
    L.append(f"| hard | {'위반' if sig['hard'] else '없음'} | {ck(acc['hard_ok'])} |" + (f" {'위반' if sig_norm['hard'] else '없음'} |" if sig_norm else ""))
    L += ["", f"의미 규칙 v1.0: 적용 {sig['n_applicable']} · 통과 {sig['n_valid']}"]
    for r in sig.get("rules_applied") or []:
        L.append(f"- {r['id']} ({r['severity']}) {'통과' if r['passed'] else '위반'} — {r['description']}")
    if norm and norm.get("changed"):
        L += ["", "## 형식 정규화 (내용 생성 없음)", ""]
        for a, ms in (norm.get("missing") or {}).items():
            if ms:
                L.append(f"- {a}: 원문에 없는 요소 — {', '.join(ms)}")
    L += ["", "## 유의", ""] + [f"- {n}" for n in v["notes"]] + [
        "- 이 검증은 문서에 기록된 의사결정의 품질(형식·분량·의미 규칙)만 본다. 결정이 코드에서 지켜지는지는 탭 2(정적 분석 대조)에서 확인한다.", "",
        "## 검토", "", f"- 결과: {review.get('decision')}" + (f" · 의견: {review.get('note')}" if review.get("note") else "")]
    return "\n".join(L) + "\n"
