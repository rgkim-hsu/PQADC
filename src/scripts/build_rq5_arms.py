# -*- coding: utf-8 -*-
"""
build_rq5_arms.py — RQ5 세 팔(T · B1-하단 · B1-전형)의 사전 등록 확정 (7.4.2절)

이 스크립트가 select_rq5_b1.py 를 대체한다. 두 규칙을 따로 두었을 때
통제군 T와 대조군 표본이 같은 산출물로 겹치는 경우가 실제로 발생하였으므로,
세 팔을 하나의 배타적 절차로 통합한다.

설계
----
동일한 반복 생성 풀(프로젝트당 5건) 안에서 세 산출물을 서로 다른 규칙으로 뽑는다.
생성 조건이 완전히 동일하므로 세 팔의 차이는 오직 "어떤 절차로 골랐는가"이며,
이로써 통제 절차의 기여가 생성 변동과 분리된다(4.5절 replay 설계와 동일한 논리).

  T        = PQADC 절차가 채택한 산출물. 첫 후보 D1 = rep 1 에서 시작한다.
             rep 1 은 통제가 없었다면 그대로 받았을 첫 출력이므로, 통제는
             그 위에서만 작동한다.
  B1-하단  = T를 제외한 나머지 가운데 의미 정합 C가 최소인 산출물.
             (동점 시 Q 최소 → rep 최소)
  B1-전형  = T와 B1-하단을 제외한 나머지 가운데 고정 시드 무작위 1건.

세 규칙은 구성상 배타적이므로 어떤 경우에도 산출물이 겹치지 않는다.

용어에 대하여
------------
B1-하단을 "통제가 기각하였을 후보"라고 부르지 않는다. 이 규칙은 풀 내부의
상대적 최소를 뽑을 뿐이며, 그 후보가 실제로 채택 관문을 통과하는지는 별개의
사실이다. 본 스크립트는 선정된 각 산출물이 관문을 통과하는지를 함께 판정하여
대장에 기록하고, 통과 여부를 결과와 함께 보고하도록 한다.

임계값
------
τ_Q, τ_S, τ_C = 본 풀 출력의 하위 20% 분위, τ_V = 프로젝트별 P-CV 중앙값 × 1.5.
RQ2 풀의 임계값을 재사용하지 않는 이유는 산출물 템플릿이 달라 구조 신호 S의
분포가 서로 비교 불가능하기 때문이다(7.4.2절).

실행
----
  python build_rq5_arms.py -s rq5_b1_signals.csv -o rq5_arms.csv
"""

from __future__ import annotations
import argparse
import hashlib
import json
import random
from pathlib import Path

import numpy as np
import pandas as pd

REG_DATE = "20260906"
QUANTILE = 0.20
V_MULT = 1.5
R_MAX = 2
D1_REP = 1


