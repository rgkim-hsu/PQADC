# -*- coding: utf-8 -*-
"""
rq5_fill_tables.py (2026-10-05) — 실측 결과를 논문 docx 의 표 7-5·표 7-6·그림 7-5 자리에 채운다.

  python rq5_fill_tables.py 논문.docx 논문_실측반영.docx \
      --results rq5_intervention_results.csv --snap rq5_snap --fig fig7-5_before_after.png

하는 일 (기계적 반영만)
  표 7-5  행별 복잡도 전→후 · 후 · 판정 · 신규 유입(내) / 합계 행의 해소율 · 신규 유입 내/외
  표 7-6  프로젝트별 Issues/KLOC 전·후 · Quality Gate 전·후 (rq5_snap/components_*.csv, qualitygate_*.csv)
  그림 7-5 '［그림 자리 …］' 단락을 그림으로 교체
  세 캡션의 '실측 미수행' 꼬리표와 두 주)의 '2026년 10월 현재 … 실측 전' 문장 제거

하지 않는 일
  H7 판정 서술, 제7장 제7절·제8장·표 3-7·표 7-10 의 갱신 — 결과를 읽고 쓰는 문장이므로 별도로 한다.
  실행 후 콘솔에 그 서술에 필요한 수치(해소율, 유입 수, 사례별 H7 충족 여부)를 출력한다.

판정이 '소실(확인필요)' 인 행이 남아 있으면 중단한다.
"""
from __future__ import annotations
import argparse, csv, re, sys
from pathlib import Path
from docx import Document
from docx.shared import Cm, Pt

ORDER = ["HomeBlaze", "Plant-Disease-Detection", "Smart-Farm-moxer"]


def table_after_caption(doc, prefix):
    body = doc.element.body
    kids = list(body.iterchildren())
    for i, el in enumerate(kids):
        if el.tag.endswith('}p'):
            t = ''.join(x.text or '' for x in el.iter() if x.tag.endswith('}t'))
            if t.strip().startswith(prefix) and '\t' not in t:   # 표목차 행(제목<TAB>쪽) 제외
                for el2 in kids[i + 1:]:
                    if el2.tag.endswith('}tbl'):
                        from docx.table import Table
                        return Table(el2, doc._body)
                    if el2.tag.endswith('}p'):
                        continue
    raise SystemExit(f'[중단] {prefix} 표를 찾지 못했습니다.')


def put(cell, text, bold=False):
    p = cell.paragraphs[0]
    for r in list(p.runs):
        r._element.getparent().remove(r._element)
    r = p.add_run(text)
    r.font.size = Pt(9)
    r.bold = bold


