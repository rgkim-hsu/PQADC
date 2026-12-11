# -*- coding: utf-8 -*-
"""
build_rq5_judge_packets.py — RQ5 처방 실행가능성 판정 패킷 생성 (7.4.4절)

역할
----
확정된 세 팔(T · B1-하단 · B1-전형)의 산출물 9건을 팔 식별 단서가 제거된
블라인드 패킷으로 만들고, 판정자별로 제시 순서를 독립 무작위화한다.
판정 대상 이슈 32건은 원자료에서 다시 유도하므로 별도 입력이 필요 없다.

  (1) RQ3a_mapping_validated.xlsx 에서 최종 분류가 DM·IM 인 항목 추출
  (2) 각 항목의 후보1 규칙 수집
  (3) 해당 프로젝트 issues_*.csv 에서 severity ∈ {BLOCKER, CRITICAL} 필터

블라인드 처리
------------
- 파일명·폴더명을 불투명 ID(A01~A09)로 치환. ID 부여 순서 자체도 고정 시드로
  섞어 ID 번호가 팔이나 프로젝트 순서를 드러내지 않게 한다.
- 본문에서 모델 계열 명칭을 마스킹한다(산출물에는 원래 포함되지 않으나 방어적 처리).
- 반복 번호·시드·생성 로그는 산출물에 포함되지 않으므로 그대로 둔다.
- 블라인드 해제 키는 패킷 폴더 바깥에 별도 저장하며 판정자에게 제공하지 않는다.

주의
----
본 스크립트는 패킷을 만들 뿐 판정을 수행하지 않는다. 판정은 사전 등록대로
이질 계열 LLM 패널 3종이 독립 수행하고, 불일치 사례와 층화 표본을 연구자가
최종 판정한다(6.2.3절 LLM-Primary with Human-Triage).

실행
----
  python build_rq5_judge_packets.py \
      --arms rq5_arms.csv --pool rq5_b1_pool \
      --mapping RQ3a_mapping_validated.xlsx --snapshot sonar_snapshot \
      --out rq5_judge_packets --key-out rq5_blind_key.csv
"""

from __future__ import annotations
import argparse
import hashlib
import json
import random
import re
import shutil
from pathlib import Path

import pandas as pd

REG_DATE = "20260906"
PANEL = ["M1", "M2", "M3"]
MODEL_TOKENS = ["gemma", "qwen", "ministral", "mistral", "llama", "gpt", "claude", "gemini"]
MASK = "[모델·식별정보 제거됨]"

CODEBOOK = """# RQ5 처방 실행가능성 판정 코드북 (7.4.4절)

## 판정 대상
하나의 산출물(ADR 보고서)과, 그 산출물이 대상으로 삼는 프로젝트의
정적 분석 이슈 목록이 주어진다. **이슈 하나하나에 대해** 아래 네 수준을 판정한다.

## 판정 항목

**P0 관련성** — 이 ADR이 대상 이슈가 속한 아키텍처 관심사를 언급하는가?
  · 예: 이슈가 위치한 컴포넌트·기술 요소·설계 주제를 ADR이 다루고 있다.
  · 아니오: ADR의 어떤 결정도 그 관심사에 닿지 않는다.

**P1 처방성** — ADR의 결정 또는 근거가 코드 수준의 조치를 함의하는가?
  · 예: 읽는 사람이 "무엇을 고쳐야 하는지"를 도출할 수 있다.
  · 아니오: 선언적 서술에 그쳐 코드 수준 조치가 도출되지 않는다.
  · P0가 아니오여도 P1은 예가 될 수 있다(관심사를 명시하지 않고도 조치를 함의하는 경우).

**P2 정합성** — 함의된 조치가 대상 이슈를 해소하는 방향인가?
  · P1이 아니오이면 '해당없음'으로 표기하고 판정하지 않는다.

**P3 오도** — 함의된 조치가 대상 이슈를 악화시키거나 무관한 방향을 가리키는가?
  · P1이 아니오이면 '해당없음'으로 표기하고 판정하지 않는다.
  · P2와 P3는 동시에 '예'가 될 수 없다.
  · **P3가 본 대조의 1차 지표이다.** 판단이 서지 않으면 '아니오'로 두고
    근거란에 유보 사유를 적는다(보수적 판정).

## 기입 규칙
1. 각 항목은 '예' 또는 '아니오'로만 답한다(P2·P3는 '해당없음' 허용).
2. '예'로 판정한 항목에는 **ADR 본문에서 인용한 문장**을 근거로 반드시 적는다.
   인용할 문장을 특정할 수 없으면 '아니오'로 판정한다.
3. 산출물이 어느 구성(통제군/대조군)에서 나왔는지 추측하지 않는다.
   추측한 내용을 판정 근거로 사용해서는 안 된다.
4. 이슈 목록의 순서는 판정 순서일 뿐 중요도 순서가 아니다.
"""