def replay_t(g: pd.DataFrame, tau: dict) -> dict:
    """§4.3 PQADC 를 D1 = rep 1 에서 재생. 반환: 채택 rep·경로·호출 수."""
    rows = {int(r.rep): r for r in g.itertuples()}
    order = sorted(rows)                      # 후보 소진 순서 rep 1,2,3,...
    d1 = rows[D1_REP]

    if bool(d1.hard_violation):
        return {"rep": D1_REP, "path": "escalate_hard", "calls": 1, "V": 0.0}

    if d1.Q >= tau["Q"] and d1.S >= tau["S"] and d1.C >= tau["C"]:
        return {"rep": D1_REP, "path": "accept", "calls": 1, "V": 0.0}

    cands, V = [d1], 0.0
    for r in range(1, R_MAX + 1):
        cands.append(rows[order[r]])
        Ps = [c.P for c in cands]
        V = float(np.std(Ps, ddof=1) / np.mean(Ps)) if np.mean(Ps) > 0 else 0.0
        best = max(cands, key=lambda c: c.P)
        if V <= tau["V"] and best.Q >= tau["Q"]:
            return {"rep": int(best.rep), "path": f"retry{r}", "calls": 1 + r, "V": V}

    best = max(cands, key=lambda c: c.P)
    # 앙상블은 항목 수준 병합 산출물을 요구하나 본 실험은 단일 계열 풀이므로
    # 발동 시 보수적으로 Escalate 로 처리하고 그 사실을 경로에 남긴다.
    path = "escalate_after_ensemble_trigger" if V > tau["V"] else "escalate"
    return {"rep": int(best.rep), "path": path, "calls": 1 + R_MAX, "V": V}


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ5 세 팔 사전 등록 확정")
    ap.add_argument("-s", "--signals", default="rq5_b1_signals.csv")
    ap.add_argument("-o", "--output", default="rq5_arms.csv")
    args = ap.parse_args()

    df = pd.read_csv(args.signals)
    need = {"doc_id", "rep", "Q", "S", "C", "hard_violation"}
    if need - set(df.columns):
        raise SystemExit(f"[중단] 열 누락: {sorted(need - set(df.columns))}")
    df["hard_violation"] = df["hard_violation"].fillna(False).astype(bool)
    df["C"] = df["C"].fillna(1.0)
    df["P"] = 0.5 * df["Q"] + 0.5 * df["S"]

    tau = {c: float(df[c].quantile(QUANTILE)) for c in ("Q", "S", "C")}
    cv = df.groupby("doc_id")["P"].apply(
        lambda x: x.std(ddof=1) / x.mean() if x.mean() > 0 else 0.0)
    tau["V"] = float(cv.median() * V_MULT)

    def gate(r) -> bool:
        return bool(r.Q >= tau["Q"] and r.S >= tau["S"] and r.C >= tau["C"]
                    and not r.hard_violation)

    rows, ledger = [], []
    for proj, g in df.groupby("doc_id"):
        g = g.sort_values("rep")
        t = replay_t(g, tau)
        t_rep = t["rep"]

        rest = g[g.rep != t_rep]
        low_rep = int(rest.sort_values(["C", "Q", "rep"]).iloc[0].rep)

        pool = sorted(set(g.rep) - {t_rep, low_rep})
        seed = int(hashlib.sha256(f"typical|{proj}|{REG_DATE}".encode()).hexdigest(), 16) % (2 ** 31)
        typ_rep = random.Random(seed).choice(pool)

        assert len({t_rep, low_rep, typ_rep}) == 3, "세 팔이 겹쳤습니다"

        for arm, rep in (("T", t_rep), ("B1-하단", low_rep), ("B1-전형", typ_rep)):
            r = g[g.rep == rep].iloc[0]
            rows.append({
                "프로젝트": proj, "팔": arm, "rep": int(rep),
                "파일": f"{proj}_r{int(rep)}_qwen_ADR.md",
                "Q": round(float(r.Q), 4), "S": round(float(r.S), 4),
                "C": round(float(r.C), 4), "P": round(float(r.P), 4),
                "hard": bool(r.hard_violation),
                "관문": "통과" if gate(r) else "미통과",
                "경로": t["path"] if arm == "T" else "—",
                "생성호출": t["calls"] if arm == "T" else 1,
            })
        ledger.append({
            "project": str(proj), "tau": {k: round(v, 4) for k, v in tau.items()},
            "T": {"rep": t_rep, "path": t["path"], "calls": t["calls"], "V": round(t["V"], 4)},
            "B1_low": {"rep": low_rep, "rule": "T 제외 후 C 최소 → Q 최소 → rep 최소",
                       "gate_pass": bool(gate(g[g.rep == low_rep].iloc[0]))},
            "B1_typical": {"rep": typ_rep, "rule": "T·하단 제외 후 고정 시드 무작위",
                           "pool": pool,
                           "seed_formula": f"sha256('typical|{proj}|{REG_DATE}')"},
            "signals": g[["rep", "Q", "S", "C", "P", "hard_violation"]].round(4).to_dict("records"),
        })

    out = pd.DataFrame(rows)
    out.to_csv(args.output, index=False, encoding="utf-8-sig")
    Path(args.output).with_suffix(".json").write_text(json.dumps(
        {"registered_at": REG_DATE, "D1_rep": D1_REP, "r_max": R_MAX,
         "quantile": QUANTILE, "v_mult": V_MULT,
         "tau": {k: round(v, 4) for k, v in tau.items()},
         "note": "세 팔은 동일 생성 풀 내부에서 배타적으로 선정됨 (7.4.2절)",
         "arms": ledger}, ensure_ascii=False, indent=1), encoding="utf-8")

    pd.set_option("display.width", 220)
    print("τ_Q=%.4f  τ_S=%.4f  τ_C=%.4f  τ_V=%.4f" % (tau["Q"], tau["S"], tau["C"], tau["V"]))
    print()
    print(out.to_string(index=False))
    print()
    paths = [L["T"]["path"] for L in ledger]
    print("경로 분포:", {p: paths.count(p) for p in sorted(set(paths))},
          f"| 평균 생성 호출 {np.mean([L['T']['calls'] for L in ledger]):.2f}회")
    npass = sum(1 for L in ledger if L["B1_low"]["gate_pass"])
    print(f"B1-하단 가운데 채택 관문을 통과하는 것 {npass}/{len(ledger)}건 "
          f"— '통제가 기각하였을 후보'로 서술하지 말 것")
    for c in ("Q", "S", "C"):
        if df[c].nunique() == 1:
            print(f"⚠ 신호 {c}가 전 산출물에서 상수({df[c].iloc[0]})입니다 — 판정에 기여하지 못함")
    print(f"\n저장: {args.output} , {Path(args.output).with_suffix('.json').name}")


if __name__ == "__main__":
    main()