def ctext(cell):
    return cell.text.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('src'); ap.add_argument('dst')
    ap.add_argument('--results', default='rq5_intervention_results.csv')
    ap.add_argument('--snap', default='rq5_snap')
    ap.add_argument('--fig', default='fig7-5_before_after.png')
    a = ap.parse_args()

    res = list(csv.DictReader(open(a.results, encoding='utf-8-sig')))
    pend = [r for r in res if r['판정'] == '소실(확인필요)']
    if pend:
        sys.exit(f'[중단] 판정 미확정 {len(pend)}건: ' + ', '.join(r["issue_key"] for r in pend))
    intv = [r for r in res if r['구분'] == '개입']

    snap = Path(a.snap)
    summ = {r['project']: r for r in csv.DictReader(open(snap / 'new_issues_summary.csv', encoding='utf-8-sig'))}

    doc = Document(a.src)

    # ------------------------------------------------ 표 7-5
    t = table_after_caption(doc, '[표 7-5]')
    filled = 0
    for row in t.rows[1:]:
        c = row.cells
        label = ctext(c[1])
        m = re.match(r'^(.+):(\d+)$', label)
        if m:
            r = next((x for x in intv if x['파일'].rsplit('/', 1)[-1] == m.group(1) and x['라인'] == m.group(2)), None)
            if r is None:
                sys.exit(f'[중단] 표 7-5 행 {label} 에 대응하는 결과 행이 없습니다.')
            if r['복잡도_before']:
                put(c[3], '%s → %s' % (r['복잡도_before'], r['복잡도_after'] or '—'))
            put(c[5], r['after'])
            put(c[6], r['판정'])
            put(c[7], '%s/—' % (r['신규유입_변경파일내'] or '0'))
            filled += 1
        elif label.startswith('판정 대상 32건'):
            solved = sum(1 for x in intv if x['판정'] == '해소')
            after_n = sum(int(x['after'] or 0) for x in res)
            put(c[5], str(after_n), bold=True)
            put(c[6], '해소 %d/12' % solved)
            ins = sum(int(s['new_BC_in_changed']) for s in summ.values())
            out = sum(int(s['new_BC_outside']) for s in summ.values())
            put(c[7], '%d/%d' % (ins, out))
        elif label.startswith('사전 등록 상한 제외'):
            non = [x for x in res if x['구분'] == '미개입']
            put(c[5], str(sum(int(x['after'] or 0) for x in non)))
    if filled != 12:
        sys.exit(f'[중단] 표 7-5 개입 행 {filled}/12 만 채워졌습니다.')

    # ------------------------------------------------ 표 7-6
    def comp(tag):
        d = {}
        for r in csv.DictReader(open(snap / f'components_{tag}.csv', encoding='utf-8-sig')):
            d.setdefault(r['project'], [0, 0])
            d[r['project']][0] += int(r['open_issues']); d[r['project']][1] += int(r['ncloc'])
        return {p: (round(n / (nc / 1000), 2) if nc else None) for p, (n, nc) in d.items()}

    def gate(tag):
        return {r['project']: r['status'] for r in csv.DictReader(open(snap / f'qualitygate_{tag}.csv', encoding='utf-8-sig'))}

    kb, ka, gb, ga = comp('before'), comp('after'), gate('before'), gate('after')
    t6 = table_after_caption(doc, '[표 7-6]')
    for row in t6.rows[1:]:
        p = ctext(row.cells[0])
        if p in kb:
            put(row.cells[2], '%.2f' % kb[p] if kb[p] is not None else '—')
            put(row.cells[3], '%.2f' % ka[p] if ka.get(p) is not None else '—')
            put(row.cells[4], gb.get(p, '—'))
            put(row.cells[5], ga.get(p, '—'))

    # ------------------------------------------------ 그림 7-5 · 캡션 · 주)
    for p in doc.paragraphs:
        tx = p.text
        if tx.strip().startswith('［그림 자리'):
            if not Path(a.fig).exists():
                sys.exit(f'[중단] {a.fig} 없음 — make_fig7-5.py 를 먼저 실행하십시오.')
            for r in list(p.runs):
                r._element.getparent().remove(r._element)
            p.add_run().add_picture(a.fig, width=Cm(13.0))
        elif tx.startswith('[표 7-5]') or tx.startswith('[표 7-6]') or tx.startswith('[그림 7-5]'):
            new = re.sub(r'\s*·\s*실측 미수행\)', ')', tx)
            new = re.sub(r'\s*\(실측 미수행\)', '', new)
            if new != tx:
                for r in p.runs[1:]:
                    r._element.getparent().remove(r._element)
                p.runs[0].text = new
        elif tx.startswith('주) 전·후는 대상 이슈의 존재 여부') or tx.startswith('주) 대상 컴포넌트는 개입 대상 이슈가'):
            new = re.sub(r'\s*2026년 10월 현재[^.]*\.\s*$', '', tx)
            if new != tx:
                for r in p.runs[1:]:
                    r._element.getparent().remove(r._element)
                p.runs[0].text = new

    doc.save(a.dst)

    # ------------------------------------------------ 서술용 요약
    print(f'저장 → {a.dst}\n')
    print('[H7 서술용 수치]')
    for proj in ORDER:
        g = [x for x in intv if x['프로젝트'] == proj]
        h7 = [x for x in g if x['판정'] == '해소' and (x['신규유입_변경파일내'] or '0') == '0']
        print(f'  {proj:26s} 해소 {sum(1 for x in g if x["판정"] == "해소")}/{len(g)} · H7 성립 사례 {len(h7)}/{len(g)}'
              f' · 신규 B+C 내 {summ[proj]["new_BC_in_changed"]} / 외 {summ[proj]["new_BC_outside"]}')
        for x in g:
            mark = 'H7' if x in h7 else '  '
            comp = f'복잡도 {x["복잡도_before"]} → {x["복잡도_after"] or "—"}  ' if x['복잡도_before'] else ''
            print(f'      {mark} {x["파일"].rsplit("/",1)[-1]}:{x["라인"]}  {comp}{x["판정"]}  내유입 {x["신규유입_변경파일내"] or "0"}')
    tot = sum(1 for x in intv if x['판정'] == '해소')
    print(f'  전체 해소율 {tot}/12 = {100 * tot / 12:.1f}%')
    print(f'  Issues/KLOC 전→후: ' + ' · '.join(f'{p} {kb.get(p)}→{ka.get(p)}' for p in ORDER))
    print(f'  Quality Gate 전→후: ' + ' · '.join(f'{p} {gb.get(p)}→{ga.get(p)}' for p in ORDER))


if __name__ == '__main__':
    main()
