# -*- coding: utf-8 -*-
"""
replay_rq2.py — §8.3 구성 비교의 replay 엔진 (§5.4 알고리즘 충실 재생)

설계
----
- 회전(rotation) replay: 각 (문서, M_default)에서 rep k(k=1..5)를 D1 으로
  삼아 T 를 5회 재생. B1 의 5개 rep 와 rotation 별로 정확히 짝지어짐.
  후보 소진 순서는 k, k+1, ... (mod 5).
- 신호: rq2_signals.csv 의 Q·S·C·hard_violation (레퍼런스 무관 운영 신호).
  V = 후보 집합의 Q 표본 CV (§5.4 'variance({D1..Dr})' 의 조작화).
- 평가: 채택 결과의 품질은 레퍼런스 q(rq2_joined.csv)로 측정.
  → 의사결정은 운영 신호로, 성과 측정은 레퍼런스로 — 역할 분리(§7).
- 임계값(§5.5 분위 초기화, M_default 별 자체 이력 기준):
  τ_Q, τ_S, τ_C = 해당 모델 325 출력의 하위 20% 분위
  τ_V = 해당 모델 셀별 Q-CV 중앙값 × 1.5

replay 관례 (논문 §8.3 에 명시할 사항)
--------------------------------------
1) Ensemble 결과 q = 구성원 3개 q 의 평균 (병합 산출물 재생 불가에 따른
   보수적 근사; 실제 항목 수준 병합은 이보다 나을 수 있음)
2) Ensemble 비용 = 기존 후보 재사용 + 타 계열 2회 신규 생성 (= +2 호출)
3) Escalate 결과 q = 보유 후보 중 최고 Q 후보의 q (인간 검토 큐 관례),
   호출 수는 소진분만 집계하고 escalate 플래그 별도 보고
"""

from __future__ import annotations
import numpy as np
import pandas as pd

R_MAX = 2
QUANTILE = 0.20
V_MULT = 1.5
MODELS = ["gemma", "qwen", "ministral"]


def thresholds_for(sig: pd.DataFrame, m: str,
                   mult_S: float = 1.0, mult_V: float = 1.0) -> dict:
    """§5.5 분위 초기화. mult_S/mult_V 는 ±20% 격자 탐색용 배율."""
    g = sig[sig.model == m].copy()
    g["P"] = 0.5 * g["Q"] + 0.5 * g["S"]     # 복합 프록시 (V 계측·후보 선택용)
    cell_cv = (g.groupby("doc_id")["P"]
                 .apply(lambda s: s.std(ddof=1) / s.mean() if s.mean() > 0 else 0.0))
    return {
        "tau_Q": g["Q"].quantile(QUANTILE),
        "tau_S": g["S"].quantile(QUANTILE) * mult_S,
        "tau_C": g["C"].quantile(QUANTILE),
        "tau_V": float(cell_cv.median() * V_MULT) * mult_V,
    }


def cv_of(vals: list[float]) -> float:
    a = np.asarray(vals, float)
    return float(a.std(ddof=1) / a.mean()) if len(a) > 1 and a.mean() > 0 else 0.0


