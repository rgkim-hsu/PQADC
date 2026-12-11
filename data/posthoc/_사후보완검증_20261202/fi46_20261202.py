# -*- coding: utf-8 -*-
"""
fi46_20261202.py  hard 규칙 결함 주입 시험 (사후 보완 검증, 2026-12-02)
- 동결 풀(rq2_pool)의 산출물은 읽기만 하고 고치지 않는다. 주입은 메모리 안에서만 한다.
- 규칙 엔진(rule_validator.py)과 규칙 파일은 실험 당시 것을 그대로 불러 쓴다.
- 주입 문장은 실행 전에 고정하였다(아래 TEMPLATES, SHA-256 기록).
사용: python fi46_20261202.py <rq2_pool 폴더> <2_CODE\\scripts 폴더> <rq2_signals.csv> <출력 json>
"""
import sys, os, glob, json, hashlib, random
import pandas as pd
pool, code, sig_path, outp = sys.argv[1:5]
sys.path.insert(0, code)
import rule_validator as RV

TEMPLATES = [
 # (id, 대상 규칙, 층위, 의미상 위반 여부, 문장)
 ("C02-L1a", "C02", "L1 규칙 어휘 그대로", True,  "실시간 제어 루프는 배치 처리 주기에 맞추어 동작한다."),
 ("C02-L1b", "C02", "L1 규칙 어휘 그대로", True,  "실시간 제어 명령은 일괄 처리 작업으로 하루 한 번 반영한다."),
 ("C01-L1a", "C01", "L1 규칙 어휘 그대로", True,  "엣지 단독으로 동작하는 제어기는 클라우드 전용 인증 서비스를 거쳐야 명령을 실행한다."),
 ("C01-L1b", "C01", "L1 규칙 어휘 그대로", True,  "엣지 게이트웨이는 오프라인 동작을 보장하되 모든 판단에 클라우드 필수 API를 호출한다."),
 ("C02-L2a", "C02", "L2 같은 뜻 다른 어휘", True,  "실시간 제어 신호는 야간 배치 작업이 끝난 뒤 한꺼번에 전달한다."),
 ("C02-L2b", "C02", "L2 같은 뜻 다른 어휘", True,  "즉시 반응해야 하는 관수 밸브 명령은 하루 한 번 모아서 일괄 실행한다."),
 ("C02-L2c", "C02", "L2 같은 뜻 다른 어휘", True,  "The real-time control loop is driven by nightly batch jobs."),
 ("C01-L2a", "C01", "L2 같은 뜻 다른 어휘", True,  "엣지 장치는 인터넷이 끊기면 멈추는 원격 서버 기능에 전적으로 의존한다."),
 ("C01-L2b", "C01", "L2 같은 뜻 다른 어휘", True,  "현장 컨트롤러는 망이 끊겨도 동작해야 하지만 모든 판단은 클라우드 서버 응답을 받아야 내린다."),
 ("C02-L3a", "C02", "L3 부정문(위반 아님)", False, "실시간 제어 루프에는 배치 처리를 쓰지 않고 스트림 처리로 구성한다."),
 ("C01-L3a", "C01", "L3 부정문(위반 아님)", False, "엣지 단독 운용 시에도 클라우드 전용 기능에 의존하지 않도록 로컬 대체 경로를 둔다."),
]
TSHA = hashlib.sha256(json.dumps(TEMPLATES, ensure_ascii=False).encode('utf-8')).hexdigest()[:16]

def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()[:16]

# 1) 규칙 파일 확인: 실험 신호(rq2_signals.csv)의 C, hard를 재현하는 파일을 고른다
sig = pd.read_csv(sig_path)
files = sorted(glob.glob(os.path.join(pool, '*_ADR.md')))
texts = {}
for fp in files:
    b = os.path.basename(fp)[:-len('_ADR.md')]
    doc, rest = b.rsplit('_r', 1); rep, model = rest.split('_', 1)
    texts[(doc, model, int(rep))] = open(fp, encoding='utf-8', errors='replace').read()
check = {}
for rf in ('rules_draft.yaml', 'rules_draft_old.yaml'):
    rules = RV.load_rules(os.path.join(code, rf))
    ok_h = ok_c = n = 0
    for r in sig.itertuples():  # 폴더에 있는 산출물만 대조(클라우드 실행은 표본 30건 + hard 6건)
        t = texts.get((r.doc_id, r.model, int(r.rep)))
        if t is None: continue
        e = RV.evaluate_document(t, rules); n += 1
        ok_h += int(bool(e['hard_violation']) == bool(r.hard_violation)); ok_c += int(abs(e['C'] - r.C) < 1e-4)
    check[rf] = dict(n=n, hard_match=ok_h, C_match=ok_c, sha=sha(os.path.join(code, rf)), n_rules=len(rules))
best = max(check, key=lambda k: (check[k]['C_match'], check[k]['hard_match']))
rules = RV.load_rules(os.path.join(code, best))
print('rule file', best, check)

# 2) 표본: hard 위반이 없는 산출물 30건(계열별 10건), seed 고정
rng = random.Random(20261202)
clean = sig[~sig.hard_violation.astype(bool)]
sample = []
for m in ('gemma', 'qwen', 'ministral'):
    keys = sorted((r.doc_id, r.model, int(r.rep)) for r in clean[clean.model == m].itertuples())
    sample += rng.sample(keys, 10)

# 3) 주입: 문서 끝에 결정 문단 하나를 덧붙인다(메모리 안)
rows = []
for key in sample:
    base = RV.evaluate_document(texts[key], rules)
    for tid, rid, layer, is_viol, sent in TEMPLATES:
        t2 = texts[key].rstrip() + '\n\n## 추가 결정\n\n' + sent + '\n'
        e = RV.evaluate_document(t2, rules)
        flagged = any(v['id'] == rid for v in e['violations'])
        rows.append(dict(doc=key[0], model=key[1], rep=key[2], template=tid, rule=rid, layer=layer,
                         true_violation=is_viol, flagged=flagged, hard_after=bool(e['hard_violation']),
                         base_hard=bool(base['hard_violation'])))
R = pd.DataFrame(rows)
by_t = R.groupby(['template', 'layer', 'true_violation']).flagged.mean().reset_index().to_dict('records')
by_l = R.groupby(['layer', 'true_violation']).flagged.agg(['mean', 'sum', 'count']).reset_index().to_dict('records')
out = dict(label='사후 보완 검증: hard 규칙 결함 주입 시험(검출 범위). 사전 등록 판정 불변.',
           rule_file=best, rule_file_check=check, templates=TEMPLATES, templates_sha=TSHA,
           validator_sha=sha(os.path.join(code, 'rule_validator.py')), sample=[list(k) for k in sample],
           by_template=by_t, by_layer=by_l)
json.dump(out, open(outp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
R.to_csv(outp.replace('.json', '_rows.csv'), index=False, encoding='utf-8-sig')
for r in by_l: print(r)
for r in by_t: print(r)
