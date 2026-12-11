# -*- coding: utf-8 -*-
"""탭 2(GitHub 폐쇄 루프) 보정: 현재 실행 환경에서 README 프롬프트 산출물의 W_ref, τ 를 다시 산출한다. (2026-11-22)

배경: 탭 2 의 임계값은 실험 시점 RQ5 생성 풀(3개 프로젝트 × 5회, 부록 7)에서 나왔다. Ollama 런타임이나 모델 파일이
바뀌면 같은 seed 라도 출력이 달라져 LIVE 생성의 신호가 그 임계값과 어긋난다. 탭 1 보정 프로파일(calibrate_anchor.py)은
개념도 이미지 프롬프트의 산출물이라 여기에 옮겨 쓸 수 없으므로, 같은 분위 규칙을 탭 2 의 생성 조건에 따로 적용한다.

하는 일
  1) 앵커: RQ3 샘플 10개 프로젝트의 README 수집본(data/gh/readme) × 5회. 탭 2 LIVE 와 같은 조건으로 생성
     (generate_rq5_b1_pool.PROMPT, qwen, think=False, num_ctx 16384, num_predict 4096, 탭 2 와 같은 seed 규칙)
  2) 재현 확인: 실험 대장에 기록이 있는 생성(RQ5 3개 × 5회 + 나머지 7개 × 1회 = 22건)의 sha256 을 대조한다.
     전부 같으면 현재 런타임이 실험 시점을 재현하는 것이므로 새 τ 를 쓰지 않고 논문 기준 τ·W_ref 를 '재현 확인'으로 기록한다.
  3) 하나라도 다르면: W_ref = 앵커 산출물 단어 수 중앙값, τ = replay_rq2.thresholds_for(배율 1.0/1.0, 부록 7 과 같은 규칙)
  4) 실행 환경(Ollama 서버 버전, qwen 식별자)과 지문(규칙, 프롬프트, 생성 옵션, 앵커 README 해시)을 함께
     scripts/calibration_profiles.json 의 'profiles_tab2' 에 tab2_YYYYMMDD 로 기록 (탭 1 프로파일 'profiles' 는 건드리지 않는다)

한계: 표본 내 보정이며 논문에 수록되지 않은 데모 운영값이다. 새 저장소는 README 와 seed 가 앵커와 다르므로 표본 밖 적용이다.
     실험 기록 재생과 모드 B(입력 ADR)는 이 프로파일과 무관하게 항상 논문 기준으로 판정한다.

어디서 실행하는가: Drive 원본 폴더에서(설치본에서 만들면 다음 update.ps1 때 덮인다). 절차: 보정_운영가이드.md 10절.

사용:
  python -X utf8 scripts\\calibrate_tab2.py --plan      무엇을 할지만 출력
  python -X utf8 scripts\\calibrate_tab2.py             50건 생성 후 프로파일 기록
  python -X utf8 scripts\\calibrate_tab2.py --no-gen    생성 없이 이미 있는 생성물로 다시 계산
  python -X utf8 scripts\\calibrate_tab2.py --anchors rq5   RQ5 3개 프로젝트만(15건, 부록 7 과 같은 구성)
중단했다가 같은 명령을 다시 실행하면 이미 만든 산출물은 건너뛴다(같은 이름일 때).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
sys.path.insert(0, str(DEMO))
from engine import calib, control, core, ghloop, ollama  # noqa: E402
from engine.config import CFG  # noqa: E402

PROFILES = HERE / "calibration_profiles.json"
REPS = 5
FAMILY = calib.TAB2_FAMILY


def sha16(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:16]


def anchors(which: str) -> list[str]:
    ps = [p for p in ghloop.all_projects() if not ghloop.is_new(p)]
    return [p for p in ps if ghloop.is_rq5(p)] if which == "rq5" else ps


def context_of(p: str) -> str:
    return ghloop.universal_newlines(ghloop.snapshot_readme(p).decode("utf-8", errors="replace"))[:ghloop.CTX_LIMIT]


def anchor_sha(ps: list[str]) -> str:
    h = hashlib.sha256()
    for p in ps:
        h.update(p.encode("utf-8") + b"\0" + ghloop.snapshot_readme(p) + b"\0")
    return h.hexdigest()[:16]


def generate(ps: list[str], out_dir: Path) -> None:
    """탭 2 LIVE(ghloop._gen_live)와 같은 호출. 실패한 호출은 파일로 남기지 않는다."""
    G = core.mod("generate_rq5_b1_pool")
    tag = CFG["models"][FAMILY]
    out_dir.mkdir(parents=True, exist_ok=True)
    man = out_dir / "manifest.jsonl"
    total, n = len(ps) * REPS, 0
    for p in ps:
        prompt = G.PROMPT.format(n=G.N_DECISIONS, name=p, context=context_of(p))
        for rep in range(1, REPS + 1):
            n += 1
            fp = out_dir / f"{p}_r{rep}_{FAMILY}_ADR.md"
            if fp.exists() and fp.stat().st_size > 0:
                continue
            seed = ghloop.seed_of(p, rep, G)
            payload = {"model": tag, "messages": [{"role": "user", "content": prompt}], "stream": True, "think": False,
                       "options": {"seed": seed, **ghloop.GEN_OPTIONS}}
            r = ollama.stream_chat(payload)
            if r["error"] or not r["text"].strip():
                print(f"  [실패] {fp.name}: {r['error'] or '빈 출력'}", flush=True)
                continue
            fp.write_text(r["text"], encoding="utf-8", newline="")
            with open(man, "a", encoding="utf-8") as mf:
                mf.write(json.dumps({"file": fp.name, "project": p, "rep": rep, "seed": seed, "model": tag,
                                     "elapsed_sec": round(r["elapsed"], 1), "chars": len(r["text"]),
                                     "sha256": hashlib.sha256(r["text"].encode()).hexdigest(),
                                     "timestamp": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")
            print(f"  [{n}/{total}] {fp.name} ({r['elapsed']:.0f}s, {len(r['text'])}자)", flush=True)


def load_texts(ps: list[str], out_dir: Path) -> dict:
    out = {}
    for p in ps:
        for rep in range(1, REPS + 1):
            fp = out_dir / f"{p}_r{rep}_{FAMILY}_ADR.md"
            if fp.exists() and fp.stat().st_size > 0:
                out[(p, rep)] = fp.read_bytes().decode("utf-8", errors="replace")
    return out


def reproduction(texts: dict) -> dict:
    """실험 대장에 기록이 있는 생성의 sha256 대조 (탭 2 화면의 '생성 sha256 = 실험 기록' 과 같은 판단)."""
    rows = []
    for (p, rep), t in sorted(texts.items()):
        rec = ghloop.record(p, rep)
        if rec and rec.get("sha"):
            rows.append({"project": p, "rep": rep, "match": ghloop.sha_match(rec, hashlib.sha256(t.encode()).hexdigest())})
    return {"compared": len(rows), "matched": sum(r["match"] for r in rows),
            "mismatched": [f"{r['project']} r{r['rep']}" for r in rows if not r["match"]]}


def measure_all(texts: dict):
    import pandas as pd
    MS, RV = core.mod("measure_signals"), core.mod("rule_validator")
    rows = []
    for (p, rep), t in sorted(texts.items()):
        q, s, rv = MS.measure_q_components(t), MS.measure_s(t), RV.evaluate_document(t, core.rules())
        rows.append({"doc_id": p, "model": FAMILY, "rep": rep, "words": q["words"], "five_element_ratio": q["five_element_ratio"],
                     "S": float(s["S"]), "C": float(rv["C"]), "hard_violation": bool(rv["hard_violation"])})
    return pd.DataFrame(rows)


def add_q(x, w_ref: float):
    x = x.copy()
    x["Q"] = (0.5 * (x.words / w_ref).clip(upper=1.0) + 0.5 * x.five_element_ratio).round(4)
    return x


def tau_of(x, base_tau: dict) -> tuple[dict, str | None]:
    """부록 7 과 같은 분위 규칙(배율 1.0/1.0). τ_V 가 0 이면 논문 기준값을 하한으로 둔다(탭 1 보정과 같은 처리)."""
    R = core.mod("replay_rq2")
    tau = {k: round(float(v), 4) for k, v in R.thresholds_for(x, FAMILY, 1.0, 1.0).items()}
    note = None
    if tau["tau_V"] <= 0:
        tau["tau_V"] = round(float(base_tau["tau_V"]), 4)
        note = "τ_V 가 0 으로 산출되어 논문 기준값을 하한으로 둠"
    return tau, note


def baseline(x, tau: dict) -> dict:
    """새 τ 로 앵커 생성물에 PQADC 를 재생한 분기 분포(감시의 기준선, 표본 내 값). 프로젝트마다 회전 5개.
    단일 계열 풀이라 앙상블 구성원이 없다: V > τ_V 로 앙상블에 이르는 경우는 'ensemble' 로 따로 센다(LIVE 는 타 계열을 생성)."""
    paths, calls = [], []
    for p, g in x.groupby("doc_id"):
        cell = g.set_index("rep", drop=False)
        if len(cell) < REPS:
            continue
        for k in range(1, REPS + 1):
            order = [{"id": f"r{r}", "Q": float(cell.loc[r, "Q"]), "S": float(cell.loc[r, "S"]), "C": float(cell.loc[r, "C"]),
                      "hard": bool(cell.loc[r, "hard_violation"])} for r in [(k - 1 + i) % REPS + 1 for i in range(REPS)]]
            st = control.run_trace(order, None, tau)
            ens = st.done.get("reason") == "앙상블 구성원 없음"
            paths.append("ensemble" if ens else st.done["path"])
            calls.append(st.done["calls"] + (2 if ens else 0))
    n = len(paths)
    g = x
    acc = float(((g.Q >= tau["tau_Q"]) & (g.S >= tau["tau_S"]) & (g.C >= tau["tau_C"]) & (~g.hard_violation)).mean())
    out = {"n": int(len(g)), "Q_median": round(float(g.Q.median()), 4), "S_median": round(float(g.S.median()), 4),
           "words_median": float(g.words.median()), "accept_rate_in_sample": round(acc, 3)}
    if n:
        out.update(paths_in_sample={p: round(paths.count(p) / n, 3) for p in sorted(set(paths))},
                   escalate_rate_in_sample=round(sum(p.startswith("escal") for p in paths) / n, 3),
                   calls_mean_in_sample=round(sum(calls) / n, 3))
    return out


def build_profile(ps: list[str], texts: dict, env: dict, out_dir: Path) -> dict:
    base_tau, base_w = ghloop.tau_rq5(), ghloop.w_ref_rq5()
    rep = reproduction(texts)
    reproduced = rep["compared"] > 0 and rep["matched"] == rep["compared"]
    raw = measure_all(texts)
    w_anchor = float(raw.words.median())
    tau_anchor, floor_note = tau_of(add_q(raw, w_anchor), base_tau)
    if reproduced:      # 실험 시점을 재현하는 런타임: 논문 기준을 그대로 쓴다
        w_ref, tau = float(base_w), {k: round(float(v), 4) for k, v in base_tau.items()}
        notes = [f"재현 확인: 실험 대장과 대조한 {rep['compared']}건의 sha256 이 모두 같아 논문 기준 τ·W_ref 를 그대로 쓴다"]
    else:
        w_ref, tau = w_anchor, tau_anchor
        notes = [f"실험 대장과 대조한 {rep['compared']}건 중 {rep['compared'] - rep['matched']}건의 sha256 이 달라 앵커 산출물로 재산출"]
        if floor_note:
            notes.append(floor_note)
    x = add_q(raw, w_ref)
    tag = CFG["models"][FAMILY]
    return {"label": f"탭 2 {'재현 확인' if reproduced else '앵커 재보정'}({datetime.now():%Y-%m-%d})",
            "source": f"README 앵커 {len(ps)}개 프로젝트 x {REPS}회, {FAMILY} (scripts/calibrate_tab2.py). 표본 내 보정, 논문 미수록",
            "created": datetime.now().isoformat(timespec="seconds"),
            "anchor_dir": str(out_dir.relative_to(DEMO)).replace("\\", "/"), "anchors": ps,
            "w_ref": w_ref, "mult_S": 1.0, "mult_V": 1.0,
            "runtime": {"ollama_server": env.get("ollama_server"), "think": {FAMILY: False}},
            "model_ids": {tag: (env.get("model_ids") or {}).get(tag)},
            "fingerprint": {**ghloop.tab2_fingerprint(), "anchor_sha16": anchor_sha(ps)},
            "reproduction": rep, "reproduced": reproduced,
            "paper": {"w_ref": float(base_w), "tau": {k: round(float(v), 4) for k, v in base_tau.items()}},
            "anchor_values": {"w_ref": w_anchor, "tau": tau_anchor},
            "models": {FAMILY: {**tau, **baseline(x, tau)}}, "notes": notes}, x


def main() -> int:
    ap = argparse.ArgumentParser(description="탭 2 보정 (README 프롬프트 산출물의 W_ref, τ)")
    ap.add_argument("--anchors", choices=["all", "rq5"], default="all", help="all: RQ3 샘플 10개(기본) / rq5: RQ5 3개(부록 7 과 같은 구성)")
    ap.add_argument("--name", default=f"tab2_{datetime.now():%Y%m%d}", help="프로파일 이름(기본: tab2_오늘날짜)")
    ap.add_argument("--no-gen", action="store_true", help="생성하지 않고 이미 있는 생성물로 계산만")
    ap.add_argument("--plan", action="store_true", help="계획만 출력")
    args = ap.parse_args()

    ps = anchors(args.anchors)
    out_dir = DEMO / "runs" / "calibration" / args.name
    profs = json.loads(PROFILES.read_text(encoding="utf-8")) if PROFILES.exists() else {"profiles": {}}
    env = calib.env(max_age=0)
    tag = CFG["models"][FAMILY]
    print(f"프로파일 {args.name} | 앵커 {len(ps)}개 프로젝트 × {REPS}회 = {len(ps) * REPS}건 | 모델 {tag}")
    print(f"실행 환경: Ollama {env.get('ollama_server')} | 식별자 {(env.get('model_ids') or {}).get(tag)} | think=False | 옵션 {ghloop.GEN_OPTIONS}")
    print(f"생성물 폴더: {out_dir}  (이미 있는 산출물 {len(load_texts(ps, out_dir))}건)")
    if (DEMO / "run_demo.bat").exists():
        print("⚠ 설치본에서 실행 중입니다. 프로파일은 Drive 원본에서 만들어야 update.ps1 로 유지됩니다.")
    if args.plan:
        return 0
    if not env.get("ok"):
        raise SystemExit(f"[중단] Ollama 실행 환경을 조회하지 못했습니다: {env.get('error')}")
    if args.name in profs.get("profiles_tab2", {}) and not args.no_gen:
        raise SystemExit(f"[중단] 프로파일 {args.name} 이 이미 있습니다. 새로 보정하려면 --name {args.name}b 처럼 다른 이름을 주고, "
                         f"같은 생성물로 다시 계산만 하려면 --no-gen 을 붙이세요.")
    if not args.no_gen:
        t0 = time.time()
        generate(ps, out_dir)
        print(f"생성 종료 ({(time.time() - t0) / 60:.0f}분)")
    texts = load_texts(ps, out_dir)
    if len(texts) < len(ps) * REPS:
        miss = [f"{p} r{r}" for p in ps for r in range(1, REPS + 1) if (p, r) not in texts]
        raise SystemExit(f"[중단] 산출물이 {len(ps) * REPS}건이 되지 않습니다(없는 것 {len(miss)}건: {', '.join(miss[:6])}…). 같은 명령을 다시 실행해 채우세요.")
    prof, x = build_profile(ps, texts, env, out_dir)
    (out_dir / "profile.json").write_text(json.dumps(prof, ensure_ascii=False, indent=1), encoding="utf-8")
    x.to_csv(out_dir / "signals.csv", index=False, encoding="utf-8-sig")
    if PROFILES.exists():
        shutil.copy2(PROFILES, out_dir / f"calibration_profiles_before_{datetime.now():%H%M%S}.json")
    profs.setdefault("profiles_tab2", {})[args.name] = prof
    PROFILES.write_text(json.dumps(profs, ensure_ascii=False, indent=1), encoding="utf-8")
    m, rp, pp = prof["models"][FAMILY], prof["reproduction"], prof["paper"]
    print(f"\n재현 확인: 실험 대장과 {rp['matched']}/{rp['compared']}건 일치" + (" → 논문 기준을 그대로 사용" if prof["reproduced"] else " → 앵커 산출물로 재산출"))
    print(f"  논문 기준   W_ref {pp['w_ref']:.0f}  " + "  ".join(f"{k} {v:.4f}" for k, v in pp["tau"].items()))
    print(f"  앵커 산출값 W_ref {prof['anchor_values']['w_ref']:.0f}  " + "  ".join(f"{k} {v:.4f}" for k, v in prof["anchor_values"]["tau"].items()))
    print(f"  판정에 쓸 값 W_ref {prof['w_ref']:.0f}  " + "  ".join(f"{k} {m[k]:.4f}" for k in ("tau_Q", "tau_S", "tau_C", "tau_V")))
    print(f"  즉시 수용률(표본 내) {m['accept_rate_in_sample']:.0%}  상향 위임률 {m.get('escalate_rate_in_sample', float('nan')):.0%}  "
          f"평균 호출 {m.get('calls_mean_in_sample', float('nan')):.2f}  분기 {m.get('paths_in_sample')}")
    print(f"\n기록: {PROFILES} 의 profiles_tab2.{args.name}")
    print("다음: update.ps1 실행 → 설치본에서 python -X utf8 scripts\\preflight_env.py → '탭 2 … 보정됨' 확인 → 탭 2 LIVE 1건 리허설")
    return 0


if __name__ == "__main__":
    sys.exit(main())
