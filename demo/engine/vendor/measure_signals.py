# -*- coding: utf-8 -*-
"""
measure_signals.py — RQ2 풀 출력의 운영 신호 Q·S 사후 계측 (+C 결합)

조작적 정의 (§5.2 + 생성 템플릿 botare_prompt.txt 기준)
--------------------------------------------------------
Q (품질 대리) = 0.5·풍부도 + 0.5·5요소충족률
  - 풍부도 = min(1, 단어수 / W_ref), W_ref = 풀 단어수 중앙값(스크립트가 산출·기록)
  - 5요소 = ADR 표의 상황/결정/근거/결과/트레이드오프 행 존재 비율
S (구조 정합) = 구조 요소 체크리스트 충족 비율 (단일 출력 계측 성분)
  - H1 보고서 헤더 / ADR 섹션 / ADR 표(구분선 포함) / 위험 분석 섹션
  - 위험 항목 ≥5 / 위험 필드(설명·심각도·발생 가능성·대응 방안) 완비율
  ※ §5.2 의 'TEDS 자기 일관성' 성분은 복수 출력 신호이므로 D1 시점 S 에서
    제외하고 V 계열로 취급 (논문 §5.2 정밀화 필요 사항으로 표시)
C = rule_validator 산출(rule_check.csv)을 파일명으로 결합
V = replay 단계에서 후보 간 프록시 산포로 계산 (여기서는 계측하지 않음)

사용
----
python measure_signals.py -i <풀 md 폴더> -c rule_check.csv -o rq2_signals.csv
"""

from __future__ import annotations
import argparse
import glob
import os
import re
import sys

import pandas as pd

FIVE_ELEMENTS = ["상황", "결정", "근거", "결과", "트레이드오프"]
RISK_FIELDS = ["설명", "심각도", "발생 가능성", "대응 방안"]


def measure_q_components(text: str) -> dict:
    words = len(text.split())
    # ADR 표 행 존재: '| **상황(Context)** |' 유형 — 굵게/영문 병기 유무에 관대하게
    elements = sum(
        1 for e in FIVE_ELEMENTS
        if re.search(rf"\|\s*\*{{0,2}}\s*{e}", text)
    )
    return {"words": words, "five_elements": elements,
            "five_element_ratio": elements / len(FIVE_ELEMENTS)}


