# -*- coding: utf-8 -*-
"""
rq5_workbook_to_csv.py — 근거 워크북(.xlsx)의 「판정」 시트를 판정 CSV로 되돌린다.

워크북에서 읽는 값은 다섯 개(P0·P1·P2·P3·근거)뿐이며,
(item_id, issue_no) 를 결합 키로 기존 CSV에 병합한다.
원본 CSV의 나머지 열(규칙·심각도·위치·메시지 등)은 손대지 않는다.

  python rq5_workbook_to_csv.py \
      --xlsx RQ5_근거작성_워크북.xlsx \
      --csv  rq5_triage_재작업_20260920.csv \
      --out  rq5_triage_재작업_20260920.csv
"""
from __future__ import annotations
import argparse, sys
import pandas as pd
from openpyxl import load_workbook

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

J = ["인간_P0", "인간_P1", "인간_P2", "인간_P3", "인간_근거"]
# 워크북의 머리글 → 판정 CSV의 열 이름. 열 번호가 아니라 머리글로 찾으므로
# 사용자가 워크북에 열을 추가·이동해도 병합이 깨지지 않는다.
HEAD = {"P0": "인간_P0", "P1": "인간_P1", "P2": "인간_P2", "P3": "인간_P3",
        "근거": "인간_근거"}
KEYHEAD = {"산출물": "item_id", "이슈": "issue_no"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", default="RQ5_근거작성_워크북.xlsx")
    ap.add_argument("--csv",  default="rq5_triage_재작업_20260920.csv")
    ap.add_argument("--out",  default=None)
    a = ap.parse_args()
    out = a.out or a.csv

    ws = load_workbook(a.xlsx, data_only=True)["판정"]
    hdr = {str(ws.cell(1, i).value).strip(): i
           for i in range(1, ws.max_column + 1) if ws.cell(1, i).value}
    need = list(KEYHEAD) + list(HEAD)
    missing = [h for h in need if h not in hdr]
    if missing:
        sys.exit(f"「판정」 시트에 머리글이 없습니다: {missing}\n"
                 f"현재 머리글: {list(hdr)}")

    def cell(r, head):
        v = ws.cell(r, hdr[head]).value
        return "" if v is None else str(v).strip()

    rows = []
    for r in range(2, ws.max_row + 1):
        item = cell(r, "산출물")
        if not item: continue
        rec = {"item_id": item, "issue_no": int(float(cell(r, "이슈")))}
        for h, name in HEAD.items():
            rec[name] = cell(r, h)
        rows.append(rec)
    W = pd.DataFrame(rows)
    if W.empty: sys.exit("워크북 「판정」 시트가 비어 있습니다.")

    C = pd.read_csv(a.csv)
    C["item_id"] = C["item_id"].astype(str).str.strip()
    key = ["item_id", "issue_no"]

    miss = set(map(tuple, W[key].values)) - set(map(tuple, C[key].values))
    if miss:
        sys.exit(f"원본 CSV에 없는 키 {len(miss)}건: {sorted(miss)[:5]} … "
                 f"item_id·issue_no 를 수정하지 마십시오.")
    if len(W) != len(C):
        print(f"⚠ 행 수가 다릅니다 — 워크북 {len(W)} · CSV {len(C)}")

    M = C.merge(W, on=key, how="left", suffixes=("_old", ""))
    changed = 0
    for c in J:
        old = M[c + "_old"].fillna("").astype(str).str.strip()
        new = M[c].fillna("").astype(str).str.strip()
        new = new.where(new != "", old)              # 빈칸은 기존 값 유지
        changed += int((old != new).sum())
        M[c] = new
    M = M[[c for c in C.columns]]
    M.to_csv(out, index=False, encoding="utf-8-sig")

    filled = int((M["인간_근거"].fillna("").astype(str).str.strip() != "").sum())
    print(f"병합 완료 → {out}")
    print(f"  변경된 칸 {changed}개 · 근거 기입 {filled} / {len(M)}행")
    print("\n다음: python check_rq5_triage.py --sheet %s --out 점검_3차.csv" % out)


if __name__ == "__main__":
    main()
