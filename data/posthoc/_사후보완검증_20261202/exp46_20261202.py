# -*- coding: utf-8 -*-
"""
exp46.py  사후 보완 검증 (2026-12-02)
동결 생성 풀 975건의 재계산만 한다. 새 생성, 새 채점, 새 LLM 호출 없음.
사전 등록 판정(H1~H8)과 주 분석 수치는 바꾸지 않는다.

입력
  in/rq2_joined.csv   레퍼런스 q(5종 overall의 중앙값)   05_실험기록과 md5 동일
  in/rq2_signals.csv  운영 신호 Q, S, C, hard(규칙 v1.0) 05_실험기록과 md5 동일
  in/similarity_*_as_reference_20260706_183005.xlsx  레퍼런스별 overall(RQ2 채점 원자료)
  replay_rq2.py       재생 엔진(원본 그대로, 수정하지 않음)

실험
  S0 주 분석 재현(작동점, 9격자 J)
  S1 재시도 분기 교정 재생, 3계열(식 3.12 수용 조건과 hard 재확인)
  S2 작동점 표본 밖 검증: 문서 층화 5겹 교차 검증, 20회 반복
  S3 레퍼런스 하나 빼기(q를 남은 4종의 중앙값으로)
  S4 작동점의 계열 간 이식(재보정 유무)
  S5 신호 하나씩 끄기
  S6 임계값 격자 확장
실행: 이 파일과 replay_rq2.py, in\\ 폴더(rq2_joined.csv, rq2_signals.csv, similarity_*.xlsx 5개)가 있는 폴더에서 python exp46_20261202.py
"""
import json, hashlib, glob, sys
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
sys.path.insert(0, '.')
import replay_rq2 as R

LAM = 20.0
MODELS = R.MODELS
OUT = {}

def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()[:16]

# ---------- 입력 ----------
J = pd.read_csv('in/rq2_joined.csv')
S = pd.read_csv('in/rq2_signals.csv')
base = S[['doc_id', 'model', 'rep', 'Q', 'S', 'C', 'hard_violation']].merge(J[['doc_id', 'model', 'rep', 'q']], on=['doc_id', 'model', 'rep'])
assert len(base) == 975
refs = {}
for f in sorted(glob.glob('in/similarity_*_as_reference_*.xlsx')):
    d = pd.read_excel(f); r = d.reference_model.iloc[0]
    d['doc_id'] = d.document_id.str.replace(r'_r\d+$', '', regex=True)
    d['rep'] = d.document_id.str.extract(r'_r(\d+)$')[0].astype(int)
    refs[r] = d[['doc_id', 'rep', 'comparison_model', 'overall_score']].rename(columns={'comparison_model': 'model', 'overall_score': r})
W = None
for r, d in refs.items(): W = d if W is None else W.merge(d, on=['doc_id', 'model', 'rep'])
REFS = list(refs)
base = base.merge(W, on=['doc_id', 'model', 'rep'])
assert np.allclose(base[REFS].median(axis=1), base.q), 'q != 5종 중앙값'
OUT['inputs'] = {'rq2_joined.csv': sha('in/rq2_joined.csv'), 'rq2_signals.csv': sha('in/rq2_signals.csv'),
                 'replay_rq2.py': sha('replay_rq2.py'), **{f.split('/')[-1]: sha(f) for f in sorted(glob.glob('in/similarity_*'))},
                 'q_definition_check': 'q = 5종 레퍼런스 overall_score의 중앙값 (975건 일치)'}
DOCS = sorted(base.doc_id.unique())
DTYPE = {d: ('patent' if d[:2].isdigit() else 'report') for d in DOCS}

# ---------- 공통 ----------
def taus(df, m, mS=1.0, mV=1.0, mQ=1.0, mC=1.0):
    t = R.thresholds_for(df, m, mS, mV)
    t['tau_Q'] *= mQ; t['tau_C'] *= mC
    return t

def acc(c, t):
    return (not bool(c.hard_violation)) and c.Q >= t['tau_Q'] and c.S >= t['tau_S'] and c.C >= t['tau_C']

