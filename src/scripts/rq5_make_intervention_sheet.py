# -*- coding: utf-8 -*-
"""
rq5_make_intervention_sheet.py — 개입 12건 작업지(RQ5_개입_작업지.md) 생성

각 대상마다 다음을 한곳에 모은다. 코드 수정 내용은 만들지 않는다(7.4.6절: 수정은 연구자가 직접 작성).
  - 저장소·파일·행, 대상 메서드의 선언부(로컬 클론 C:\\rq5_work 에서 읽음), 인지 복잡도 원값
  - 사전 등록 issue key (커밋 제목에 넣을 값)
  - 통제 적용 구성(T) ADR 에 대해 연구자가 확정한 판정 P0~P3 과 판정 근거 (rq5_triage_최종.csv 원문 그대로)
    → 추적표의 'ADR ID → 근거 문장' 칸의 출발점

  python rq5_make_intervention_sheet.py
"""
import csv
from pathlib import Path

ROOT = Path(r'C:\rq5_work')
T_ITEM = {'HomeBlaze': 'A06', 'Plant-Disease-Detection': 'A07', 'Smart-Farm-moxer': 'A09'}
T_FILE = {'HomeBlaze': 'HomeBlaze_r1_qwen_ADR.md', 'Plant-Disease-Detection': 'Plant-Disease-Detection_r1_qwen_ADR.md',
          'Smart-Farm-moxer': 'Smart-Farm-moxer_r2_qwen_ADR.md'}
LANG = {'HomeBlaze': 'cs', 'Plant-Disease-Detection': 'python', 'Smart-Farm-moxer': 'tsx'}


def rd(p):
    return list(csv.DictReader(open(p, encoding='utf-8-sig')))


pre = [r for r in rd('rq5_target_issues_preregistered.csv') if r['구분'] == '개입']
tri = rd('rq5_triage_최종.csv')


def key_order(r):
    c = r['인지복잡도_원값']
    return (list(T_ITEM).index(r['프로젝트']), -(int(c) if c else 0), int(r['라인']))


out = ['# RQ5 개입 작업지 — 대상 12건', '',
       '생성: rq5_make_intervention_sheet.py · 절차는 RQ5_재분석_실행안내.md 3절, 상세 단계는 아래 "작업 순서".', '',
       '이 작업지는 대상 위치와 연구자가 이미 확정한 T 구성 판정 근거를 모아 둔 것이다. 수정 내용은 담지 않는다.', '']
n = 0
for r in sorted(pre, key=key_order):
    n += 1
    proj = r['프로젝트']
    src = ROOT / proj / r['파일']
    try:
        lines = src.read_text(encoding='utf-8', errors='replace').split('\n')
        ln = int(r['라인'])
        ctx = '\n'.join(f'{i:>5}  {lines[i - 1]}' for i in range(max(1, ln - 1), min(len(lines), ln + 1) + 1))
    except Exception as e:
        ctx = f'(읽기 실패: {e})'
    t = next((x for x in tri if x['item_id'] == T_ITEM[proj] and x['위치'] == r['파일'] and x['행'] == r['라인']), None)
    out += [f'## {n}. {proj} · `{r["파일"]}:{r["라인"]}`', '',
            f'- issue key (커밋 제목에 그대로): `{r["issue_key"]}`',
            f'- 규칙: `{r["규칙"]}` · 심각도 {r["심각도"]}' + (f' · 인지 복잡도 {r["인지복잡도_원값"]} (임계 15)' if r['인지복잡도_원값'] else ''),
            f'- 로컬 파일: `{src}`',
            f'- T 구성 ADR: `{T_FILE[proj]}` (판정 산출물 {T_ITEM[proj]})', '',
            f'```{LANG[proj]}', ctx, '```', '']
    if t:
        out += [f'- 연구자 확정 판정(T): P0 {t["인간_P0"]} · P1 {t["인간_P1"]} · P2 {t["인간_P2"]} · P3 {t["인간_P3"]}',
                f'- 연구자 판정 근거(원문): {t["인간_근거"]}', '']
        if t['인간_P1'] != '예':
            out += ['> **확인 필요**: T 구성 ADR 에서 이 이슈에 대한 처방이 성립하지 않았다(P1=아니오). '
                    'ADR 문장으로 추적되는 수정이 없으므로 수정하지 않고 판정을 미해소로 두는지, 다른 처리를 하는지 착수 전에 정한다.', '']
    out += ['- 추적표 (커밋 후 기입): ADR 근거 문장 → 변경 파일·행 → 커밋 해시', '', '---', '']

Path('RQ5_개입_작업지.md').write_text('\n'.join(out), encoding='utf-8')
print(f'작성 → RQ5_개입_작업지.md ({n}건)')
