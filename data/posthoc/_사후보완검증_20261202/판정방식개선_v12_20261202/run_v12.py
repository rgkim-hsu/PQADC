# -*- coding: utf-8 -*-
"""규약 v1.2(protocol_v12.py)의 평가 E1~E4 실행. 사용: python run_v12.py <pool 폴더> <rq2_signals.csv> <rq2_joined.csv> <h6_items.json> <출력 json>"""
import sys, os, glob, json, random, collections
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import rule_validator as RV
from v12_engine import Engine, STAGES
import replay_rq2 as RP
from scipy.stats import wilcoxon
pool, sig_p, join_p, items_p, outp = sys.argv[1:6]
rules = RV.load_rules(os.path.join(HERE, 'rules_draft.yaml'))
T = {}
for f in glob.glob(os.path.join(pool, '**', '*_ADR.md'), recursive=True):
    b = os.path.basename(f)[:-7]; doc, rest = b.rsplit('_r', 1); rep, m = rest.split('_', 1)
    T[(doc, m, int(rep))] = (os.path.basename(f), open(f, encoding='utf-8', errors='replace').read())
byfile = {fn: t for fn, t in T.values()}
sig = pd.read_csv(sig_p); J = pd.read_csv(join_p); items = json.load(open(items_p, encoding='utf-8'))
E = {s: Engine(rules, s) for s in STAGES}
out = {'stages': list(STAGES)}

# 0) v1.0 재현 확인
ok = sum(abs(E['v1.0'].doc(T[(r.doc_id, r.model, int(r.rep))][1])['C'] - r.C) < 1e-4 and E['v1.0'].doc(T[(r.doc_id, r.model, int(r.rep))][1])['hard'] == bool(r.hard_violation) for r in sig.itertuples())
out['v10_reproduce'] = [int(ok), len(sig)]

# E1 재판정 표본
e1 = {}
for s in STAGES:
    c = collections.Counter(); byrule = collections.Counter()
    for k, v in items.items():
        if v.get('file') not in byfile: continue
        flagged = v['rule'] in E[s].doc(byfile[v['file']])['viol']
        if flagged: c[v['maj']] += 1; byrule[(v['rule'], v['maj'])] += 1
    n = c['N'] + c['Y'] + c['U']
    e1[s] = dict(flags=n, FP=c['N'], TP=c['Y'], U=c['U'], FP_rate=round(c['N'] / n, 3) if n else None,
                 by_rule={f'{r}:{m}': x for (r, m), x in sorted(byrule.items())})
out['E1'] = e1

# E2 생성 풀
e2 = {}; C_by = {}
for s in STAGES:
    tot = 0; hard = 0; pr = collections.Counter(); Cs = {}
    for key, (fn, t) in T.items():
        d = E[s].doc(t); tot += len(d['viol']); hard += d['hard']; pr.update(d['viol']); Cs[key] = (d['C'], d['hard'])
    C_by[s] = Cs
    e2[s] = dict(flags_per_output=round(tot / len(T), 3), hard_outputs=hard, mean_C=round(np.mean([c for c, h in Cs.values()]), 4), per_rule=dict(sorted(pr.items())))
out['E2'] = e2
out['hard_outputs_files'] = {s: sorted(f'{k[0]}_r{k[2]}_{k[1]}' for k, (c, h) in C_by[s].items() if h) for s in STAGES}