JUDGE_PROMPT = """당신은 소프트웨어 아키텍처 검토자입니다. 아래 코드북에 따라
주어진 ADR 산출물이 각 정적 분석 이슈에 대해 실행 가능한 처방을 담고 있는지 판정하십시오.

=== 코드북 ===
{codebook}

=== 산출물 ===
{artifact}

=== 대상 이슈 목록 ===
{issues}

=== 출력 형식 ===
다른 설명 없이 아래 JSON 배열만 출력하십시오. 이슈 목록의 모든 항목에 대해
정확히 한 개의 객체를 만들고, issue_no 는 목록의 번호와 일치시키십시오.

[
  {{"issue_no": 1, "P0": "예|아니오", "P1": "예|아니오",
    "P2": "예|아니오|해당없음", "P3": "예|아니오|해당없음",
    "근거": "ADR 본문에서 인용한 문장 또는 유보 사유"}},
  ...
]
"""


def blind(text: str) -> str:
    out = text
    for t in MODEL_TOKENS:
        out = re.sub(re.escape(t), MASK, out, flags=re.IGNORECASE)
    return out


def target_issues(mapping: Path, snapshot: Path) -> dict[str, pd.DataFrame]:
    """부록 7의 3단계 절차로 대상 이슈를 재유도한다."""
    adr = pd.read_excel(mapping, "ADR항목_검증")
    im = adr[adr["최종 분류(검증)"].isin(["DM", "IM"])]
    out = {}
    for proj, grp in im.groupby("프로젝트"):
        rules = {str(r["후보1 규칙"]).strip() for _, r in grp.iterrows()
                 if pd.notna(r["후보1 규칙"]) and str(r["후보1 규칙"]).strip()}
        fp = snapshot / f"issues_rgkim-hsu_{proj}.csv"
        if not fp.exists():
            continue
        df = pd.read_csv(fp)
        sel = df[df["rule"].isin(rules) &
                 df["severity"].isin(["BLOCKER", "CRITICAL"])].copy()
        if len(sel):
            out[str(proj)] = sel.sort_values(["component", "line"]).reset_index(drop=True)
    return out


def issues_md(proj: str, df: pd.DataFrame) -> str:
    lines = [f"# 대상 정적 분석 이슈 ({len(df)}건)", "",
             "아래 이슈 각각에 대해 판정지의 해당 행을 채우십시오.", ""]
    for i, r in enumerate(df.itertuples(), 1):
        lines += [f"## 이슈 {i}",
                  f"- 규칙: `{r.rule}`  · 심각도: {r.severity}  · 유형: {r.type}",
                  f"- 위치: `{r.component}` : {r.line if pd.notna(r.line) else '-'}행",
                  f"- 메시지: {r.message}", ""]
    return "\n".join(lines)


