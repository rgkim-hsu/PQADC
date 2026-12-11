# -*- coding: utf-8 -*-
# EXPERT_RECHECK_1121  전문가 준거 타당도(P1, P2) 재계산. 읽기 전용. 논문 21차 제5장 제2절, 표 5-3, 부록 8의 값을 재현한다.
# 사용: python _expert_recheck_20261121.py <expert_ratings_long.csv> <expert_sampling_key.csv> <rq2_joined_v1.csv> <strict_replay_result_20261116.json>
import sys, json
import numpy as np, pandas as pd
from scipy.stats import spearmanr, fisher_exact
sys.stdout.reconfigure(encoding="utf-8")
d = pd.read_csv(sys.argv[1]); key = pd.read_csv(sys.argv[2]); jo = pd.read_csv(sys.argv[3]); J = json.load(open(sys.argv[4], encoding="utf-8"))
tau = {m: J[m]["base"]["tau"] for m in ("gemma", "qwen", "ministral")}          # 확정 작동점(τS ×0.8, τV ×1.2)
ACTUAL_REP = {"E09": 1, "E13": 1}                                                # 패킷 생성 오류로 실제 평정된 반복
idx = jo.set_index(["doc_id", "model", "rep"])
rows = []
for r in key.itertuples():
    o = idx.loc[(r.doc_id, r.model, ACTUAL_REP.get(r.eid, r.rep))]; t = tau[r.model]
    gate = (not bool(o.hard_violation)) and o.Q >= t["tau_Q"] and o.S >= t["tau_S"] and o.C >= t["tau_C"]   # Acc(D), 식 (4.6)
    rows.append(dict(eid=r.eid, q_key=r.q, q=o.q, gate=gate, gate_key=bool(r.gate_pass)))
R = pd.DataFrame(rows).set_index("eid")
R["cons"] = d.groupby("eid").total.median()                                     # 합의 점수 = 총점의 평정자 간 중앙값
R["ok"] = d.groupby("eid").adopt.median() >= 3                                  # 채택 가능 = 종합 판정 중앙값 3 이상
rho, p2 = spearmanr(R.cons, R.q); print("P1 rho %.3f  one-sided p %.3f" % (rho, p2 / 2))
print("   per rater", [round(spearmanr(d[d.rater == ra].set_index("eid").total.loc[R.index], R.q)[0], 2) for ra in ("R1", "R2", "R3")])
print("   ledger-q rho %.3f (정정 전)" % spearmanr(R.cons, R.q_key)[0])
rng = np.random.default_rng(int(sys.argv[5]) if len(sys.argv) > 5 else 20261121); bs = []
x, y = R.cons.values, R.q.values
for _ in range(10000):
    i = rng.integers(0, 30, 30)
    if len(set(x[i])) > 1 and len(set(y[i])) > 1: bs.append(spearmanr(x[i], y[i])[0])
print("   bootstrap 95%% CI [%.2f, %.2f]" % tuple(np.percentile(bs, [2.5, 97.5])))
for g in ("gate", "gate_key"):
    G = R[g]; a = R.ok[G]; b = R.ok[~G]
    p = fisher_exact([[a.sum(), len(a) - a.sum()], [b.sum(), len(b) - b.sum()]], alternative="greater")[1]
    print("P2 %-8s pass %d / fail %d  adopt %.1f%% vs %.1f%%  Fisher one-sided p %.2f" % (g, G.sum(), (~G).sum(), a.mean() * 100, b.mean() * 100, p))
tier = pd.cut(R.q, [-1, 0.5537, 0.5723, 2], right=False, labels=["하", "중", "상"])
print("tertile n", tier.value_counts().reindex(["하", "중", "상"]).tolist(), "adopt %", [round(R.ok[tier == t].mean() * 100) for t in ("하", "중", "상")])
