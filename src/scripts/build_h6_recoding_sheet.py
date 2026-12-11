# -*- coding: utf-8 -*-
"""
build_h6_recoding_sheet.py — H6 오탐 재판정 워크시트 생성 (스니펫 자동 첨부)

1차 판정 실패 원인 중 '절차 결함(산출물 미확인 판정)'을 원천 차단하기 위해,
각 위반 표시 항목에 해당 ADR 텍스트의 **관련 발췌(스니펫)**를 직접 첨부한다.
판정자는 파일을 찾아 열 필요 없이 워크시트만으로 판정할 수 있다.

발췌 방식:
  - 규칙의 trigger 어휘가 등장하는 문맥(±N자)을 최대 3곳 추출 → "트리거 문맥"
  - 규칙의 require 어휘가 하나라도 등장하면 그 문맥도 추출 → "요건 후보 문맥"
    (require 가 하나도 없으면 '요건 어휘 미발견'으로 표기 — 진짜 위반 가능성 시사)
  - 판정자는 위 문맥 + 필요시 전문(별도 폴더)으로 판정

실행:
  python build_h6_recoding_sheet.py ^
    --sample sec84_fp_sample.csv ^
    --pool-dir "D:\\Drives\\rgApexAI\\Bot@re-view\\3_RESULT\\rq2_pool" ^
    --rules rules_draft.yaml ^
    --raters R1 R2 R3 ^
    --out h6_recoding

산출:
  h6_recoding/H6재판정_<판정자>.xlsx   판정자별 워크시트(드롭다운 Y/N, 스니펫 포함)
  h6_recoding/snippets/<no>_<rule>.md  항목별 전체 스니펫(길 때 참조용)
  h6_recoding/판정기준_요약.md          기준 문서 요약(워크시트 동봉용)
"""
from __future__ import annotations
import argparse
import re
from pathlib import Path

import pandas as pd
import yaml
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

CTX = 160  # 문맥 발췌 반경(자)


def read_csv_any(p: str) -> pd.DataFrame:
    for enc in ("utf-8-sig", "cp949", "utf-8"):
        try:
            return pd.read_csv(p, encoding=enc)
        except Exception:
            continue
    raise RuntimeError(f"읽기 실패: {p}")


def load_rules(p: str) -> dict:
    y = yaml.safe_load(open(p, encoding="utf-8"))
    rules = y["rules"] if isinstance(y, dict) and "rules" in y else y
    return {r["id"]: r for r in rules}


def find_file(pool: Path, doc_id: str, model: str, rep) -> Path | None:
    rep = str(rep)
    pats = (f"_{rep}", f"rep{rep}", f"r{rep}", f"-{rep}")
    cands = []
    for p in pool.rglob("*.md"):
        s = str(p).lower()
        if doc_id.lower() in s and str(model).lower() in s:
            cands.append(p)
    for p in cands:
        if any(t in str(p).lower() for t in pats):
            return p
    return cands[0] if cands else None


