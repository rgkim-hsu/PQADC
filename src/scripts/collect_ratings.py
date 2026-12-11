# -*- coding: utf-8 -*-
"""
collect_ratings.py — 작성 완료된 평정지(md)들을 long-format CSV 로 취합

역할: 평정자별 패킷 폴더 전체를 재귀 탐색하여 '평정지_*.md' 를 읽고
      rater, eid, A1~A5, total, adopt, note, date 를 한 CSV 로 모은다.
      (프로토콜 §7 분석 스크립트의 입력이 된다.)

파싱 규칙(평정지 양식 고정):
  - 제목 "산출물 E##/C##" → eid
  - "평정자: R#"           → rater
  - 표 행 "| A# ... | ... | 점수 |" → A1~A5 (1~5)
  - "- [x] N"              → adopt (1~4)
  - "판정 근거: ..."        → note

실행:
  python collect_ratings.py --dir expert_packets --out expert_ratings_long.csv
  (특정 평정자만: --dir expert_packets/R2)

검수 출력:
  - 평정자·건수 요약, 결측 항목 목록, 보정건(C##) 표시
"""
from __future__ import annotations
import argparse, csv, re
from pathlib import Path

FIELDS = ["rater", "eid", "A1", "A2", "A3", "A4", "A5", "total", "adopt", "date", "note"]


def parse_sheet(path: Path) -> dict | None:
    t = path.read_text(encoding="utf-8", errors="replace")
    m_eid = re.search(r"산출물\s+([EC]\d{2})", t)
    if not m_eid:
        return None
    eid = m_eid.group(1)
    m_r = re.search(r"평정자[:：]\s*([A-Za-z0-9]+)", t)
    m_d = re.search(r"일시[:：]\s*([\d\-\./]+)", t)
    row = {"eid": eid,
           "rater": m_r.group(1) if m_r else "",
           "date": m_d.group(1) if m_d else ""}
    miss = []
    for i in range(1, 6):
        m = re.search(rf"\|\s*A{i}[^\|]*\|[^\|]*\|\s*([1-5])\s*\|", t)
        if m:
            row[f"A{i}"] = int(m.group(1))
        else:
            row[f"A{i}"] = ""
            miss.append(f"A{i}")
    m_ad = re.search(r"-\s*\[[xX]\]\s*([1-4])", t)
    row["adopt"] = int(m_ad.group(1)) if m_ad else ""
    if not m_ad:
        miss.append("adopt")
    vals = [row[f"A{i}"] for i in range(1, 6)]
    row["total"] = sum(v for v in vals if isinstance(v, int)) if all(
        isinstance(v, int) for v in vals) else ""
    m_note = re.search(r"판정 근거[^:：]*[:：]\s*(.+)", t, re.S)
    row["note"] = " ".join(m_note.group(1).split()) if m_note else ""
    row["_missing"] = miss
    row["_path"] = str(path)
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="expert_packets")
    ap.add_argument("--out", default="expert_ratings_long.csv")
    ap.add_argument("--include-calib", action="store_true",
                    help="보정건(C##)도 CSV에 포함(기본: 표시만 하고 제외)")
    args = ap.parse_args()

    root = Path(args.dir)
    sheets = sorted(root.rglob("평정지_*.md"))
    rows, problems, calib = [], [], []
    seen = set()
    for sp in sheets:
        r = parse_sheet(sp)
        if not r:
            problems.append(f"파싱 실패: {sp}")
            continue
        key = (r["rater"], r["eid"])
        if key in seen:
            problems.append(f"중복: {r['rater']} {r['eid']} ({sp})")
            continue
        seen.add(key)
        if r["_missing"]:
            problems.append(f"결측 {r['rater']} {r['eid']}: {r['_missing']}")
        if r["eid"].startswith("C"):
            calib.append(r)
            if not args.include_calib:
                continue
        rows.append(r)

    rows.sort(key=lambda x: (x["rater"], x["eid"]))
    with open(args.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})

    # 검수 요약
    from collections import Counter
    by_rater = Counter(r["rater"] for r in rows)
    print(f"취합 완료 → {args.out}")
    print(f"  본평정 행수: {len(rows)}  |  평정자별: {dict(by_rater)}")
    print(f"  보정건(C##): {len(calib)}건 {'(포함)' if args.include_calib else '(제외)'}")
    if problems:
        print("  ⚠ 점검 필요:")
        for p in problems:
            print("   -", p)
    else:
        print("  결측·중복 없음 ✓")

    # 기대 검증(평정자별 30건)
    for rt, n in by_rater.items():
        if n != 30:
            print(f"  ⚠ 평정자 {rt}: {n}건 (기대 30) — 누락/추가 확인")


if __name__ == "__main__":
    main()