def replay_T(cell: pd.DataFrame, others: dict, k: int, tau: dict) -> dict:
    """
    cell: M_default 의 해당 문서 5반복 (rep 1..5, 열 Q,S,C,hard_violation,q)
    others: {model: 해당 문서·rotation k 의 행} — 앙상블 구성원
    k: rotation 시작 rep (1..5)
    """
    order = [(k - 1 + i) % 5 + 1 for i in range(5)]
    rows = {int(r.rep): r for r in cell.itertuples()}
    P = {rep: 0.5 * r.Q + 0.5 * r.S for rep, r in rows.items()}   # 복합 프록시
    d1 = rows[order[0]]

    # hard rule 위반 → 즉시 Escalate
    if bool(d1.hard_violation):
        return {"path": "escalate_hard", "q": d1.q, "calls": 1, "escalated": True}

    # Accept 판정
    if d1.Q >= tau["tau_Q"] and d1.S >= tau["tau_S"] and d1.C >= tau["tau_C"]:
        return {"path": "accept", "q": d1.q, "calls": 1, "escalated": False}

    # Retry (r_max=2): V 계측
    cands = [d1]
    V = 0.0
    for r in range(1, R_MAX + 1):
        cands.append(rows[order[r]])
        V = cv_of([P[int(c.rep)] for c in cands])                 # V = 복합 프록시 산포
        best = max(cands, key=lambda c: P[int(c.rep)])            # 선택도 복합 프록시
        if V <= tau["tau_V"] and best.Q >= tau["tau_Q"]:
            return {"path": f"retry{r}", "q": best.q, "calls": 1 + r, "escalated": False}

    # V 높음 → Ensemble (3계열, 각자 rotation k 의 rep; hard 위반 없어야)
    if V > tau["tau_V"]:
        members = list(others.values())
        if all(not bool(m.hard_violation) for m in members):
            q_ens = float(np.mean([m.q for m in members]))
            return {"path": "ensemble", "q": q_ens,
                    "calls": (1 + R_MAX) + 2, "escalated": False}

    # 종착: Escalate
    best = max(cands, key=lambda c: P[int(c.rep)])
    return {"path": "escalate", "q": best.q, "calls": 1 + R_MAX, "escalated": True}


def run_replay(joined: pd.DataFrame, m_default: str,
               mult_S: float = 1.0, mult_V: float = 1.0) -> tuple[pd.DataFrame, pd.DataFrame]:
    tau = thresholds_for(joined, m_default, mult_S, mult_V)
    docs = sorted(joined.doc_id.unique())
    by = {(d, m): g.set_index("rep", drop=False)
          for (d, m), g in joined.groupby(["doc_id", "model"])}

    out_rows, path_rows = [], []
    for d in docs:
        cell = joined[(joined.doc_id == d) & (joined.model == m_default)]
        outcomes = {"B1": [], "B2": [], "T": []}
        calls = {"B1": [], "B2": [], "T": []}
        for k in range(1, 6):
            others = {m: by[(d, m)].loc[k] for m in MODELS}
            # B1: 무통제 단일 (rotation k 의 rep 그대로)
            q_b1 = float(others[m_default].q)
            outcomes["B1"].append(q_b1); calls["B1"].append(1)
            # B2: 전수 앙상블 (3계열 rep k 평균 — replay 관례 1과 동일 근사)
            q_b2 = float(np.mean([others[m].q for m in MODELS]))
            outcomes["B2"].append(q_b2); calls["B2"].append(3)
            # T: PQADC
            t = replay_T(cell, others, k, tau)
            outcomes["T"].append(t["q"]); calls["T"].append(t["calls"])
            path_rows.append({"doc_id": d, "m_default": m_default,
                              "rotation": k, **t})
        for cfg in ("B1", "B2", "T"):
            v = outcomes[cfg]
            out_rows.append({
                "doc_id": d, "config": cfg,
                "cv": cv_of(v),
                "q_min": float(np.min(v)),
                "mean_q": float(np.mean(v)),
                "n_calls": float(np.mean(calls[cfg])),
            })
    return pd.DataFrame(out_rows), pd.DataFrame(path_rows)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--joined", default="rq2_joined.csv")
    ap.add_argument("-m", "--m-default", default="qwen", choices=MODELS)
    ap.add_argument("-o", "--output", default=None)
    args = ap.parse_args()

    joined = pd.read_csv(args.joined)
    tau = thresholds_for(joined, args.m_default)
    print(f"M_default={args.m_default}, 임계값: " +
          ", ".join(f"{k}={v:.4f}" for k, v in tau.items()))
    res, paths = run_replay(joined, args.m_default)
    out = args.output or f"rq2_replay_{args.m_default}.csv"
    res.to_csv(out, index=False, encoding="utf-8-sig")
    paths.to_csv(out.replace(".csv", "_paths.csv"), index=False, encoding="utf-8-sig")
    print(f"저장: {out}")
    print("\n경로 분포:")
    print(paths.path.value_counts().to_string())