def contexts(text: str, words: list[str], limit: int = 3) -> list[str]:
    """어휘가 등장하는 문맥 발췌."""
    out = []
    for w in words or []:
        for m in re.finditer(re.escape(str(w)), text, re.IGNORECASE):
            s = max(0, m.start() - CTX)
            e = min(len(text), m.end() + CTX)
            frag = " ".join(text[s:e].split())
            out.append(f"…{frag}…")
            if len(out) >= limit:
                return out
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", default="sec84_fp_sample.csv")
    ap.add_argument("--pool-dir", required=True)
    ap.add_argument("--rules", default="rules_draft.yaml")
    ap.add_argument("--raters", nargs="+", default=["R1", "R2", "R3"])
    ap.add_argument("--out", default="h6_recoding")
    args = ap.parse_args()

    df = read_csv_any(args.sample)
    rules = load_rules(args.rules)
    pool = Path(args.pool_dir)
    out = Path(args.out)
    (out / "snippets").mkdir(parents=True, exist_ok=True)

    rows, missing = [], 0
    for i, r in df.iterrows():
        rid = r["rule_id"]
        rule = rules.get(rid, {})
        fp = find_file(pool, r["doc_id"], r.get("model", ""), r.get("rep", ""))
        if fp is None:
            missing += 1
            trig_ctx = req_ctx = "⚠ 산출물 파일 미발견 — 판정 불가(보정 세션에서 처리)"
            req_found = "?"
        else:
            text = fp.read_text(encoding="utf-8", errors="replace")
            tc = contexts(text, rule.get("trigger") or [])
            rc = contexts(text, rule.get("require") or [])
            trig_ctx = "\n".join(tc) if tc else "(트리거 어휘 문맥 없음 → 트리거 오작동 가능)"
            req_ctx = "\n".join(rc) if rc else "(요건 어휘 미발견 — 검증기 기준)"
            req_found = "있음" if rc else "없음"
            (out / "snippets" / f"{i+1:03d}_{rid}.md").write_text(
                f"# {i+1:03d} {rid} — {r['doc_id']} / {r.get('model','')} / rep{r.get('rep','')}\n\n"
                f"## 규칙\n{rule.get('description','')}\n\n"
                f"- trigger: {rule.get('trigger')}\n- require: {rule.get('require')}\n\n"
                f"## 트리거 문맥\n{trig_ctx}\n\n## 요건 후보 문맥\n{req_ctx}\n\n"
                f"## 전문 경로\n{fp}\n", encoding="utf-8")
        rows.append({
            "No": i + 1, "규칙": rid, "심각도": r.get("severity", ""),
            "규칙 요구사항": rule.get("description", ""),
            "doc_id": r["doc_id"], "model": r.get("model", ""), "rep": r.get("rep", ""),
            "요건어휘 검출": req_found,
            "트리거 문맥(발췌)": trig_ctx[:900],
            "요건 후보 문맥(발췌)": req_ctx[:900],
        })

    base = pd.DataFrame(rows)

    guide = [
        ("판정 대상", "검증기가 '위반'으로 표시한 항목이 실제로 위반인지 판정한다."),
        ("Y (진짜 위반)", "규칙이 요구하는 내용이 산출물에 의미상 존재하지 않는다."),
        ("N (오탐)", "규칙이 요구하는 내용이 의미상 존재하는데 검증기가 위반으로 표시했다."),
        ("기준1 구체성", "구체적 방식·유형 명시가 있어야 충족(N). 개념 언급만으로는 불충족(Y). "
                     "예 E02: 'OAuth 2.0/JWT'=N / '보안 계층을 둔다'=Y"),
        ("기준2 동의어", "require 목록에 없어도 의미 동등하고 구체적이면 충족(N). "
                     "예 E06: 'Fail-Safe', 'UPS', 'N+1 이중화'. 이때 메모에 '동의어 미인식: <표현>' 기록"),
        ("기준3 트리거오작동", "규칙이 적용될 상황이 아닌데 발동 → N, 메모에 '트리거 오작동'"),
        ("금지", "스니펫 미확인 상태의 임의 기본값 부여 금지. 판단 불가 시 '보류'로 기록."),
        ("보고", "오탐률이 기준(10%)을 넘어도 그대로 보고한다."),
    ]

    for rater in args.raters:
        wb = Workbook()
        ws = wb.active; ws.title = "재판정"
        cols = list(base.columns) + ["판정(Y/N/보류)", "메모(N이면 근거 필수)"]
        ws.append(cols)
        hf = Font(bold=True); fill = PatternFill("solid", start_color="D9E1F2")
        for c in ws[1]:
            c.font = hf; c.fill = fill
        for _, r in base.iterrows():
            ws.append(list(r.values) + ["", ""])
        dv = DataValidation(type="list", formula1='"Y,N,보류"', allow_blank=True)
        ws.add_data_validation(dv); dv.add(f"K2:K{len(base)+1}")
        widths = {"A": 5, "B": 7, "C": 8, "D": 34, "E": 26, "F": 10, "G": 5,
                  "H": 11, "I": 58, "J": 58, "K": 14, "L": 40}
        for col, w in widths.items():
            ws.column_dimensions[col].width = w
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")

        g = wb.create_sheet("판정기준")
        g.append(["항목", "내용"])
        for c in g[1]:
            c.font = hf; c.fill = fill
        for k, v in guide:
            g.append([k, v])
        g.column_dimensions["A"].width = 18
        g.column_dimensions["B"].width = 110
        for row in g.iter_rows():
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")

        wb.save(out / f"H6재판정_{rater}.xlsx")

    print(f"완료 → {out}")
    print(f"  워크시트: {', '.join('H6재판정_'+r+'.xlsx' for r in args.raters)}")
    print(f"  스니펫: {out/'snippets'} ({len(base)}건)")
    if missing:
        print(f"  ⚠ 산출물 미발견 {missing}건 — --pool-dir 경로/파일명 규칙 확인 필요")
    else:
        print("  전 항목 스니펫 첨부 완료 (파일 열람 없이 판정 가능)")


if __name__ == "__main__":
    main()
