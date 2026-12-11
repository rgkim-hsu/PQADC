# -*- coding: utf-8 -*-
"""
strict_replay_20261116.py  (MARK_STRICT_1116)
사후 탐색: 식 (4.7) 네 번째 분기(재시도 이후 채택)의 교정안을 동결 생성 풀에서 재생한다.
 - 새 생성 없음. 입력은 rq2_joined(규칙 v1.0 신호 + 레퍼런스 q) 그대로.
 - 임계값과 작동점(τS x0.8, τV x1.2), 회전 재생, 앙상블과 종착 분기는 replay_rq2.py와 같다.
 - 바꾸는 것은 재시도 분기뿐이다.
   base   : 원 구현(R.replay_T와 같아야 함)
   elig   : V<=τV 이고 자격 집합 {Di | hard=0, Q>=τQ, S>=τS, C>=τC}가 비어 있지 않으면 그 안에서 argmax s
   strict : elig + 재시도로 만든 후보가 hard 위반이면 즉시 Escalate (제8장 제3절 교정 과제 문안)
사전 등록 판정(H1~H4)은 이 결과로 바꾸지 않는다.
사용: python strict_replay_20261116.py <rq2_joined.csv> <vendor_dir> <out.json>
"""
import sys, json, hashlib
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
joined_path, vendor, outp = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, vendor)
import replay_rq2 as R
joined = pd.read_csv(joined_path)
docs = sorted(joined.doc_id.unique())
by = {(d, m): g.set_index('rep', drop=False) for (d, m), g in joined.groupby(['doc_id', 'model'])}

def acc(c, tau):
    return (not bool(c.hard_violation)) and c.Q >= tau['tau_Q'] and c.S >= tau['tau_S'] and c.C >= tau['tau_C']

def replay(cell, others, k, tau, mode):
    order = [(k - 1 + i) % 5 + 1 for i in range(5)]
    rows = {int(r.rep): r for r in cell.itertuples()}
    P = {rep: 0.5 * r.Q + 0.5 * r.S for rep, r in rows.items()}
    d1 = rows[order[0]]
    if bool(d1.hard_violation):
        return dict(path='escalate_hard', q=d1.q, calls=1, chosen=order[0], adopted=False)
    if d1.Q >= tau['tau_Q'] and d1.S >= tau['tau_S'] and d1.C >= tau['tau_C']:
        return dict(path='accept', q=d1.q, calls=1, chosen=order[0], adopted=True)
    cands = [d1]; V = 0.0
    for r in range(1, R.R_MAX + 1):
        new = rows[order[r]]; cands.append(new)
        if mode == 'strict' and bool(new.hard_violation):
            return dict(path='escalate_hard_retry', q=new.q, calls=1 + r, chosen=int(new.rep), adopted=False)
        V = R.cv_of([P[int(c.rep)] for c in cands])
        if mode == 'base':
            best = max(cands, key=lambda c: P[int(c.rep)])
            ok = V <= tau['tau_V'] and best.Q >= tau['tau_Q']
        else:
            el = [c for c in cands if acc(c, tau)]
            ok = V <= tau['tau_V'] and len(el) > 0
            best = max(el, key=lambda c: P[int(c.rep)]) if el else None
        if ok:
            return dict(path=f'retry{r}', q=best.q, calls=1 + r, chosen=int(best.rep), adopted=True)
    if V > tau['tau_V']:
        members = list(others.values())
        if all(not bool(x.hard_violation) for x in members):
            return dict(path='ensemble', q=float(np.mean([x.q for x in members])), calls=(1 + R.R_MAX) + 2, chosen=None, adopted=True)
    best = max(cands, key=lambda c: P[int(c.rep)])
    return dict(path='escalate', q=best.q, calls=1 + R.R_MAX, chosen=int(best.rep), adopted=False)