def measure_s(text: str) -> dict:
    checks = {}
    checks["h1_report"] = bool(re.search(r"^#\s+.*(아키텍처|분석 보고서)", text, re.M))
    checks["adr_section"] = bool(re.search(r"^##.*ADR", text, re.M))
    checks["adr_table"] = bool(re.search(r"^\|.*항목.*\|.*내용.*\|", text, re.M)
                               and re.search(r"^\|[\s\-:|]+\|$", text, re.M))
    checks["risk_section"] = bool(re.search(r"^##.*위험", text, re.M))
    risks = re.findall(r"^###\s*\d+\.", text, re.M)
    checks["risk_count_5"] = len(risks) >= 5
    # 위험 필드 완비율: 항목 수 × 4필드 대비 실제 등장 수 (항목 없으면 0)
    if risks:
        field_hits = sum(len(re.findall(rf"\*\*{f}", text)) for f in RISK_FIELDS)
        field_ratio = min(1.0, field_hits / (len(risks) * len(RISK_FIELDS)))
    else:
        field_ratio = 0.0
    s = (sum(checks.values()) + field_ratio) / (len(checks) + 1)
    return {"S": round(s, 4), "risk_items": len(risks),
            "risk_field_ratio": round(field_ratio, 4), **checks}


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ2 신호 Q·S 계측 (+C 결합)")
    ap.add_argument("-i", "--input-dir", required=True, help="풀 md 폴더 (rq2_pool)")
    ap.add_argument("-c", "--rule-check", default=None, help="rule_check.csv (C 결합)")
    ap.add_argument("-o", "--output", default="rq2_signals.csv")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.input_dir, "*_ADR.md")))
    if not files:
        sys.exit(f"[중단] md 없음: {args.input_dir}")
    print(f"계측 대상: {len(files)}개")

    rows = []
    for fp in files:
        text = open(fp, encoding="utf-8", errors="replace").read()
        q = measure_q_components(text)
        s = measure_s(text)
        rows.append({"file": os.path.basename(fp), **q, **s})
    df = pd.DataFrame(rows)

    # 풍부도 정규화 기준: 풀 단어수 중앙값 (기록해 두어 재현 가능)
    w_ref = float(df["words"].median())
    df["richness"] = (df["words"] / w_ref).clip(upper=1.0)
    df["Q"] = (0.5 * df["richness"] + 0.5 * df["five_element_ratio"]).round(4)
    print(f"W_ref (풀 단어수 중앙값) = {w_ref:.0f}")

    # C 결합
    if args.rule_check:
        rc = pd.read_csv(args.rule_check)[["file", "C", "hard_violation"]]
        df = df.merge(rc, on="file", how="left")
        n_miss = int(df["C"].isna().sum())
        if n_miss:
            print(f"⚠ rule_check 미결합 {n_miss}건 — 파일명 불일치 확인 필요")

    # 파일명 분해 (doc_id, rep, model)
    m = df["file"].str.extract(r"^(?P<doc_id>.+)_r(?P<rep>\d+)_(?P<model>gemma|qwen|ministral)_ADR\.md$")
    df = pd.concat([df, m], axis=1)
    df = df.dropna(subset=["doc_id"])
    df["rep"] = df["rep"].astype(int)

    cols = ["doc_id", "model", "rep", "Q", "S", "C", "hard_violation",
            "richness", "five_element_ratio", "words", "risk_items", "risk_field_ratio"]
    cols = [c for c in cols if c in df.columns]
    df[cols].to_csv(args.output, index=False, encoding="utf-8-sig")
    print(f"저장: {args.output}  ({len(df)}행)")
    print("\n신호 분포 요약:")
    for c in ("Q", "S", "C"):
        if c in df.columns:
            print(f"  {c}: 중앙값 {df[c].median():.3f}, 사분위 [{df[c].quantile(.25):.3f}, {df[c].quantile(.75):.3f}], min {df[c].min():.3f}")


def _self_test() -> None:
    good = """# 🏗️ 아키텍처 분석 보고서
## 📋 ADR (Architecture Decision Record)
### ADR-001: MQTT 채택
| 항목 | 내용 |
|------|------|
| **상황(Context)** | 문제 |
| **결정(Decision)** | MQTT |
| **근거(Rationale)** | 경량 |
| **결과(Consequences)** | 장점 |
| **트레이드오프(Trade-offs)** | 단점 |
## ⚠️ 잠재적 위험 분석
""" + "\n".join(
        f"### {i}. 위험{i}\n- **설명:** x\n- **심각도:** 🔴\n- **발생 가능성:** 🟡\n- **대응 방안:** y"
        for i in range(1, 6)) + "\n" + " ".join(["단어"] * 400)

    broken = "# 보고서\n결정만 서술하고 표도 위험 섹션도 없는 출력. " + " ".join(["단어"] * 50)

    for name, t in (("정상", good), ("훼손", broken)):
        q = measure_q_components(t); s = measure_s(t)
        print(f"[{name}] 5요소 {q['five_elements']}/5, words {q['words']}, S={s['S']}, 위험항목 {s['risk_items']}")
    qg, sg = measure_q_components(good), measure_s(good)
    qb, sb = measure_q_components(broken), measure_s(broken)
    assert qg["five_elements"] == 5 and sg["S"] > 0.9
    assert qb["five_elements"] <= 1 and sb["S"] < 0.3
    print("[자기검증 통과] 정상/훼손 출력의 Q·S 판별 정상")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        _self_test()
    else:
        main()
