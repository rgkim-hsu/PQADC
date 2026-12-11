# -*- coding: utf-8 -*-
"""
rq5_check_baseline.py — 새로 산출한 기준선(rq5_snap/issues_before_*)이 사전 등록 32건을
그대로 담고 있는지, 2026-07 스냅숏과 무엇이 달라졌는지 대조한다 (7.4.5절 '두 스냅숏의 차이 기록').

  python rq5_check_baseline.py            → 콘솔 출력 + rq5_snap/baseline_vs_july.csv
"""
import csv, re, collections
from pathlib import Path

P = {'HomeBlaze': 'rgkim-hsu_HomeBlaze',
     'Plant-Disease-Detection': 'rgkim-hsu_Plant-Disease-Detection',
     'Smart-Farm-moxer': 'rgkim-hsu_Smart-Farm-moxer'}
BC = ('BLOCKER', 'CRITICAL')


def cx(m):
    x = re.search(r'from (\d+) to', m or '')
    return x.group(1) if x else ''


def rd(p):
    return list(csv.DictReader(open(p, encoding='utf-8-sig')))


pre = rd('rq5_target_issues_preregistered.csv')
out = []
for proj, k in P.items():
    now = rd(f'rq5_snap/issues_before_{k}.csv')
    jul = rd(f'sonar_snapshot/issues_{k}.csv')
    print(f'===== {proj}: 2026-07 {len(jul)}건 (B+C {sum(i["severity"] in BC for i in jul)}) → '
          f'기준선 {len(now)}건 (B+C {sum(i["severity"] in BC for i in now)})')
    for r in [x for x in pre if x['프로젝트'] == proj]:
        hit = [i for i in now if i['rule'] == r['규칙'] and i['component'] == r['파일'] and str(i['line']) == r['라인']]
        if hit:
            h = hit[0]
            st = '유지' if h['severity'] == r['심각도'] and cx(h['message']) == r['인지복잡도_원값'] else '변경'
            note = f"sev {r['심각도']}→{h['severity']} · cx {r['인지복잡도_원값'] or '-'}→{cx(h['message']) or '-'}"
        else:
            same = [i for i in now if i['component'] == r['파일'] and i['rule'].split(':')[-1] == r['규칙'].split(':')[-1]]
            st = '없음'
            note = '같은 파일·규칙: ' + ('; '.join(f"{i['rule']} L{i['line']} {i['severity']} cx={cx(i['message'])}" for i in same) or '없음')
        print(f"  [{st}] {r['구분']:3s} {r['파일'].rsplit('/', 1)[-1]}:{r['라인']} {r['규칙']} | {note}")
        out.append({'프로젝트': proj, 'issue_key(2026-07)': r['issue_key'], '구분': r['구분'],
                    '파일': r['파일'], '라인': r['라인'], '규칙': r['규칙'], '상태': st, '비고': note})
    cj = collections.Counter((i['rule'], i['severity']) for i in jul if i['severity'] in BC)
    cn = collections.Counter((i['rule'], i['severity']) for i in now if i['severity'] in BC)
    diff = {f'{a} {b}': (cj.get((a, b), 0), cn.get((a, b), 0)) for (a, b) in set(cj) | set(cn) if cj.get((a, b), 0) != cn.get((a, b), 0)}
    print('  B+C 규칙별 변화 (2026-07, 기준선):', diff or '없음')

with open('rq5_snap/baseline_vs_july.csv', 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.DictWriter(f, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
c = collections.Counter(o['상태'] for o in out)
ci = collections.Counter(o['상태'] for o in out if o['구분'] == '개입')
print(f'\n사전 등록 32건: {dict(c)} · 개입 12건: {dict(ci)}  → rq5_snap/baseline_vs_july.csv')
