# -*- coding: utf-8 -*-
"""보정 프로파일: 임계값(τ)과 W_ref 가 어떤 실행 환경의 산출물에서 나왔는지 기록하고,
LIVE 생성의 판정에 쓸 프로파일을 현재 실행 환경과 대조해 고른다. (2026-11-10)

배경: 임계값은 실험 시점(2026-07) 생성 풀에서 산출하였다. 같은 모델 파일이라도 Ollama 런타임이
갱신되면 출력 길이와 형식이 달라져(2026-11-09 Gemma: 769 → 548단어) 실험 시점 임계값과 어긋난다.
- 풀 재생(실험 기록 재생)과 입력 ADR 검증: 항상 논문 기준(rq2_202607). 논문 수치와 같다.
- LIVE: 서버 버전, 모델 식별자, think 설정(과 프로파일에 기록이 있으면 규칙 세트 지문)이 모두 일치하는 현행 프로파일이 있으면 그것을 쓰고,
  없으면 논문 기준으로 판정하되 '미보정'으로 표시한다.
프로파일 파일: scripts/calibration_profiles.json (scripts/calibrate_anchor.py 가 현행 프로파일을 추가한다. 절차: 보정_운영가이드.md).
"""
from __future__ import annotations

import hashlib
import json
import time

from . import core, ontology, sysinfo
from .config import CFG, DATA_DIR, DEMO_DIR

PROFILE_PATH = DEMO_DIR / "scripts" / "calibration_profiles.json"
RQ2 = "rq2_202607"
_ENV = {"t": 0.0, "v": None}


def profiles() -> dict:
    try:
        return json.loads(PROFILE_PATH.read_text(encoding="utf-8")).get("profiles", {})
    except Exception:
        return {}


def rules_sha16() -> str | None:
    """판정에 쓰는 규칙 세트의 지문. 프로파일을 만든 뒤 규칙을 고치면 τ_C 가 어긋나므로 대조한다."""
    try:
        return hashlib.sha256((DATA_DIR / "rules" / "rules_v1.0.yaml").read_bytes()).hexdigest()[:16]
    except Exception:
        return None


def think_for(family: str):
    """LIVE 호출에 보낼 think 값. None 이면 보내지 않는다(런타임 기본값)."""
    v = (CFG.get("think") or {}).get(family)
    return None if v is None else bool(v)


def env(max_age: float = 20.0) -> dict:
    """현재 실행 환경: Ollama 서버 버전과 모델 식별자(ollama list 의 ID)."""
    if _ENV["v"] is not None and time.time() - _ENV["t"] < max_age:
        return _ENV["v"]
    out = {"ollama_server": None, "model_ids": {}, "ok": False}
    try:
        out["ollama_server"] = sysinfo._get("/api/version").get("version")
        tags = {m["name"]: m for m in sysinfo._get("/api/tags").get("models", [])}
        for fam, tag in CFG["models"].items():
            out["model_ids"][tag] = (tags.get(tag, {}).get("digest") or "")[:12] or None
        out["ok"] = True
    except Exception as e:  # Ollama 미기동 등
        out["error"] = str(e)[:160]
    _ENV.update(t=time.time(), v=out)
    return out


def _rq2(m: str, note: str = "", env_match: bool = True) -> dict:
    return {"name": RQ2, "label": "논문 기준 (RQ2 풀, 2026-07)", "w_ref": core.w_ref(),
            "tau": core.thresholds(m, CFG["mult_S"], CFG["mult_V"]), "env_match": env_match, "note": note}