def replay(cell, others, k, t, mode='base'):
    """mode base: replay_rq2.replay_T와 같음. strict: 식 3.12의 수용 조건 + 재시도 후보 hard 재확인."""
    if mode == 'base':
        return R.replay_T(cell, others, k, t)
    order = [(k - 1 + i) % 5 + 1 for i in range(5)]
    rows = {int(r.rep): r for r in cell.itertuples()}
    P = {rep: 0.5 * r.Q + 0.5 * r.S for rep, r in rows.items()}
    d1 = rows[order[0]]
    if bool(d1.hard_violation):
        return dict(path='escalate_hard', q=d1.q, calls=1, escalated=True)
    if acc(d1, t):
        return dict(path='accept', q=d1.q, calls=1, escalated=False)
    cands = [d1]; V = 0.0
    for r in range(1, R.R_MAX + 1):
        new = rows[order[r]]; cands.append(new)
        if bool(new.hard_violation):
            return dict(path='escalate_hard_retry', q=new.q, calls=1 + r, escalated=True)
        V = R.cv_of([P[int(c.rep)] for c in cands])
        el = [c for c in cands if acc(c, t)]
        if V <= t['tau_V'] and el:
            b = max(el, key=lambda c: P[int(c.rep)])
            return dict(path=f'retry{r}', q=b.q, calls=1 + r, escalated=False)
    if V > t['tau_V']:
        mem = list(others.values())
        if all(not bool(x.hard_violation) for x in mem):
            return dict(path='ensemble', q=float(np.mean([x.q for x in mem])), calls=(1 + R.R_MAX) + 2, escalated=False)
    b = max(cands, key=lambda c: P[int(c.rep)])
    return dict(path='escalate', q=b.q, calls=1 + R.R_MAX, escalated=True)

def run(df, m, t, docs=None, mode='base', qcol='q'):
    """문서별 B1, B2, T의 CV, q_min, 호출. qcol로 평가 점수를 바꿀 수 있다(S3)."""
    docs = DOCS if docs is None else docs
    d2 = df.copy(); d2['q'] = d2[qcol]
    by = {(d, mm): g.set_index('rep', drop=False) for (d, mm), g in d2.groupby(['doc_id', 'model'])}
    rows, paths = [], []
    for d in docs:
        cell = d2[(d2.doc_id == d) & (d2.model == m)]
        o = {c: [] for c in ('B1', 'B2', 'T')}; calls = []
        for k in range(1, 6):
            oth = {mm: by[(d, mm)].loc[k] for mm in MODELS}
            o['B1'].append(float(oth[m].q)); o['B2'].append(float(np.mean([oth[mm].q for mm in MODELS])))
            r_ = replay(cell, oth, k, t, mode); o['T'].append(float(r_['q'])); calls.append(r_['calls'])
            paths.append(dict(doc_id=d, k=k, path=r_['path'], calls=r_['calls'], q=float(r_['q'])))
        rows.append(dict(doc_id=d, cv_B1=R.cv_of(o['B1']), cv_B2=R.cv_of(o['B2']), cv_T=R.cv_of(o['T']),
                         qmin_B1=min(o['B1']), qmin_B2=min(o['B2']), qmin_T=min(o['T']), calls_T=float(np.mean(calls))))
    return pd.DataFrame(rows), pd.DataFrame(paths)

def rb(x, y):
    d = np.asarray(x) - np.asarray(y); d = d[d != 0]
    if len(d) == 0: return 0.0
    rk = pd.Series(np.abs(d)).rank().values
    return float((rk[d > 0].sum() - rk[d < 0].sum()) / rk.sum())

def wil(a, b, alt):
    try: return float(wilcoxon(a, b, alternative=alt).pvalue)
    except ValueError: return float('nan')

def summ(res, P=None):
    s = dict(n_docs=int(len(res)),
             cv_B1=float(res.cv_B1.median() * 100), cv_B2=float(res.cv_B2.median() * 100), cv_T=float(res.cv_T.median() * 100),
             qmin_B1=float(res.qmin_B1.median()), qmin_B2=float(res.qmin_B2.median()), qmin_T=float(res.qmin_T.median()),
             calls_T=float(res.calls_T.mean()),
             H1_p=wil(res.cv_T, res.cv_B1, 'less'), H1_r=rb(res.cv_T, res.cv_B1),
             H2_p=wil(res.qmin_T, res.qmin_B1, 'greater'), H2_r=rb(res.qmin_T, res.qmin_B1))
    if P is not None:
        vc = P.path.value_counts()
        s['paths'] = {k: int(v) for k, v in vc.items()}
    return s

def J_of(res, lam=LAM):
    cost = res.calls_T.mean(); loss = res.qmin_B2.median() - res.qmin_T.median()
    return float(cost + lam * loss), float(cost), float(loss)

GRID = [(a, b) for a in (0.8, 1.0, 1.2) for b in (0.8, 1.0, 1.2)]
fmt = lambda s: 'CV %.2f(B1 %.2f) qmin %.4f(B1 %.4f) calls %.3f H1 p=%.2g r=%.3f H2 p=%.2g r=%.3f' % (
    s['cv_T'], s['cv_B1'], s['qmin_T'], s['qmin_B1'], s['calls_T'], s['H1_p'], s['H1_r'], s['H2_p'], s['H2_r'])

