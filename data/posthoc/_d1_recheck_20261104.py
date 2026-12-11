# 전문가 평정 수치 재계산 점검 (expert_ratings_long.csv + Bot@re-view\3_RESULT\expert_rating\expert_sampling_key.csv)
import pandas as pd, numpy as np, pingouin as pg
from scipy.stats import spearmanr, fisher_exact, rankdata
from sklearn.metrics import cohen_kappa_score
d=pd.read_csv('expert_ratings_long.csv'); k=pd.read_csv('expert_sampling_key.csv')
print(pg.intraclass_corr(data=d,targets='eid',raters='rater',ratings='total')[['Type','ICC','CI95']])
A=d.pivot(index='eid',columns='rater',values='adopt')
for w in ('linear','quadratic'): print(w, np.mean([cohen_kappa_score(A[a],A[b],weights=w) for a,b in (('R1','R2'),('R1','R3'),('R2','R3'))]))
m=k.set_index('eid').join(d.groupby('eid').total.median().rename('cons')).join(d.groupby('eid').adopt.median().rename('ad'))
print('rho',spearmanr(m.cons,m.q)); c=m.cons.values; q=m.q.values; rng=np.random.default_rng(20260710)
bs=[spearmanr(c[i],q[i]).statistic for i in (rng.integers(0,30,30) for _ in range(1000))]; print('CI',np.percentile(bs,[2.5,97.5]))
ad=m.ad>=3; g=m.gate_pass; print('P2',ad[g].mean(),ad[~g].mean(),fisher_exact([[ad[g].sum(),(~ad[g]).sum()],[ad[~g].sum(),(~ad[~g]).sum()]],alternative='greater').pvalue)