def mismatches(prof: dict, m: str, e: dict) -> list[str]:
    """프로파일과 현재 환경이 어긋나는 항목(없으면 빈 목록)."""
    bad = []
    rt = prof.get("runtime") or {}
    if rt.get("ollama_server") != e.get("ollama_server"):
        bad.append(f"Ollama 서버 {rt.get('ollama_server') or '기록 없음'} ≠ {e.get('ollama_server')}")
    ids = prof.get("model_ids") or {}
    for fam, tag in CFG["models"].items():
        if ids.get(tag) != e["model_ids"].get(tag):
            bad.append(f"{fam} 식별자 {ids.get(tag) or '기록 없음'} ≠ {e['model_ids'].get(tag)}")
    pt = (rt.get("think") or {}).get(m)
    if pt != think_for(m):
        bad.append(f"{m} think 프로파일 {pt} ≠ 설정 {think_for(m)}")
    want = (prof.get("fingerprint") or {}).get("rules_sha16")      # 2026-11-10 이후 프로파일에만 있다
    if want and want != rules_sha16():
        bad.append(f"규칙 세트 지문 {want} ≠ {rules_sha16()}")
    # 구조 검색(제약 섹션 주입)을 켜면 프롬프트가 달라진다. 프로파일에 기록이 없으면 주입 없이 만든 것으로 본다
    ss_prof = bool((prof.get("fingerprint") or {}).get("structure_search", False))
    ss_now = ontology.injects()
    if ss_prof != ss_now:
        bad.append(f"구조 검색(제약 섹션 주입) 프로파일 {'켬' if ss_prof else '끔'} ≠ 현재 설정 {'켬' if ss_now else '끔'}")
    return bad


def select(mode: str, m: str) -> dict:
    """판정에 쓸 프로파일. mode: 'live' | 'pool' | 'input'."""
    if mode != "live":
        return _rq2(m, "실험 기록 재생: 실험 시점 산출물과 실험 시점 임계값")
    want = CFG.get("calibration_profile", "auto")
    if want == RQ2:
        return _rq2(m, "설정에서 논문 기준을 지정함. 현재 실행 환경의 산출물과 어긋날 수 있다", env_match=False)
    e = env()
    if not e.get("ok"):
        return _rq2(m, "실행 환경을 조회하지 못해 논문 기준으로 판정(미보정)", env_match=False)
    cands = {k: v for k, v in profiles().items() if k != RQ2 and (want == "auto" or k == want)}
    why = []
    for name in sorted(cands, reverse=True):          # 이름에 날짜가 있으므로 최신부터
        p = cands[name]
        bad = mismatches(p, m, e)
        pm = (p.get("models") or {}).get(m)
        if not bad and pm:
            tau = {k: float(pm[k]) for k in ("tau_Q", "tau_S", "tau_C", "tau_V")}
            return {"name": name, "label": p.get("label", name), "w_ref": float(p["w_ref"]), "tau": tau,
                    "env_match": True, "note": p.get("source", ""), "env": e}
        why.append(f"{name}: " + "; ".join(bad or ["이 모델의 임계값 없음"]))
    r = _rq2(m, "현재 실행 환경과 일치하는 보정 프로파일이 없어 논문 기준으로 판정(미보정). " + " / ".join(why),
             env_match=False)
    r["env"] = e
    return r


# ── 탭 2 (GitHub 폐쇄 루프) 전용 프로파일 ─────────────────────────────────────
# 탭 2 는 README 프롬프트(generate_rq5_b1_pool.PROMPT)와 qwen 단일 계열로 생성하므로 산출물의 길이·형식이 탭 1 과 다르다.
# 그래서 프로파일을 따로 둔다(calibration_profiles.json 의 'profiles_tab2'). 만드는 것은 scripts/calibrate_tab2.py.
#   - 실험 기록 재생과 모드 B(입력 ADR): 항상 논문 기준(RQ5 생성 풀 재산출, 부록 7)
#   - LIVE 생성: 실행 환경과 생성 조건 지문이 모두 일치하는 탭 2 프로파일이 있으면 그 τ·W_ref, 없으면 논문 기준 + '미보정'
TAB2_BASE = "rq5_pool"
TAB2_FAMILY = "qwen"