def run(m, mode):
    tau = R.thresholds_for(joined, m, 0.8, 1.2)
    res = []; paths = []
    for d in docs:
        cell = joined[(joined.doc_id == d) & (joined.model == m)]
        rows = {int(r.rep): r for r in cell.itertuples()}
        qs = []; b1 = []
        for k in range(1, 6):
            o = {mm: by[(d, mm)].loc[k] for mm in R.MODELS}
            b1.append(float(o[m].q))
            t = replay(cell, o, k, tau, mode)
            if mode == 'base':
                t0 = R.replay_T(cell, o, k, tau)
                assert t0['path'] == t['path'] and t0['q'] == t['q'] and t0['calls'] == t['calls']
            ch = rows[t['chosen']] if t['chosen'] is not None else None
            t['leak_hard'] = bool(t['adopted'] and ch is not None and bool(ch.hard_violation))
            t['adopt_nonacc'] = bool(t['adopted'] and ch is not None and not acc(ch, tau))
            qs.append(t['q']); paths.append(dict(doc_id=d, k=k, **t))
        res.append(dict(doc_id=d, cv=R.cv_of(qs), q_min=min(qs), mean_q=float(np.mean(qs)),
                        cv_b1=R.cv_of(b1), qmin_b1=min(b1)))
    res = pd.DataFrame(res); P = pd.DataFrame(paths)
    pc = P.path.value_counts().to_dict()
    grp = lambda pre: int(sum(v for kk, v in pc.items() if kk.startswith(pre)))
    def wil(a, b):
        try: return float(wilcoxon(a, b, alternative='greater').pvalue)
        except ValueError: return None
    s = dict(tau={kk: float(v) for kk, v in tau.items()}, n=int(len(P)),
             cv_med_pct=float(res.cv.median() * 100), qmin_med=float(res.q_min.median()),
             mean_q=float(res.mean_q.mean()), calls=float(P.calls.mean()), calls_total=int(P.calls.sum()),
             paths=pc, accept=grp('accept'), retry=grp('retry'), ensemble=grp('ensemble'),
             escalate=int(pc.get('escalate', 0)), escalate_hard=int(pc.get('escalate_hard', 0)),
             escalate_hard_retry=int(pc.get('escalate_hard_retry', 0)),
             leak_hard=int(P.leak_hard.sum()), adopt_nonacc=int(P.adopt_nonacc.sum()),
             cv_b1_med_pct=float(res.cv_b1.median() * 100), qmin_b1_med=float(res.qmin_b1.median()),
             H1_p=wil(res.cv_b1.values, res.cv.values), H2_p=wil(res.q_min.values, res.qmin_b1.values))
    return s, res, P

out = {'input_sha256_16': hashlib.sha256(open(joined_path, 'rb').read()).hexdigest()[:16],
       'operating_point': 'tau_S x0.8, tau_V x1.2', 'label': '사후 탐색(post hoc), 사전 등록 판정 불변'}
for m in R.MODELS:
    out[m] = {}; keep = {}
    for mode in ('base', 'elig', 'strict'):
        s, res, P = run(m, mode); keep[mode] = (res, P)
        if mode != 'base':
            P0 = keep['base'][1]; r0 = keep['base'][0]
            s['changed_replays'] = int(((P.path != P0.path) | (P.q != P0.q)).sum())
            s['docs_cv_changed'] = int((res.cv.values != r0.cv.values).sum())
            s['docs_qmin_changed'] = int((res.q_min.values != r0.q_min.values).sum())
            ch = P[(P.path != P0.path) | (P.q != P0.q)].merge(P0, on=['doc_id', 'k'], suffixes=('', '_base'))
            s['changes'] = ch[['doc_id', 'k', 'path_base', 'path', 'q_base', 'q', 'calls_base', 'calls']].to_dict('records')
        out[m][mode] = s
        print(m, mode, 'CV %.2f qmin %.4f calls %.3f(%d) A/R/Ens/Esc/EscH/EscHR %d/%d/%d/%d/%d/%d leak %d nonacc %d H1p %.2g H2p %.2g' % (
            s['cv_med_pct'], s['qmin_med'], s['calls'], s['calls_total'], s['accept'], s['retry'], s['ensemble'],
            s['escalate'], s['escalate_hard'], s['escalate_hard_retry'], s['leak_hard'], s['adopt_nonacc'], s['H1_p'] or -1, s['H2_p'] or -1),
            ('changed %d' % s['changed_replays']) if mode != 'base' else '')
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=float)