# ---------- S0 ----------
print('== S0 주 분석 재현')
OUT['S0'] = {}
for m in MODELS:
    g = {}
    for a, b in GRID:
        res, _ = run(base, m, taus(base, m, a, b)); g[f'{a},{b}'] = J_of(res)
    best = {lam: min(GRID, key=lambda x: J_of(run(base, m, taus(base, m, *x))[0], lam)[0]) for lam in (10, 20, 50)} if m == 'qwen' else None
    res, P = run(base, m, taus(base, m, 0.8, 1.2)); s = summ(res, P)
    s['grid_J_cost_loss'] = g; s['argmin_lambda'] = {str(k): list(v) for k, v in (best or {}).items()}
    OUT['S0'][m] = s; print(m, fmt(s), 'argmin', s['argmin_lambda'])

# ---------- S1 ----------
print('== S1 재시도 분기 교정, 3계열')
OUT['S1'] = {}
for m in MODELS:
    t = taus(base, m, 0.8, 1.2)
    r0, P0 = run(base, m, t, mode='base'); r1, P1 = run(base, m, t, mode='strict')
    s = summ(r1, P1); s['changed_replays'] = int(((P0.path != P1.path) | (P0.q != P1.q)).sum())
    s['B2_cv'] = s['cv_B2']; OUT['S1'][m] = {'base': summ(r0, P0), 'strict': s}
    print(m, 'base  ', fmt(summ(r0, P0))); print(m, 'strict', fmt(s), 'changed', s['changed_replays'], s['paths'])

# ---------- S2 ----------
print('== S2 문서 층화 5겹 교차 검증 (작동점과 분위를 학습 문서에서만 정함)')
def strat_folds(seed):
    rng = np.random.default_rng(seed); f = {}
    for ty in ('patent', 'report'):
        ds = [d for d in DOCS if DTYPE[d] == ty]; rng.shuffle(ds)
        for i, d in enumerate(ds): f[d] = i % 5
    return f
OUT['S2'] = {}
for m in MODELS:
    reps = []
    for seed in range(1, 21):
        f = strat_folds(seed); test_rows = []; chosen = []
        for k in range(5):
            tr = [d for d in DOCS if f[d] != k]; te = [d for d in DOCS if f[d] == k]
            dtr = base[base.doc_id.isin(tr)]
            best = min(GRID, key=lambda x: J_of(run(dtr, m, taus(dtr, m, *x), tr)[0])[0])
            chosen.append(best)
            t = taus(dtr, m, *best)
            rte, _ = run(base, m, t, te); test_rows.append(rte)
        res = pd.concat(test_rows); s = summ(res)
        s['chosen'] = [list(c) for c in chosen]; s['seed'] = seed; reps.append(s)
    df = pd.DataFrame(reps)
    agg = {k: {'median': float(df[k].median()), 'min': float(df[k].min()), 'max': float(df[k].max())}
           for k in ('cv_T', 'qmin_T', 'calls_T', 'H1_p', 'H2_p', 'H1_r', 'H2_r')}
    allc = [tuple(c) for s in reps for c in s['chosen']]
    agg['share_folds_choosing_0.8_1.2'] = float(np.mean([c == (0.8, 1.2) for c in allc]))
    agg['H1_sig_share'] = float((df.H1_p < 0.05).mean()); agg['H2_sig_share'] = float((df.H2_p < 0.05).mean())
    agg['in_sample'] = {k: OUT['S0'][m][k] for k in ('cv_T', 'qmin_T', 'calls_T', 'H1_p', 'H2_p')}
    OUT['S2'][m] = {'summary': agg, 'seed1': reps[0], 'all': reps}
    print(m, 'CV T %.2f [%.2f,%.2f] qmin %.4f [%.4f,%.4f] calls %.3f H1 sig %.2f H2 sig %.2f choose(0.8,1.2) %.2f' % (
        agg['cv_T']['median'], agg['cv_T']['min'], agg['cv_T']['max'], agg['qmin_T']['median'], agg['qmin_T']['min'], agg['qmin_T']['max'],
        agg['calls_T']['median'], agg['H1_sig_share'], agg['H2_sig_share'], agg['share_folds_choosing_0.8_1.2']))

# ---------- S3 ----------
print('== S3 레퍼런스 하나 빼기')
OUT['S3'] = {}
for drop in REFS:
    keep = [r for r in REFS if r != drop]
    col = f'q_wo_{drop}'; base[col] = base[keep].median(axis=1)