def profiles_tab2() -> dict:
    try:
        return json.loads(PROFILE_PATH.read_text(encoding="utf-8")).get("profiles_tab2", {})
    except Exception:
        return {}


def tab2_fingerprint(prompt: str, options: dict, ctx_limit: int) -> dict:
    """탭 2 생성 조건의 지문. 프로파일을 만든 뒤 프롬프트·생성 옵션·규칙을 고치면 τ 가 어긋나므로 대조한다."""
    return {"rules_sha16": rules_sha16(), "prompt_sha16": hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16],
            "options": dict(options), "ctx_limit": int(ctx_limit)}


def mismatches_tab2(prof: dict, e: dict, fp: dict) -> list[str]:
    bad = []
    rt = prof.get("runtime") or {}
    if rt.get("ollama_server") != e.get("ollama_server"):
        bad.append(f"Ollama 서버 {rt.get('ollama_server') or '기록 없음'} ≠ {e.get('ollama_server')}")
    tag = CFG["models"][TAB2_FAMILY]
    have = (e.get("model_ids") or {}).get(tag)
    want = (prof.get("model_ids") or {}).get(tag)
    if want != have:
        bad.append(f"{TAB2_FAMILY} 식별자 {want or '기록 없음'} ≠ {have}")
    pf = prof.get("fingerprint") or {}
    for k, label in (("rules_sha16", "규칙 세트 지문"), ("prompt_sha16", "프롬프트 지문"), ("options", "생성 옵션"),
                     ("ctx_limit", "컨텍스트 한도")):
        if pf.get(k) != fp.get(k):
            bad.append(f"{label} {pf.get(k)} ≠ {fp.get(k)}")
    return bad


def select_tab2(mode: str, base_tau: dict, base_w_ref: float, fp: dict) -> dict:
    """탭 2 판정에 쓸 임계값. mode: 'live'(README 로 생성) | 그 밖(실험 기록 재생·입력 ADR)."""
    def base(note: str, env_match: bool, **kw) -> dict:
        return {"name": TAB2_BASE, "label": "논문 기준 (RQ5 생성 풀 재산출, 부록 7)", "w_ref": float(base_w_ref),
                "tau": {k: float(v) for k, v in base_tau.items()}, "env_match": env_match, "note": note, **kw}

    if mode != "live":
        return base("실험 기록 재생·입력 ADR: 실험 시점 임계값", True)
    want = CFG.get("calibration_profile_tab2", "auto")
    if want == TAB2_BASE:
        return base("설정에서 논문 기준을 지정함. 현재 실행 환경의 산출물과 어긋날 수 있다(미보정)", False)
    e = env()
    if not e.get("ok"):
        return base("실행 환경을 조회하지 못해 논문 기준으로 판정(미보정)", False, env=e)
    cands = {k: v for k, v in profiles_tab2().items() if want == "auto" or k == want}
    why = []
    for name in sorted(cands, reverse=True):          # 이름에 날짜가 있으므로 최신부터
        p = cands[name]
        bad = mismatches_tab2(p, e, fp)
        pm = (p.get("models") or {}).get(TAB2_FAMILY)
        if not bad and pm:
            return {"name": name, "label": p.get("label", name), "w_ref": float(p["w_ref"]),
                    "tau": {k: float(pm[k]) for k in ("tau_Q", "tau_S", "tau_C", "tau_V")},
                    "env_match": True, "note": p.get("source", ""), "env": e, "reproduced": bool(p.get("reproduced"))}
        why.append(f"{name}: " + "; ".join(bad or ["임계값 없음"]))
    return base("현재 실행 환경과 일치하는 탭 2 보정 프로파일이 없어 논문 기준으로 판정(미보정). "
                "런타임이 바뀌면 출력 길이·형식이 달라져 판정이 어긋날 수 있다 (제6장 제5절). "
                + (" / ".join(why) if why else "탭 2 프로파일이 아직 없다 — scripts/calibrate_tab2.py"), False, env=e)
