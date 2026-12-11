# -*- coding: utf-8 -*-
"""시연 전 환경 점검 (읽기 전용). 2026-11-10

목적: 임계값(τ, W_ref)을 산출한 환경과 지금 시연 PC의 실행 환경이 같은지 확인한다.
같은 모델 태그라도 Ollama 런타임이나 모델 파일이 바뀌면 출력 길이와 형식이 달라져
LIVE 생성의 신호(Q, S)가 실험 시점 임계값과 어긋난다(2026-11-09 Gemma 사례).

하는 일
  1) Ollama 서버 버전, 설치 모델의 식별자(ID), 양자화, thinking 지원/기본값 조회
  2) scripts/calibration_profiles.json 의 보정 프로파일과 대조
  3) PASS / WARN 요약을 화면과 runs/preflight_YYYYMMDD_HHMMSS.json 에 기록
생성은 하지 않으며 어떤 파일도 고치지 않는다(기록 파일 1개만 새로 쓴다).

사용: (데모 환경에서)  python -X utf8 scripts\\preflight_env.py
      python -X utf8 scripts\\preflight_env.py --profile current_20261109
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
sys.path.insert(0, str(DEMO))
try:
    from engine.config import CFG  # 데모 설정(모델 태그, Ollama 주소)
except Exception:  # 엔진을 못 불러와도 점검은 진행
    CFG = {"ollama_url": "http://127.0.0.1:11434",
           "models": {"gemma": "gemma4:12b", "qwen": "qwen3.5:9b", "ministral": "ministral-3:14b"}}


def _get(path: str, body: dict | None = None, timeout: float = 8.0) -> dict:
    url = str(CFG["ollama_url"]).rstrip("/") + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                                 method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def collect() -> dict:
    out = {"time": datetime.now().isoformat(timespec="seconds"), "ollama_url": CFG["ollama_url"], "models": {}}
    out["ollama_server"] = _get("/api/version").get("version")
    tags = {m["name"]: m for m in _get("/api/tags").get("models", [])}
    for fam, tag in CFG["models"].items():
        info = {"tag": tag, "installed": tag in tags}
        if tag in tags:
            t = tags[tag]
            info["id"] = (t.get("digest") or "")[:12]          # `ollama list` 의 ID 와 같은 값
            info["modified_at"] = (t.get("modified_at") or "")[:10]
            info["quantization"] = (t.get("details") or {}).get("quantization_level")
            info["parameter_size"] = (t.get("details") or {}).get("parameter_size")
            try:
                s = _get("/api/show", {"model": tag})
                info["capabilities"] = s.get("capabilities")
                info["thinking_supported"] = "thinking" in (s.get("capabilities") or [])
                info["parameters"] = " / ".join((s.get("parameters") or "").split("\n"))
            except Exception as e:  # noqa: BLE001
                info["show_error"] = str(e)[:120]
        out["models"][fam] = info
    return out


def compare(env: dict, prof: dict) -> list[dict]:
    rows = []

    def add(item, expected, actual, ok, note=""):
        rows.append({"item": item, "expected": expected, "actual": actual,
                     "status": "PASS" if ok else "WARN", "note": note})

    exp_ver = (prof.get("runtime") or {}).get("ollama_server")
    if exp_ver is None:
        add("Ollama 서버 버전", "기록 없음", env["ollama_server"], False,
            "이 프로파일은 서버 버전이 기록되지 않았다. LIVE 결과를 이 프로파일의 τ로 판정하면 어긋날 수 있다")
    else:
        add("Ollama 서버 버전", exp_ver, env["ollama_server"], exp_ver == env["ollama_server"],
            "" if exp_ver == env["ollama_server"] else "런타임이 바뀌었다. 앵커 재보정 후 LIVE 시연 권장")
    ids = prof.get("model_ids") or {}
    for fam, m in env["models"].items():
        if not m.get("installed"):
            add(f"{fam} 설치", m["tag"], "없음", False, "ollama pull 필요(받으면 식별자가 달라질 수 있음)")
            continue
        exp_id = ids.get(m["tag"])
        if exp_id is None:
            add(f"{fam} 모델 식별자", "기록 없음", m.get("id"), False, "프로파일에 식별자가 없어 같은 파일인지 확인할 수 없다")
        else:
            add(f"{fam} 모델 식별자", exp_id, m.get("id"), exp_id == m.get("id"),
                "" if exp_id == m.get("id") else "모델 파일이 바뀌었다. 재보정 필요")
        think = ((prof.get("runtime") or {}).get("think") or {}).get(fam)
        cfg_think = (CFG.get("think") or {}).get(fam)
        if m.get("thinking_supported"):
            add(f"{fam} think (프로파일=설정)", f"think={think}", f"think={cfg_think}", think == cfg_think,
                "" if think == cfg_think else "프로파일을 만든 생성 조건과 데모 설정이 다르다. 이 모델을 기본 모델로 한 LIVE 는 미보정")
    want = (prof.get("fingerprint") or {}).get("rules_sha16")      # 2026-11-10 이후 프로파일에만 있다
    if want:
        try:
            import hashlib
            have = hashlib.sha256((DEMO / "data" / "rules" / "rules_v1.0.yaml").read_bytes()).hexdigest()[:16]
        except Exception:  # noqa: BLE001
            have = None
        add("규칙 세트 지문", want, have, want == have, "" if want == have else "프로파일을 만든 뒤 규칙 세트가 바뀌었다. 재보정 필요")
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=None, help="대조할 프로파일 이름. 생략하면 전부 대조")
    args = ap.parse_args()
    profs = json.loads((HERE / "calibration_profiles.json").read_text(encoding="utf-8"))["profiles"]
    try:
        env = collect()
    except Exception as e:  # noqa: BLE001
        print(f"[중단] Ollama 에 연결하지 못했다: {e}")
        return 2
    print(f"시연 환경: Ollama {env['ollama_server']}  ({env['time']})")
    for fam, m in env["models"].items():
        print(f"  {fam:10s} {m['tag']:18s} ID {m.get('id', '-'):12s} {m.get('quantization', '-')}  "
              f"thinking {'지원' if m.get('thinking_supported') else '미지원/미확인'}  [{m.get('parameters', '')}]")
    report = {"env": env, "profiles": {}}
    worst = 0
    for name, prof in profs.items():
        if args.profile and name != args.profile:
            continue
        rows = compare(env, prof)
        report["profiles"][name] = rows
        n_warn = sum(r["status"] == "WARN" for r in rows)
        print(f"\n[{name}] {prof.get('label', '')}  W_ref={prof.get('w_ref')}  →  {'일치' if n_warn == 0 else f'불일치 {n_warn}건'}")
        for r in rows:
            print(f"  {r['status']:4s} {r['item']:22s} 기대 {str(r['expected']):14s} 실제 {str(r['actual']):22s} {r['note']}")
        if not args.profile or name == args.profile:
            worst = max(worst, 1 if n_warn else 0)
    match = [n for n, rows in report["profiles"].items() if all(r["status"] == "PASS" for r in rows)]
    print("\n결론: " + (f"모든 모델에서 현재 환경과 일치하는 보정 프로파일: {', '.join(match)}."
                       if match else "모든 모델에서 일치하는 프로파일은 없다. 아래 표에서 '보정됨'인 모델만 LIVE 기본 모델로 쓰고, 나머지는 앵커 재보정 후 쓰거나 기록 재생으로 시연한다."))
    try:                                   # 엔진이 실제로 고를 프로파일 (engine/calib.py 와 같은 판단)
        from engine import calib
        print("\n기본 모델별 LIVE 판정 프로파일:")
        report["live_selection"] = {}
        for fam in CFG["models"]:
            sel = calib.select("live", fam)
            report["live_selection"][fam] = {k: sel.get(k) for k in ("name", "env_match", "w_ref", "tau", "note")}
            print(f"  {fam:10s} {sel['name']:18s} {'보정됨' if sel['env_match'] else '미보정'}  W_ref={sel['w_ref']:.0f}  "
                  + "  ".join(f"{k}={v:.4f}" for k, v in sel["tau"].items()))
        from engine import ghloop              # 탭 2(GitHub 폐쇄 루프) LIVE 는 전용 프로파일(profiles_tab2)로 판정한다
        t2 = ghloop.tab2_calib("live")
        report["live_selection_tab2"] = {k: t2.get(k) for k in ("name", "env_match", "w_ref", "tau", "note", "reproduced")}
        print("\n탭 2 LIVE 판정 프로파일 (README 프롬프트, qwen):")
        print(f"  {'qwen':10s} {t2['name']:18s} {'보정됨' if t2['env_match'] else '미보정'}"
              f"{' (재현 확인)' if t2.get('reproduced') else ''}  W_ref={t2['w_ref']:.0f}  "
              + "  ".join(f"{k}={v:.4f}" for k, v in t2["tau"].items()))
        if not t2["env_match"]:
            print(f"    {t2['note']}")
            print("    탭 2 를 LIVE 로 시연하려면 Drive 원본 폴더에서 scripts\\calibrate_tab2.py 를 실행한다(절차: 보정_운영가이드.md 10절).")
    except Exception as e:  # noqa: BLE001
        print(f"(엔진 판정 조회 생략: {type(e).__name__}: {e})")
    print("\n'미보정'인 모델을 LIVE 기본 모델로 쓰려면 Drive 원본 폴더에서 scripts\\calibrate_anchor.py 를 실행한다(절차: 보정_운영가이드.md).")
    runs = DEMO / "runs"
    runs.mkdir(exist_ok=True)
    out = runs / f"preflight_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"기록: {out}")
    return 0 if match else 1


if __name__ == "__main__":
    sys.exit(main())