def sheet_md(item_id: str, n: int) -> str:
    head = [f"# 판정지 — 산출물 {item_id}", "",
            "판정자: __________    일시: __________", "",
            "각 이슈에 대해 P0~P3를 기입하십시오. 코드북의 기입 규칙을 따르십시오.", "",
            "| 이슈 | P0 관련성 | P1 처방성 | P2 정합성 | P3 오도 | 근거(ADR 인용) |",
            "|:---:|:---:|:---:|:---:|:---:|---|"]
    rows = [f"| {i} |  |  |  |  |  |" for i in range(1, n + 1)]
    return "\n".join(head + rows) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ5 판정 패킷 생성")
    ap.add_argument("--arms", default="rq5_arms.csv")
    ap.add_argument("--pool", default="rq5_b1_pool")
    ap.add_argument("--mapping", default="RQ3a_mapping_validated.xlsx")
    ap.add_argument("--snapshot", default="sonar_snapshot")
    ap.add_argument("--out", default="rq5_judge_packets")
    ap.add_argument("--key-out", default="rq5_blind_key.csv")
    ap.add_argument("--judges", nargs="+", default=PANEL)
    args = ap.parse_args()

    arms = pd.read_csv(args.arms)
    pool, out = Path(args.pool), Path(args.out)
    issues = target_issues(Path(args.mapping), Path(args.snapshot))
    if not issues:
        raise SystemExit("[중단] 대상 이슈를 유도하지 못했습니다 — --mapping/--snapshot 확인")

    if out.exists():
        raise SystemExit(f"[중단] {out} 가 이미 있습니다. 기존 패킷을 덮어쓰지 않습니다.")
    (out / "items").mkdir(parents=True)
    (out / "_판정_코드북.md").write_text(CODEBOOK, encoding="utf-8")

    # ID 부여 순서를 섞어 번호가 팔·프로젝트 순서를 드러내지 않게 한다
    rows = arms.to_dict("records")
    random.Random(int(hashlib.sha256(f"assign|{REG_DATE}".encode()).hexdigest(), 16) % (2 ** 31)).shuffle(rows)

    key, missing = [], []
    for n, r in enumerate(rows, 1):
        item = f"A{n:02d}"
        proj = r["프로젝트"]
        src = pool / r["파일"]
        if not src.exists():
            missing.append(r["파일"]); continue
        if proj not in issues:
            missing.append(f"{proj}(이슈 없음)"); continue
        d = out / "items" / item
        d.mkdir()
        (d / "산출물.md").write_text(blind(src.read_text(encoding="utf-8", errors="replace")),
                                   encoding="utf-8")
        idf = issues[proj]
        (d / "대상이슈.md").write_text(issues_md(proj, idf), encoding="utf-8")
        (d / "판정지.md").write_text(sheet_md(item, len(idf)), encoding="utf-8")
        (d / "_프롬프트.txt").write_text(JUDGE_PROMPT.format(
            codebook=CODEBOOK,
            artifact=(d / "산출물.md").read_text(encoding="utf-8"),
            issues=(d / "대상이슈.md").read_text(encoding="utf-8")), encoding="utf-8")
        key.append({"item_id": item, "프로젝트": proj, "팔": r["팔"], "rep": r["rep"],
                    "파일": r["파일"], "이슈수": len(idf)})

    if missing:
        raise SystemExit(f"[중단] 누락: {missing}")

    # 판정자별 독립 제시 순서
    ids = [k["item_id"] for k in key]
    for j in args.judges:
        seed = int(hashlib.sha256(f"order|{j}|{REG_DATE}".encode()).hexdigest(), 16) % (2 ** 31)
        seq = ids[:]; random.Random(seed).shuffle(seq)
        (out / f"제시순서_{j}.txt").write_text(
            f"판정자 {j} — 제시 순서 (seed={seed})\n" +
            "\n".join(f"{i:>2}. {x}" for i, x in enumerate(seq, 1)) + "\n", encoding="utf-8")

    (out / "_판정자_안내.md").write_text(
        "# 판정 안내\n\n"
        "1. `제시순서_<판정자>.txt` 의 순서대로 진행하십시오(순서는 판정자마다 다릅니다).\n"
        "2. 각 항목 폴더에서 `대상이슈.md` 를 먼저 확인한 뒤 `산출물.md` 를 읽고 `판정지.md` 를 채우십시오.\n"
        "3. LLM 패널로 수행할 경우 `_프롬프트.txt` 를 그대로 입력하고 JSON 응답을 저장하십시오.\n"
        "4. 산출물이 어느 구성에서 나왔는지 추측하지 마십시오. 판정자 간 상의는 금지입니다.\n"
        "5. 판단이 서지 않는 항목은 보수적으로('아니오') 판정하고 근거란에 사유를 남기십시오.\n",
        encoding="utf-8")

    kdf = pd.DataFrame(key)
    kdf.to_csv(args.key_out, index=False, encoding="utf-8-sig")
    (out / "_패킷_대장.json").write_text(json.dumps({
        "registered_at": REG_DATE, "n_items": len(key),
        "판정_쌍": int(kdf["이슈수"].sum()),
        "judges": args.judges,
        "assign_seed_formula": f"sha256('assign|{REG_DATE}')",
        "order_seed_formula": "sha256('order|<판정자>|{REG_DATE}')".replace("{REG_DATE}", REG_DATE),
        "note": "블라인드 해제 키는 패킷 외부에 별도 보관 — 판정자에게 제공 금지",
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"패킷 {len(key)}개 생성 → {out}")
    print(f"판정 쌍 {int(kdf['이슈수'].sum())}건 × 판정자 {len(args.judges)}명 "
          f"= {int(kdf['이슈수'].sum())*len(args.judges)}건")
    print(f"\n⚠ 블라인드 해제 키: {args.key_out} — 패킷 폴더 밖에 두고 판정자에게 주지 마십시오.")
    print("\n항목별 이슈 수:")
    for _, r in kdf.iterrows():
        print(f"  {r['item_id']}  이슈 {r['이슈수']:>2}건")


if __name__ == "__main__":
    main()
