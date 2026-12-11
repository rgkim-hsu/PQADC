# -*- coding: utf-8 -*-
"""앵커 재보정: 현재 실행 환경에서 하한(W_ref, τ)을 다시 산출해 보정 프로파일로 기록한다. (2026-11-10 정규화)

논문 제6장 제5절 3항 운영 지침의 첫 단계와 넷째 단계를 한 명령으로 수행한다.
  1) 앵커 문서(scripts/anchor_docs.csv, 10건)를 세 모델로 각 5회 생성 (LIVE 와 같은 경로: rag_module.process_image, 데모 설정의 think)
  2) 신호 계측 (실험 스크립트 measure_signals, rule_validator + 데모 번들의 규칙 v1.0)
  3) W_ref = 앵커 산출물 단어 수 중앙값, τ = 논문과 같은 분위 규칙(replay_rq2.thresholds_for, 배율은 데모 설정)
  4) 실행 환경(Ollama 서버 버전, 모델 식별자, think)과 지문(규칙, 프롬프트, 앵커 목록 해시)을 함께
     scripts/calibration_profiles.json 에 current_YYYYMMDD 로 기록 (이전 프로파일은 남긴다)

언제 실행하는가: scripts/preflight_env.py 가 '미보정'을 보일 때(Ollama 갱신, 모델 재다운로드, think 설정 변경),
프롬프트나 규칙 세트를 고쳤을 때, 그리고 변화가 없어도 분기마다 한 번. 절차와 판단 기준은 보정_운영가이드.md.

어디서 실행하는가: Drive 원본 폴더(D:\\Drives\\rgApexAI\\SQA_demo)에서, 실험 환경(conda activate arch)으로.
  설치본에서 실행하면 다음 update.ps1 때 프로파일이 원본 것으로 덮인다.

사용:
  python -X utf8 scripts\\calibrate_anchor.py                  세 모델 모두 생성(150건, 약 2~3시간) 후 프로파일 기록
  python -X utf8 scripts\\calibrate_anchor.py --models gemma   일부 모델만 새로 생성(나머지는 --reuse 로 지정한 프로파일의 생성물을 쓴다)
  python -X utf8 scripts\\calibrate_anchor.py --no-gen         생성 없이 이미 있는 생성물로 프로파일만 다시 계산
  python -X utf8 scripts\\calibrate_anchor.py --plan           무엇을 할지만 출력
중단했다가 같은 명령을 다시 실행하면 이미 만든 산출물은 건너뛴다(같은 날짜 이름일 때).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
sys.path.insert(0, str(DEMO))
from engine.config import CFG, DATA_DIR, botare_root  # noqa: E402

PROFILES = HERE / "calibration_profiles.json"
ANCHORS = HERE / "anchor_docs.csv"
RULES = DATA_DIR / "rules" / "rules_v1.0.yaml"
REPS = 5
DISPLAY = {"gemma": "Gemma", "qwen": "Qwen", "ministral": "Ministral"}
_CUR: dict = {}


def sha16(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def think_for(fam: str):
    v = (CFG.get("think") or {}).get(fam)
    return None if v is None else bool(v)


def add_botare_paths() -> Path:
    root = botare_root()
    if root is None:
        raise SystemExit(f"[중단] 실험 원본 폴더를 찾지 못했습니다: {CFG['botare_root']}")
    code = root / "2_CODE"
    for p in (code / "scripts", code / "core", code / "doc_pipeline", code):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    return root


def resolve(p: str) -> str:
    """앵커 목록의 경로가 이 PC 에 없으면 설정의 실험 원본 폴더 기준으로 바꿔 읽는다."""
    if Path(p).exists():
        return p
    key = "Bot@re-view"
    i = p.find(key)
    root = botare_root()
    if i >= 0 and root is not None:
        q = root / p[i + len(key):].lstrip("\\/")
        if q.exists():
            return str(q)
    raise SystemExit(f"[중단] 앵커 문서를 찾지 못했습니다: {p}")


def _api(path: str, body: dict | None = None, timeout: float = 30.0) -> dict:
    req = urllib.request.Request(str(CFG["ollama_url"]).rstrip("/") + path,
                                 data=json.dumps(body).encode("utf-8") if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def environment() -> dict:
    tags = {t["name"]: t for t in _api("/api/tags").get("models", [])}
    return {"ollama_server": _api("/api/version").get("version"),
            "model_ids": {tag: (tags.get(tag, {}).get("digest") or "")[:12] or None for tag in CFG["models"].values()}}


def _chat(model: str, user_text: str, images_b64: list, *, timeout_sec: int = 300) -> str:
    """rag_module._ollama_chat_invoke 대체본: seed 와 think 만 더한다 (LIVE 호출과 같은 조건)."""
    payload = {"model": model, "stream": False, "options": {"seed": _CUR["seed"]},
               "messages": [{"role": "user", "content": user_text, "images": images_b64}]}
    if _CUR.get("think") is not None:
        payload["think"] = _CUR["think"]
    b = _api("/api/chat", payload, timeout=CFG.get("live_timeout_sec", 600))
    c = (b.get("message") or {}).get("content")
    return c if isinstance(c, str) else ""


def generate(docs: list[dict], models: list[str], out_dir: Path) -> None:
    import rag_module
    rag_module._ollama_chat_invoke = _chat
    root = botare_root()
    rag = rag_module.RAGSystem(str(root / "5_DB" / "chroma_db_hf"))
    _CUR["prompt_sha16"] = prompt_sha(rag)
    out_dir.mkdir(parents=True, exist_ok=True)
    man = out_dir / "manifest.jsonl"
    total = len(docs) * len(models) * REPS
    n = 0
    for fam in models:                          # 모델 → 문서 → 반복: VRAM 교체를 줄인다
        for d in docs:
            for rep in range(1, REPS + 1):
                n += 1
                fp = out_dir / f"{d['doc_id']}_r{rep}_{fam}_ADR.md"
                if fp.exists() and fp.stat().st_size > 0:
                    continue
                _CUR.update(seed=random.SystemRandom().randrange(1, 2**31 - 1), think=think_for(fam))
                t0, res, err = time.time(), None, None
                for _ in (1, 2):
                    try:
                        res = rag.process_image(resolve(d["image_path"]), resolve(d["texts_folder"]), llm_model=fam,
                                                llm_display=DISPLAY.get(fam, fam), result_dir=None)
                        if res and len(res.strip()) >= 200:
                            break
                        err = f"짧은 출력 {len((res or '').strip())}자"
                    except Exception as e:  # noqa: BLE001
                        err = f"{type(e).__name__}: {e}"
                    res = None
                if not res:
                    print(f"  [실패] {fp.name}: {err}", flush=True)
                    continue
                fp.write_text(res, encoding="utf-8")
                with open(man, "a", encoding="utf-8") as mf:
                    mf.write(json.dumps({"file": fp.name, "doc_id": d["doc_id"], "model": fam, "rep": rep, "seed": _CUR["seed"],
                                         "think": _CUR["think"], "elapsed_sec": round(time.time() - t0, 1), "chars": len(res),
                                         "sha16": sha16(res.encode("utf-8")),
                                         "timestamp": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")
                print(f"  [{n}/{total}] {fp.name} ({time.time() - t0:.0f}s, {len(res)}자)", flush=True)


def prompt_sha(rag) -> str | None:
    tpl = getattr(getattr(rag, "prompt", None), "template", None)
    return sha16(tpl.encode("utf-8")) if isinstance(tpl, str) else None


def measure_all(docs: list[dict], models: list[str], dirs: dict[str, Path]):
    import pandas as pd
    import measure_signals as MS
    import rule_validator as RV
    rules = RV.load_rules(str(RULES))
    rows = []
    for d in docs:
        for fam in models:
            for rep in range(1, REPS + 1):
                fp = dirs[fam] / f"{d['doc_id']}_r{rep}_{fam}_ADR.md"
                if not fp.exists():
                    continue
                text = fp.read_text(encoding="utf-8", errors="replace")
                q, s, rv = MS.measure_q_components(text), MS.measure_s(text), RV.evaluate_document(text, rules)
                rows.append({"doc_id": d["doc_id"], "model": fam, "rep": rep, "words": q["words"],
                             "five_element_ratio": q["five_element_ratio"], "S": float(s["S"]), "C": float(rv["C"]),
                             "hard_violation": bool(rv["hard_violation"])})
    return pd.DataFrame(rows)


def build_models(x, rq2, models: list[str], thresholds_for, mult_s: float, mult_v: float) -> tuple[float, dict]:
    """W_ref 와 모델별 τ. x: 앵커 신호(words, five_element_ratio, S, C, hard_violation), rq2: 논문 기준 신호(τ_V 하한용)."""
    w_ref = float(x.words.median())
    x["Q"] = (0.5 * (x.words / w_ref).clip(upper=1.0) + 0.5 * x.five_element_ratio).round(4)
    out = {}
    for m in models:
        tau = {k: round(float(v), 4) for k, v in thresholds_for(x, m, mult_s, mult_v).items()}
        floor_note = None
        if tau["tau_V"] <= 0:          # Q, S 가 상수면 0 이 된다. 논문 기준값을 하한으로 둔다
            tau["tau_V"] = round(float(thresholds_for(rq2, m, mult_s, mult_v)["tau_V"]), 4)
            floor_note = "τ_V 가 0 으로 산출되어 논문 기준값을 하한으로 둠"
        g = x[x.model == m]
        acc = float(((g.Q >= tau["tau_Q"]) & (g.S >= tau["tau_S"]) & (g.C >= tau["tau_C"]) & (~g.hard_violation)).mean())
        out[m] = {**tau, "n": int(len(g)), "Q_median": round(float(g.Q.median()), 4), "S_median": round(float(g.S.median()), 4),
                  "words_median": float(g.words.median()), "accept_rate_in_sample": round(acc, 3)}
        if floor_note:
            out[m]["note"] = floor_note
    return w_ref, out


def replay_paths(x, models: list[str], out: dict, replay_T) -> None:
    """새 τ 로 앵커 생성물에 PQADC 를 재생해 분기 분포와 평균 호출 수를 프로파일에 남긴다(감시의 기준선, 표본 내 값).
    논문의 재생 함수(replay_rq2.replay_T)를 그대로 쓴다. 품질 점수 q 는 분기에 쓰이지 않으므로 0 으로 둔다."""
    j = x.assign(q=0.0)
    for m0 in models:
        tau = {k: out[m0][k] for k in ("tau_Q", "tau_S", "tau_C", "tau_V")}
        paths, calls = [], []
        for _, g in j.groupby("doc_id"):
            by = {m: gm.set_index("rep", drop=False) for m, gm in g.groupby("model")}
            if any(m not in by or len(by[m]) < REPS for m in models):
                continue
            cell = g[g.model == m0]
            for k in range(1, REPS + 1):
                t = replay_T(cell, {m: by[m].loc[k] for m in models}, k, tau)
                paths.append(str(t["path"])); calls.append(int(t["calls"]))
        n = len(paths)
        if n:
            out[m0]["paths_in_sample"] = {p: round(paths.count(p) / n, 3) for p in sorted(set(paths))}
            out[m0]["escalate_rate_in_sample"] = round(sum(p.lower().startswith("escal") for p in paths) / n, 3)
            out[m0]["calls_mean_in_sample"] = round(sum(calls) / n, 3)


def main() -> int:
    ap = argparse.ArgumentParser(description="앵커 재보정 (보정 프로파일 생성)")
    ap.add_argument("--models", nargs="+", default=list(CFG["models"]), choices=list(CFG["models"]), help="새로 생성할 모델(기본: 전부)")
    ap.add_argument("--name", default=f"current_{datetime.now():%Y%m%d}", help="프로파일 이름(기본: current_오늘날짜)")
    ap.add_argument("--reuse", default=None, help="--models 에 없는 모델의 생성물을 가져올 이전 프로파일 이름(같은 실행 환경일 때만)")
    ap.add_argument("--no-gen", action="store_true", help="생성하지 않고 이미 있는 생성물로 계산만")
    ap.add_argument("--plan", action="store_true", help="계획만 출력")
    args = ap.parse_args()

    import pandas as pd
    docs = pd.read_csv(ANCHORS, encoding="utf-8-sig").to_dict("records")
    all_models = list(CFG["models"])
    out_dir = DEMO / "runs" / "calibration" / args.name
    dirs = {m: out_dir for m in all_models}
    profs = json.loads(PROFILES.read_text(encoding="utf-8")) if PROFILES.exists() else {"profiles": {}}
    env = environment()
    if args.name in profs.get("profiles", {}) and not args.no_gen and not args.plan:
        raise SystemExit(f"[중단] 프로파일 {args.name} 이 이미 있습니다. 새로 보정하려면 --name {args.name}b 처럼 다른 이름을 주고, "
                         f"같은 생성물로 다시 계산만 하려면 --no-gen 을 붙이세요.")
    reuse_models = [m for m in all_models if m not in args.models]
    if reuse_models:
        if not args.reuse:
            raise SystemExit(f"[중단] {reuse_models} 는 새로 생성하지 않습니다. 그 생성물을 가져올 프로파일을 --reuse 로 지정하세요.")
        rp = profs["profiles"].get(args.reuse)
        if not rp or not rp.get("anchor_dir"):
            raise SystemExit(f"[중단] 프로파일 {args.reuse} 에 생성물 폴더 기록(anchor_dir)이 없습니다. 세 모델을 모두 새로 생성하세요.")
        same = (rp.get("runtime") or {}).get("ollama_server") == env["ollama_server"] and all(
            (rp.get("model_ids") or {}).get(CFG["models"][m]) == env["model_ids"].get(CFG["models"][m]) and
            ((rp.get("runtime") or {}).get("think") or {}).get(m) == think_for(m) for m in reuse_models)
        if not same:
            raise SystemExit(f"[중단] {args.reuse} 는 지금과 실행 환경이 다릅니다(서버 버전, 모델 식별자, think). 재사용할 수 없으니 --models 없이 전부 생성하세요.")
        for m in reuse_models:
            dirs[m] = DEMO / rp["anchor_dir"]
    print(f"프로파일 {args.name} | 앵커 {len(docs)}건 × {REPS}회 | 새로 생성: {args.models} | 재사용: {reuse_models or '없음'}")
    print(f"실행 환경: Ollama {env['ollama_server']} | 모델 {env['model_ids']} | think {({m: think_for(m) for m in all_models})}")
    print(f"생성물 폴더: {out_dir}")
    if (DEMO / "run_demo.bat").exists():
        print("⚠ 설치본에서 실행 중입니다. 프로파일은 Drive 원본(D:\\Drives\\rgApexAI\\SQA_demo)에서 만들어야 update.ps1 로 유지됩니다.")
    if args.plan:
        return 0
    add_botare_paths()
    if not args.no_gen:
        t0 = time.time()
        generate(docs, args.models, out_dir)
        print(f"생성 종료 ({(time.time() - t0) / 60:.0f}분)")
    x = measure_all(docs, all_models, dirs)
    n = x.groupby("model").size().to_dict() if len(x) else {}
    print("앵커 산출물 수:", n)
    short = {m: n.get(m, 0) for m in all_models if n.get(m, 0) < len(docs) * REPS}
    if short:
        raise SystemExit(f"[중단] 산출물이 모델마다 {len(docs) * REPS}건이 되지 않습니다: {short}. 같은 명령을 다시 실행해 채우세요.")
    import replay_rq2 as R
    rq2 = pd.read_csv(DATA_DIR / "rq2" / "rq2_signals.csv", encoding="utf-8-sig")
    w_ref, models = build_models(x, rq2, all_models, R.thresholds_for, CFG["mult_S"], CFG["mult_V"])
    try:
        replay_paths(x, all_models, models, R.replay_T)
    except Exception as e:  # noqa: BLE001  (기준선이 없어도 프로파일은 쓸 수 있다)
        print(f"(분기 재생 생략: {type(e).__name__}: {e})")
    if not _CUR.get("prompt_sha16") and (out_dir / "profile.json").exists():      # --no-gen: 앞선 실행의 기록을 잇는다
        _CUR["prompt_sha16"] = (json.loads((out_dir / "profile.json").read_text(encoding="utf-8")).get("fingerprint") or {}).get("prompt_sha16")
    prof = {"label": f"현행 런타임 앵커 재보정({datetime.now():%Y-%m-%d})",
            "source": f"앵커 {len(docs)}건 x {REPS}회 x {len(all_models)}모델 (scripts/calibrate_anchor.py). 표본 내 보정",
            "created": datetime.now().isoformat(timespec="seconds"),
            "anchor_dir": str(out_dir.relative_to(DEMO)).replace("\\", "/"),
            "reused": {m: str(dirs[m].relative_to(DEMO)).replace("\\", "/") for m in reuse_models},
            "w_ref": w_ref, "mult_S": CFG["mult_S"], "mult_V": CFG["mult_V"],
            "runtime": {"ollama_server": env["ollama_server"], "think": {m: think_for(m) for m in all_models}},
            "model_ids": env["model_ids"],
            "fingerprint": {"rules_sha16": sha16(RULES.read_bytes()), "prompt_sha16": _CUR.get("prompt_sha16"),
                            "anchor_sha16": sha16(ANCHORS.read_bytes()),
                            "structure_search": False},     # 앵커 생성(rag_module.process_image)은 제약 섹션을 넣지 않는다
            "models": models}
    (out_dir / "profile.json").write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")
    x.to_csv(out_dir / "signals.csv", index=False, encoding="utf-8-sig")
    if PROFILES.exists():
        shutil.copy2(PROFILES, out_dir / f"calibration_profiles_before_{datetime.now():%H%M%S}.json")
    profs.setdefault("profiles", {})[args.name] = prof
    PROFILES.write_text(json.dumps(profs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nW_ref = {w_ref:.0f}")
    for m, v in models.items():
        print(f"  {m:10s} τ_Q {v['tau_Q']:.4f}  τ_S {v['tau_S']:.4f}  τ_C {v['tau_C']:.4f}  τ_V {v['tau_V']:.4f}  즉시 수용률(표본 내) {v['accept_rate_in_sample']:.0%}  "
              f"상향 위임률 {v.get('escalate_rate_in_sample', float('nan')):.0%}  평균 호출 {v.get('calls_mean_in_sample', float('nan')):.2f}")
    print(f"\n기록: {PROFILES} 에 {args.name}")
    print("다음: update.ps1 실행 → 설치본에서 python -X utf8 scripts\\preflight_env.py → 세 모델 '보정됨' 확인 → LIVE 1~2건 리허설")
    return 0


if __name__ == "__main__":
    sys.exit(main())
