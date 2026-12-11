# -*- coding: utf-8 -*-
"""
check_rq5_triage.py — 인간 판정 시트의 코드북 정합성·내부 일관성 점검 (7.4.4절)

판정 '내용'에는 개입하지 않는다. 코드북이 금지한 조합, 기입 규칙 위반,
같은 근거를 요구하는 자리에서 갈린 판정만 뽑아 재확인 목록으로 낸다.
판정자가 스스로 다시 볼 자리를 좁혀 주는 것이 목적이며, 어떤 값도 고치지 않는다.

실행
----
  python check_rq5_triage.py --sheet rq5_triage_done.csv
  python check_rq5_triage.py --sheet rq5_triage_done.csv --key rq5_blind_key.csv
      (--key 를 주면 프로젝트 단위 교차 점검까지 수행한다. 판정 종료 후에만 사용한다.)

산출: rq5_triage_점검.csv  (재확인 대상 행과 사유)
"""

from __future__ import annotations
import argparse
import re
import sys
from pathlib import Path

import pandas as pd

for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

DIMS = ["P0", "P1", "P2", "P3"]
BIN = {"예", "아니오"}
TRI = {"예", "아니오", "해당없음"}
LEAK = ("구분", "팔", "P3_M1", "P3_M2", "P3_M3", "P0_다수", "P1_다수", "P2_다수", "P3_다수")


def norm(v) -> str:
    if v is None: return ""
    s = str(v).strip()
    if s.lower() in ("nan", "none", "null"): return ""
    if s in ("yes", "Yes", "TRUE", "True", "1", "Y", "y"): return "예"
    if s in ("no", "No", "FALSE", "False", "0", "N", "n"): return "아니오"
    if s in ("N/A", "NA", "na", "-", "해당 없음"): return "해당없음"
    return s


