# -*- coding: utf-8 -*-
r"""
rq2_statistical_analysis_repro_20261202.py
표 4-3과 H1~H3 검정의 재현 스크립트(2026-12-02 작성).
원래의 rq2_statistical_analysis.py는 실험 기록 묶음(05_실험기록, rgApexAI\Bot@re-view)에서 찾지 못하였다.
이 스크립트는 같은 입력(rq2_joined.csv의 q, rq2_signals.csv의 Q, S, C, hard)과 같은 재생 엔진(replay_rq2.py)으로
표 4-3의 값과 검정 결과를 다시 계산하여 논문 값과 대조한다. 새 생성, 새 채점은 없다.
검정: 문서 단위 짝지은 Wilcoxon 부호순위 단측(H1: CV_T < CV_B1, H2: min_T > min_B1), matched-pairs rank-biserial r,
      Holm-Bonferroni(H1, H2 두 검정), 하위 10% 분위의 문서 클러스터 부트스트랩 95% CI(seed 20260708).
"""
import sys, json, hashlib
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
sys.path.insert(0, '.')
import replay_rq2 as R
J = pd.read_csv('in/rq2_joined.csv'); S = pd.read_csv('in/rq2_signals.csv')
base = S[['doc_id','model','rep','Q','S','C','hard_violation']].merge(J[['doc_id','model','rep','q']], on=['doc_id','model','rep'])
m = 'qwen'; t = R.thresholds_for(base, m, 0.8, 1.2)
res, paths = R.run_replay(base, m, 0.8, 1.2)
docs = sorted(base.doc_id.unique())
by = {(d, mm): g.set_index('rep', drop=False) for (d, mm), g in base.groupby(['doc_id','model'])}
pool = {'B1': [], 'B2': [], 'T': []}; cluster = {'B1': {}, 'B2': {}, 'T': {}}
for d in docs:
    cell = base[(base.doc_id == d) & (base.model == m)]
    for k in range(1, 6):
        o = {mm: by[(d, mm)].loc[k] for mm in R.MODELS}
        v = {'B1': float(o[m].q), 'B2': float(np.mean([o[mm].q for mm in R.MODELS])), 'T': float(R.replay_T(cell, o, k, t)['q'])}
        for c in v: pool[c].append(v[c]); cluster[c].setdefault(d, []).append(v[c])
w = res.pivot(index='doc_id', columns='config')
def rb(x, y):
    d = np.asarray(x) - np.asarray(y); d = d[d != 0]; rk = pd.Series(np.abs(d)).rank().values
    return float((rk[d > 0].sum() - rk[d < 0].sum()) / rk.sum())
out = {}
for c in ('B1', 'B2', 'T'):
    rng = np.random.default_rng(20260708); bs = []
    for _ in range(2000):
        pick = rng.choice(docs, len(docs), replace=True)
        bs.append(np.quantile(np.concatenate([cluster[c][d] for d in pick]), 0.10))
    out[c] = dict(mean_overall=float(w['mean_q'][c].median()), cv_pct=float(w['cv'][c].median() * 100),
                  q_p10=float(np.quantile(pool[c], 0.10)), q_p10_ci=[float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
                  min=float(w['q_min'][c].median()), calls=float(w['n_calls'][c].mean()))
p1 = wilcoxon(w['cv']['T'], w['cv']['B1'], alternative='less').pvalue
p2 = wilcoxon(w['q_min']['T'], w['q_min']['B1'], alternative='greater').pvalue
ps = sorted([('H1', p1), ('H2', p2)], key=lambda x: x[1]); holm = {}
for i, (h, p) in enumerate(ps): holm[h] = min(1.0, max(p * (len(ps) - i), max(holm.values()) if holm else 0))
vc = paths.path.value_counts(); n = len(paths)
out['tests'] = dict(H1_p=float(p1), H1_p_holm=holm['H1'], H1_r=rb(w['cv']['T'], w['cv']['B1']),
                    H2_p=float(p2), H2_p_holm=holm['H2'], H2_r=rb(w['q_min']['T'], w['q_min']['B1']),
                    H3_cost=out['T']['calls'] < out['B2']['calls'], H3_noninferior=out['T']['cv_pct'] <= 1.1 * out['B2']['cv_pct'],
                    retry=float(sum(v for k, v in vc.items() if k.startswith('retry')) / n), ensemble=float(vc.get('ensemble', 0) / n),
                    escalate=float((vc.get('escalate', 0) + vc.get('escalate_hard', 0)) / n), accept=float(vc.get('accept', 0) / n))
THESIS = {'B1': dict(mean_overall=0.5542, cv_pct=6.68, q_p10=0.484, min=0.4985, calls=1.0),
          'B2': dict(mean_overall=0.5573, cv_pct=2.59, q_p10=0.532, min=0.5388, calls=3.0),
          'T': dict(mean_overall=0.5592, cv_pct=4.59, q_p10=0.500, min=0.5298, calls=1.63)}
chk = {c: {k: (round(out[c][k], 4), v, abs(out[c][k] - v) < (0.006 if k == 'cv_pct' else 0.0011 if k == 'q_p10' else 0.006 if k == 'calls' else 0.00006))
           for k, v in THESIS[c].items()} for c in THESIS}
out['check_vs_table_4_3'] = chk
out['inputs'] = {f: hashlib.sha256(open(f, 'rb').read()).hexdigest()[:16] for f in ('in/rq2_joined.csv', 'in/rq2_signals.csv', 'replay_rq2.py')}
json.dump(out, open('rq2_statistical_analysis_repro_result_20261202.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=float)
print(json.dumps(chk, ensure_ascii=False)); print(json.dumps(out['tests'], ensure_ascii=False))
for c in ('B1','B2','T'): print(c, 'p10 CI', [round(x,3) for x in out[c]['q_p10_ci']])