OUT['S3']['ref_names'] = REFS
for m in MODELS:
    OUT['S3'][m] = {}
    t = taus(base, m, 0.8, 1.2)
    for drop in REFS:
        res, P = run(base, m, t, qcol=f'q_wo_{drop}'); s = summ(res)
        s['argmin_J'] = list(min(GRID, key=lambda x: J_of(run(base, m, taus(base, m, *x), qcol=f'q_wo_{drop}')[0])[0])) if m == 'qwen' else None
        OUT['S3'][m][drop] = s
        print(m, 'without', drop, fmt(s), 'argmin', s['argmin_J'])

# ---------- S4 ----------
print('== S4 작동점 이식')
OUT['S4'] = {}
tq = taus(base, 'qwen', 0.8, 1.2)
for m in ('gemma', 'ministral'):
    own = taus(base, m, 0.8, 1.2)
    r_own, P_own = run(base, m, own); r_tr, P_tr = run(base, m, tq)
    own_choice = {lam: list(min(GRID, key=lambda x: J_of(run(base, m, taus(base, m, *x))[0], lam)[0])) for lam in (10, 20, 50)}
    OUT['S4'][m] = {'own_recalibrated': summ(r_own, P_own), 'qwen_thresholds_transferred': summ(r_tr, P_tr),
                    'tau_own': own, 'tau_qwen': tq, 'own_argmin_by_lambda': own_choice}
    for lab, rr, PP in (('own', r_own, P_own), ('transfer', r_tr, P_tr)):
        s = summ(rr, PP); print(m, lab, fmt(s), {k: v for k, v in s['paths'].items()})
    print(m, 'own argmin', own_choice)

# ---------- S5 ----------
print('== S5 신호 하나씩 끄기 (Qwen, 작동점)')
OUT['S5'] = {}
t0 = taus(base, 'qwen', 0.8, 1.2)
variants = {
    'full': t0,
    'no_Q': {**t0, 'tau_Q': -1e9},
    'no_S': {**t0, 'tau_S': -1e9},
    'no_C': {**t0, 'tau_C': -1e9},
    'no_V(never_ensemble)': {**t0, 'tau_V': 1e9},
    'V_always(ensemble_after_retry)': {**t0, 'tau_V': -1.0},
}
for k, t in variants.items():
    res, P = run(base, 'qwen', t); s = summ(res, P); OUT['S5'][k] = s
    print(k, fmt(s), s['paths'])

# ---------- S6 ----------
print('== S6 격자 확장 (Qwen)')
OUT['S6'] = {}
GS = [round(x, 2) for x in np.arange(0.4, 1.61, 0.1)]
GV = [round(x, 2) for x in np.arange(0.4, 2.01, 0.1)]
for mode in ('base', 'strict'):
    rows = []
    for a in GS:
        for b in GV:
            res, _ = run(base, 'qwen', taus(base, 'qwen', a, b), mode=mode)
            jj, c, l = J_of(res)
            rows.append(dict(mS=a, mV=b, cost=c, loss=l, J10=c + 10 * l, J20=jj, J50=c + 50 * l,
                             cv_T=float(res.cv_T.median() * 100), qmin_T=float(res.qmin_T.median()),
                             H1_p=wil(res.cv_T, res.cv_B1, 'less'), H2_p=wil(res.qmin_T, res.qmin_B1, 'greater')))
    G = pd.DataFrame(rows); G.to_csv(f'S6_grid_{mode}.csv', index=False, encoding='utf-8-sig')
    o = {}
    for lam in (10, 20, 50):
        r_ = G.loc[G[f'J{lam}'].idxmin()]
        o[str(lam)] = dict(mS=float(r_.mS), mV=float(r_.mV), cost=float(r_.cost), loss=float(r_.loss),
                           cv_T=float(r_.cv_T), qmin_T=float(r_.qmin_T),
                           interior=bool(GS[0] < r_.mS < GS[-1] and GV[0] < r_.mV < GV[-1]))
    o['tau_star_point'] = G[(G.mS == 0.8) & (G.mV == 1.2)].iloc[0].to_dict()
    o['share_points_H1_sig'] = float((G.H1_p < 0.05).mean()); o['share_points_H2_sig'] = float((G.H2_p < 0.05).mean())
    OUT['S6'][mode] = o
    print(mode, json.dumps(o, ensure_ascii=False, default=float)[:900])

OUT['label'] = '사후 보완 검증(post hoc). 동결 풀 재계산만 하며 사전 등록 판정은 바꾸지 않는다.'
json.dump(OUT, open('exp46_results.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=float)
print('saved exp46_results.json')