def has_quote(s: str) -> bool:
    """근거란에 ADR 본문 인용으로 볼 만한 표시가 있는지 (기입 규칙 2)."""
    return bool(re.search(r'["“”\'‘’「」『』`]|인용|본문', str(s)))


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ5 인간 판정 시트 정합성 점검")
    ap.add_argument("--sheet", default="rq5_triage_done.csv")
    ap.add_argument("--key", default=None,
                    help="블라인드 해제 키. 주면 프로젝트 단위 교차 점검을 추가한다.")
    ap.add_argument("--out", default="rq5_triage_점검.csv")
    args = ap.parse_args()

    h = pd.read_csv(args.sheet, keep_default_na=False)
    h.columns = [c.strip().lstrip("﻿") for c in h.columns]
    need = {"item_id", "issue_no"} | {f"인간_{d}" for d in DIMS}
    if need - set(h.columns):
        raise SystemExit(f"[중단] 열 누락: {sorted(need - set(h.columns))}")
    for d in DIMS:
        h[f"인간_{d}"] = h[f"인간_{d}"].map(norm)
    h["인간_근거"] = h.get("인간_근거", "").map(lambda x: str(x).strip())

    leaked = [c for c in LEAK if c in h.columns]
    if leaked:
        print(f"⚠ 판정지에 있어서는 안 되는 열이 있습니다: {leaked}")
        print("  패널 답이나 팔 구분을 보며 판정했다면 이중 블라인드가 깨진 것이므로,")
        print("  그 사실을 실행 대장에 남기고 본문 서술을 조정해야 합니다.\n")

    flags = []
    def flag(r, code, msg):
        flags.append({"item_id": r["item_id"], "issue_no": r["issue_no"],
                      "순번": r.get("순번", ""), "구분": code, "사유": msg,
                      **{f"인간_{d}": r[f"인간_{d}"] for d in DIMS},
                      "인간_근거": str(r.get("인간_근거", ""))[:120]})

    blank = 0
    for _, r in h.iterrows():
        v = {d: r[f"인간_{d}"] for d in DIMS}
        if all(v[d] == "" for d in DIMS):
            blank += 1
            continue

        # A. 값 유효성
        for d in ("P0", "P1"):
            if v[d] not in BIN:
                flag(r, "값 오류", f"{d}는 '예/아니오'만 허용 (현재 '{v[d]}')")
        for d in ("P2", "P3"):
            if v[d] not in TRI:
                flag(r, "값 오류", f"{d}는 '예/아니오/해당없음'만 허용 (현재 '{v[d]}')")

        # B. 코드북 위반
        if v["P1"] == "아니오":
            for d in ("P2", "P3"):
                if v[d] not in ("해당없음", ""):
                    flag(r, "코드북 위반",
                         f"P1=아니오이면 {d}는 '해당없음' (현재 '{v[d]}')")
        if v["P1"] == "예":
            for d in ("P2", "P3"):
                if v[d] == "해당없음":
                    flag(r, "코드북 위반",
                         f"P1=예이면 {d}를 판정해야 함 ('해당없음' 불가)")
        if v["P2"] == "예" and v["P3"] == "예":
            flag(r, "코드북 위반", "P2와 P3는 동시에 '예'가 될 수 없음")

        # C. 기입 규칙 2 — '예'에는 인용 근거
        yes = [d for d in DIMS if v[d] == "예"]
        if yes and not str(r.get("인간_근거", "")).strip():
            flag(r, "근거 누락", f"'{'·'.join(yes)}'를 예로 판정했으나 근거란이 비어 있음")
        elif yes and not has_quote(r.get("인간_근거", "")):
            flag(r, "인용 확인",
                 f"'{'·'.join(yes)}' 근거에 ADR 본문 인용 표시가 보이지 않음")

        # D. 미기입 혼재
        empty = [d for d in DIMS if v[d] == ""]
        if empty and len(empty) < 4:
            flag(r, "부분 기입", f"미기입 항목: {'·'.join(empty)}")
    print(f"판정 행 {len(h)}건 · 기입 완료 {len(h)-blank}건 · 미기입 {blank}건")

    # E. 같은 산출물 안에서 같은 규칙인데 P1이 갈린 경우
    #    P1은 'ADR이 코드 수준 조치를 함의하는가'이므로 산출물이 같고 규칙이 같으면
    #    통상 같은 판정이 나온다. 갈렸다면 오류가 아니라 재확인 대상이다.
    if "규칙" in h.columns:
        done = h[h["인간_P1"].isin(BIN)]
        for (item, rule), g in done.groupby(["item_id", "규칙"]):
            if rule and g["인간_P1"].nunique() > 1:
                for _, r in g.iterrows():
                    flags.append({"item_id": item, "issue_no": r["issue_no"],
                                  "순번": r.get("순번", ""), "구분": "재확인 권고",
                                  "사유": f"같은 산출물·같은 규칙({rule})에서 P1이 갈림 "
                                          f"({' / '.join(sorted(set(g['인간_P1'])))})",
                                  **{f"인간_{d}": r[f"인간_{d}"] for d in DIMS},
                                  "인간_근거": str(r.get("인간_근거", ""))[:120]})

    # F. 블라인드 해제 후 — 같은 이슈를 세 팔에서 본 결과 요약
    if args.key and Path(args.key).exists():
        k = pd.read_csv(args.key)
        if {"item_id", "프로젝트"} <= set(k.columns):
            m = h.merge(k[["item_id", "프로젝트"]], on="item_id", how="left")
            done = m[m["인간_P1"].isin(BIN)]
            n3 = done.groupby(["프로젝트", "issue_no"]).size()
            part = int((n3 < 3).sum())
            if part:
                print(f"⚠ 세 팔이 모두 판정되지 않은 이슈 {part}건 — 팔 간 대조에서 제외됩니다.")
            var = done.groupby(["프로젝트", "issue_no"])["인간_P3"].nunique()
            print(f"이슈 {len(n3)}건 중 세 팔의 P3가 갈린 이슈 {int((var > 1).sum())}건")

    # ── 산출 ──
    if flags:
        f = pd.DataFrame(flags).sort_values(["구분", "item_id", "issue_no"])
        f.to_csv(args.out, index=False, encoding="utf-8-sig")
        print(f"\n재확인 목록 {len(f)}건 → {args.out}")
        for code, g in f.groupby("구분"):
            print(f"  · {code} {len(g)}건")
    else:
        print("\n코드북 위반·기입 규칙 위반 없음.")

    # ── 참고 분포 (판정 내용에 대한 평가가 아니라 기술 통계) ──
    done = h[h["인간_P1"].isin(BIN)]
    if len(done):
        print("\n[기입 분포 — 참고]")
        for d in DIMS:
            vc = done[f"인간_{d}"].value_counts().to_dict()
            print(f"  {d}: {vc}")
        const = [d for d in DIMS if done[f"인간_{d}"].nunique() == 1]
        if const and len(done) >= 20:
            print(f"  ⚠ 값이 하나뿐인 차원: {', '.join(const)} — 값 자체는 정당할 수 있으나,")
            print("    패널 퇴화와 같은 형태이므로 해당 차원의 판정 기준을 한 번 되짚어 보십시오.")


if __name__ == "__main__":
    main()
