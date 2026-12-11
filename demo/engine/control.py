# -*- coding: utf-8 -*-
"""
control.py — PQADC 결정 함수의 '단계 노출판'

replay_rq2.replay_T 와 같은 분기 순서를 한 단계씩 실행하면서, 화면에 보여 줄
후보별 신호·판정·분기 사유를 기록한다. 로직은 replay_T 를 그대로 따르며
(식 3.12, 알고리즘 3-1), tests/test_thesis_numbers.py 가 325회 재생 전부에서
replay_T 와 경로·호출 수·채택 q 가 같은지 확인한다.

LIVE 실행(pipeline.py)도 같은 next_action() 을 써서, 후보를 하나 생성할 때마다
다음 행동(수용/재시도/앙상블/상향 위임)을 결정한다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

R_MAX = 2


def P(c: dict) -> float:
    """복합 프록시 P = 0.5·Q + 0.5·S (후보 순위·V 계측용)."""
    return 0.5 * float(c["Q"]) + 0.5 * float(c["S"])


def cv_of(vals) -> float:
    a = np.asarray(list(vals), float)
    return float(a.std(ddof=1) / a.mean()) if len(a) > 1 and a.mean() > 0 else 0.0


def acc_detail(c: dict, tau: dict) -> dict:
    """정의 3.5 수용 조건 Acc(D)의 항별 판정."""
    return {
        "hard_ok": not bool(c["hard"]),
        "Q_ok": float(c["Q"]) >= tau["tau_Q"],
        "S_ok": float(c["S"]) >= tau["tau_S"],
        "C_ok": float(c["C"]) >= tau["tau_C"],
    }


def acc(c: dict, tau: dict) -> bool:
    return all(acc_detail(c, tau).values())


@dataclass
class State:
    tau: dict
    cands: list = field(default_factory=list)       # m_default 후보 (생성 순서)
    members: list | None = None                     # 앙상블 구성원 (3계열)
    steps: list = field(default_factory=list)
    done: dict | None = None


def next_action(st: State) -> str:
    """
    현재 상태에서 다음 행동을 결정한다.
    반환: 'generate'(재시도 후보 1개 필요) | 'ensemble'(3계열 구성원 필요) | 'done'
    완료 시 st.done = {path, chosen(rep 또는 None), calls, escalated, reason}
    """
    tau, cands = st.tau, st.cands
    if st.done:
        return "done"

    # 앙상블 구성원이 들어온 뒤의 판정
    if st.members is not None:
        hard_any = any(bool(m["hard"]) for m in st.members)
        if not hard_any:
            rep = max(st.members, key=P)
            st.steps.append({"kind": "ensemble", "ok": True,
                             "msg": "3계열 구성원 모두 hard 위반 없음 → Ensemble 채택",
                             "members": [m["id"] for m in st.members]})
            st.done = {"path": "ensemble", "chosen": rep["id"], "calls": (1 + R_MAX) + 2,
                       "escalated": False, "reason": "V > τ_V, Φ(D_i)=1"}
            return "done"
        st.steps.append({"kind": "ensemble", "ok": False,
                         "msg": "구성원 중 hard 위반 → 앙상블 불가, 상향 위임"})
        best = max(cands, key=P)
        st.done = {"path": "escalate", "chosen": best["id"], "calls": 1 + R_MAX,
                   "escalated": True, "reason": "앙상블 구성원 hard 위반"}
        return "done"

    if not cands:
        return "generate"

    d1 = cands[0]
    if len(cands) == 1:
        det = acc_detail(d1, tau)
        if bool(d1["hard"]):
            st.steps.append({"kind": "gate", "cand": d1["id"], "acc": det,
                             "msg": "hard 규칙 위반 → 즉시 Escalate (식 3.12 첫 행)"})
            st.done = {"path": "escalate_hard", "chosen": d1["id"], "calls": 1,
                       "escalated": True, "reason": "hard(D₁)=1"}
            return "done"
        if all(det.values()):
            st.steps.append({"kind": "gate", "cand": d1["id"], "acc": det,
                             "msg": "Acc(D₁)=1 → Accept"})
            st.done = {"path": "accept", "chosen": d1["id"], "calls": 1,
                       "escalated": False, "reason": "Acc(D₁)=1"}
            return "done"
        failed = [k[0] for k, v in det.items() if not v]
        st.steps.append({"kind": "gate", "cand": d1["id"], "acc": det,
                         "msg": f"Acc(D₁)=0 (미달: {', '.join(failed)}) → Retry"})
        return "generate"

    # 재시도 이후 (r = len(cands)-1)
    r = len(cands) - 1
    V = cv_of(P(c) for c in cands)
    best = max(cands, key=P)
    ok = V <= tau["tau_V"] and float(best["Q"]) >= tau["tau_Q"]
    st.steps.append({"kind": "retry", "r": r, "V": V, "best": best["id"],
                     "V_ok": V <= tau["tau_V"], "Q_ok": float(best["Q"]) >= tau["tau_Q"],
                     "msg": (f"재시도 {r}: V={V:.4f} {'≤' if V <= tau['tau_V'] else '>'} τ_V, "
                             f"argmax P = {best['id']} (Q {float(best['Q']):.4f} "
                             f"{'≥' if float(best['Q']) >= tau['tau_Q'] else '<'} τ_Q)" + (" → Accept" if ok else ""))})
    if ok:
        st.done = {"path": f"retry{r}", "chosen": best["id"], "calls": 1 + r,
                   "escalated": False, "reason": "V ≤ τ_V ∧ max Q ≥ τ_Q"}
        return "done"
    if r < R_MAX:
        return "generate"
    if V > tau["tau_V"]:
        return "ensemble"
    st.steps.append({"kind": "escalate", "msg": "재시도 소진, V ≤ τ_V 이나 Q 미달 → Escalate"})
    st.done = {"path": "escalate", "chosen": best["id"], "calls": 1 + R_MAX,
               "escalated": True, "reason": "그 외 (식 3.12 마지막 행)"}
    return "done"


def run_trace(order: list[dict], members: list[dict] | None, tau: dict) -> State:
    """미리 확보된 후보(회전 순서)와 앙상블 구성원으로 결정 궤적을 끝까지 계산."""
    st = State(tau=tau)
    i = 0
    while True:
        a = next_action(st)
        if a == "done":
            return st
        if a == "generate":
            st.cands.append(order[i])
            i += 1
        elif a == "ensemble":
            if not members:
                st.steps.append({"kind": "ensemble", "ok": False,
                                 "msg": "V > τ_V 이나 타 계열 후보 없음(이 풀에는 단일 계열만 존재) → Escalate"})
                best = max(st.cands, key=P)
                st.done = {"path": "escalate", "chosen": best["id"], "calls": 1 + R_MAX,
                           "escalated": True, "reason": "앙상블 구성원 없음"}
                return st
            st.members = members
