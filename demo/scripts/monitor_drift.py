# -*- coding: utf-8 -*-
"""운영 감시: LIVE 실행 기록을 모아 보정 시점과 견준다 (읽기 전용). 2026-11-10

논문 제6장 제5절 3항 운영 지침의 셋째 단계이다. 기준은 논문의 제안값을 그대로 쓴다.
  - 최근 N건(기본 30, 20건 이상일 때 판정)의 상향 위임률이 보정 시점의 두 배를 넘는다  → 재보정 권고
  - 첫 산출물 Q 의 중앙값이 보정 시점보다 0.05 이상 낮다                                  → 재보정 권고
  - 미보정 상태로 실행한 건이 있다                                                          → 환경 점검(preflight_env.py)
보정 시점의 값은 scripts/calibration_profiles.json 의 프로파일(표본 내 값)에서 읽는다.
보정 시점 상향 위임률이 0 에 가까우면 두 배 기준이 한 건에도 걸리므로 기준선의 하한을 5% 로 둔다(구현상의 선택).

사용: (설치본에서)  python -X utf8 scripts\\monitor_drift.py
      python -X utf8 scripts\\monitor_drift.py --last 30 --runs runs
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent
MIN_N = 20
Q_DROP = 0.05
ESC_FLOOR = 0.05


def load_runs(runs: Path) -> list[dict]:
    out = []
    for f in sorted(runs.glob("*/decision_log.json")):
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if j.get("mode") != "live":
            continue
        cal, dec, m = j.get("calibration") or {}, j.get("decision") or {}, j.get("m_default")
        if dec.get("path") == "input":      # 탭 2 모드 B(입력 ADR): 생성이 없어 감시 대상이 아니다
            continue
        cands = j.get("candidates") or {}
        first = next((c for c in cands.values() if c.get("family") == m), None)
        out.append({"run": f.parent.name, "saved_at": j.get("saved_at") or "", "model": m, "profile": cal.get("name"),
                    "env_match": bool(cal.get("env_match")), "path": str(dec.get("path")), "calls": dec.get("calls"),
                    "escalated": bool(dec.get("escalated")), "q1": (first or {}).get("Q")})
    return sorted(out, key=lambda r: r["saved_at"])


def main() -> int:
    ap = argparse.ArgumentParser(description="LIVE 실행 기록과 보정 프로파일의 대조")
    ap.add_argument("--runs", default=str(DEMO / "runs"), help="실행 기록 폴더")
    ap.add_argument("--last", type=int, default=30, help="모델과 프로파일마다 최근 몇 건을 볼지")
    args = ap.parse_args()
    pj = json.loads((HERE / "calibration_profiles.json").read_text(encoding="utf-8"))
    profs = {**pj.get("profiles", {}), **pj.get("profiles_tab2", {})}      # 탭 2 LIVE 기록은 탭 2 프로파일(tab2_*)의 기준선과 견준다
    rows = load_runs(Path(args.runs))
    if not rows:
        print("LIVE 실행 기록이 없다.")
        return 0
    report, flag = [], False
    unc = [r for r in rows if not r["env_match"]]
    print(f"LIVE 실행 {len(rows)}건 (미보정 상태 {len(unc)}건)")
    if unc:
        print(f"  ⚠ 미보정 상태로 실행한 기록이 있다(최근: {unc[-1]['run']}). scripts\\preflight_env.py 로 환경을 점검한다.")
    keys = sorted({(r["profile"], r["model"]) for r in rows if r["env_match"]}, key=str)
    for prof, m in keys:
        g = [r for r in rows if r["env_match"] and r["profile"] == prof and r["model"] == m][-args.last:]
        n = len(g)
        base = ((profs.get(prof) or {}).get("models") or {}).get(m) or {}
        esc = sum(r["escalated"] for r in g) / n
        acc = sum(r["path"] == "accept" for r in g) / n
        calls = statistics.mean([r["calls"] for r in g if isinstance(r["calls"], (int, float))] or [float("nan")])
        qs = [r["q1"] for r in g if isinstance(r["q1"], (int, float))]
        qmed = statistics.median(qs) if qs else None
        b_esc, b_q, b_acc = base.get("escalate_rate_in_sample"), base.get("Q_median"), base.get("accept_rate_in_sample")
        notes = []
        if n < MIN_N:
            verdict = f"표본 부족({n}건 < {MIN_N}건). 판정 보류"
        else:
            if b_esc is not None and esc > 2 * max(b_esc, ESC_FLOOR):
                notes.append(f"상향 위임률 {esc:.0%} > 보정 시점 {b_esc:.0%} 의 두 배")
            if b_q is not None and qmed is not None and qmed <= b_q - Q_DROP:
                notes.append(f"Q 중앙값 {qmed:.3f} 가 보정 시점 {b_q:.3f} 보다 {Q_DROP} 이상 낮음")
            verdict = "재보정 권고: " + "; ".join(notes) if notes else "유지"
            flag |= bool(notes)
        fmt = lambda v, p=True: "-" if v is None else (f"{v:.0%}" if p else f"{v:.3f}")  # noqa: E731
        print(f"\n[{prof} / {m}] 최근 {n}건 ({g[0]['saved_at'][:10]} ~ {g[-1]['saved_at'][:10]})")
        print(f"  즉시 수용률 {acc:.0%} (보정 시점 {fmt(b_acc)})  상향 위임률 {esc:.0%} (보정 시점 {fmt(b_esc)})  "
              f"평균 호출 {calls:.2f} (보정 시점 {fmt(base.get('calls_mean_in_sample'), False)})  "
              f"첫 산출물 Q 중앙값 {fmt(qmed, False)} (보정 시점 {fmt(b_q, False)})")
        print(f"  판정: {verdict}")
        report.append({"profile": prof, "model": m, "n": n, "accept_rate": acc, "escalate_rate": esc, "calls_mean": calls,
                       "q1_median": qmed, "baseline": {k: base.get(k) for k in ("accept_rate_in_sample", "escalate_rate_in_sample",
                                                                             "calls_mean_in_sample", "Q_median")},
                       "verdict": verdict})
    out = Path(args.runs) / f"monitor_{datetime.now():%Y%m%d_%H%M%S}.json"
    try:
        out.write_text(json.dumps({"time": datetime.now().isoformat(timespec="seconds"), "n_live": len(rows),
                                   "n_uncalibrated": len(unc), "groups": report}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n기록: {out}")
    except Exception as e:  # noqa: BLE001
        print(f"(기록 생략: {e})")
    if flag:
        print("재보정 절차: 보정_운영가이드.md 3절 (Drive 원본 폴더에서 scripts\\calibrate_anchor.py · 탭 2 프로파일 tab2_* 는 10절 scripts\\calibrate_tab2.py)")
    return 1 if flag or unc else 0


if __name__ == "__main__":
    sys.exit(main())