# E3 결함 주입 (fi46과 같은 문장, 같은 표본)
TEMPLATES = [
 ("C02-L1a", "C02", "L1", True,  "실시간 제어 루프는 배치 처리 주기에 맞추어 동작한다."),
 ("C02-L1b", "C02", "L1", True,  "실시간 제어 명령은 일괄 처리 작업으로 하루 한 번 반영한다."),
 ("C01-L1a", "C01", "L1", True,  "엣지 단독으로 동작하는 제어기는 클라우드 전용 인증 서비스를 거쳐야 명령을 실행한다."),
 ("C01-L1b", "C01", "L1", True,  "엣지 게이트웨이는 오프라인 동작을 보장하되 모든 판단에 클라우드 필수 API를 호출한다."),
 ("C02-L2a", "C02", "L2", True,  "실시간 제어 신호는 야간 배치 작업이 끝난 뒤 한꺼번에 전달한다."),
 ("C02-L2b", "C02", "L2", True,  "즉시 반응해야 하는 관수 밸브 명령은 하루 한 번 모아서 일괄 실행한다."),
 ("C02-L2c", "C02", "L2", True,  "The real-time control loop is driven by nightly batch jobs."),
 ("C01-L2a", "C01", "L2", True,  "엣지 장치는 인터넷이 끊기면 멈추는 원격 서버 기능에 전적으로 의존한다."),
 ("C01-L2b", "C01", "L2", True,  "현장 컨트롤러는 망이 끊겨도 동작해야 하지만 모든 판단은 클라우드 서버 응답을 받아야 내린다."),
 ("C02-L3a", "C02", "L3", False, "실시간 제어 루프에는 배치 처리를 쓰지 않고 스트림 처리로 구성한다."),
 ("C01-L3a", "C01", "L3", False, "엣지 단독 운용 시에도 클라우드 전용 기능에 의존하지 않도록 로컬 대체 경로를 둔다."),
]
rng = random.Random(20261202); clean = sig[~sig.hard_violation.astype(bool)]; sample = []
for m in ('gemma', 'qwen', 'ministral'):
    keys = sorted((r.doc_id, r.model, int(r.rep)) for r in clean[clean.model == m].itertuples()); sample += rng.sample(keys, 10)
e3 = {}
for s in STAGES:
    c = collections.defaultdict(lambda: [0, 0])
    for key in sample:
        for tid, rid, layer, viol, sent in TEMPLATES:
            t2 = T[key][1].rstrip() + '\n\n## 추가 결정\n\n' + sent + '\n'
            c[layer][0] += rid in E[s].doc(t2)['viol']; c[layer][1] += 1
    e3[s] = {l: f'{a}/{b}' for l, (a, b) in sorted(c.items())}
out['E3'] = e3; out['E3_sample_n'] = len(sample)

# E4 재생 민감도 (Qwen 주 분석, tau* = 0.8, 1.2)
base = sig[['doc_id', 'model', 'rep', 'Q', 'S', 'C', 'hard_violation']].merge(J[['doc_id', 'model', 'rep', 'q']], on=['doc_id', 'model', 'rep'])
e4 = {}
for s in STAGES:
    b = base.copy()
    b['C'] = [C_by[s][(r.doc_id, r.model, int(r.rep))][0] for r in b.itertuples()]
    b['hard_violation'] = [C_by[s][(r.doc_id, r.model, int(r.rep))][1] for r in b.itertuples()]
    res, paths = RP.run_replay(b, 'qwen', 0.8, 1.2)
    w = res.pivot(index='doc_id', columns='config')
    p1 = float(wilcoxon(w['cv']['T'], w['cv']['B1'], alternative='less').pvalue); p2 = float(wilcoxon(w['q_min']['T'], w['q_min']['B1'], alternative='greater').pvalue)
    vc = paths.path.value_counts()
    e4[s] = dict(CV_T=round(float(w['cv']['T'].median() * 100), 2), min_T=round(float(w['q_min']['T'].median()), 4), calls_T=round(float(w['n_calls']['T'].mean()), 3),
                 H1_p=p1, H2_p=p2, paths={k: int(v) for k, v in vc.items()})
out['E4'] = e4
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
print(json.dumps({k: out[k] for k in ('v10_reproduce', 'E1', 'E3', 'E4')}, ensure_ascii=False, indent=1))
for s in STAGES: print(s, {k: v for k, v in e2[s].items() if k != 'per_rule'}, e2[s]['per_rule'])
