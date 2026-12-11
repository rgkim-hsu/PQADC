# -*- coding: utf-8 -*-
"""
build_rq2_manifest.py — ADR_only(정본 65건) 기준 RQ2 생성 manifest 자동 조립

원리
----
- 정본 코퍼스 정의: 3_RESULT/ADR_only 의 *.png 스템 = doc_id (65건)
- 원 입력 위치: 3_RESULT/batch_results_0/{PDF스템}/
    · image_path  : classified_images/<분류모델>/1_시스템개념도/{doc_id}.png
                    (원 위치를 쓰는 이유: reasoning 보조 컨텍스트가 이미지 경로
                     기준으로 해석되므로, ADR_only 사본을 쓰면 입력 조건이 달라짐)
    · texts_folder: extracted_texts
- PDF스템 도출: doc_id 에서 끝의 _{페이지}_{이미지번호} 숫자 두 토큰 제거

사용
----
python build_rq2_manifest.py
  → 같은 폴더에 rq2_manifest.csv 생성 + 문제 항목 콘솔 보고
"""

from __future__ import annotations
import csv
import re
import sys
from pathlib import Path

# 경로 설정 (2_CODE/scripts 에서 실행 가정; 아니면 아래 REPO 수정)
REPO = Path(__file__).resolve().parent.parent.parent   # Bot@re-view
ADR_ONLY = REPO / "3_RESULT" / "ADR_only"
BATCH0 = REPO / "3_RESULT" / "batch_results_0"
OUT_CSV = Path(__file__).resolve().parent / "rq2_manifest.csv"

# 분류 모델 폴더 탐색 우선순위 (정본 분류는 qwen3.5_9b)
# 주의: 'gemma4_e4b'는 디스크에 이미 생성된 산출물 폴더명이므로 그대로 둔다.
#       실제 사용 모델은 gemma4:12b이며, 폴더명은 당시 상수값에서 유래한 레거시 라벨이다.
CLASSIFIER_DIRS = ["qwen3.5_9b", "gemma4_e4b", "ministral-3_14b"]

_TRAIL = re.compile(r"^(.*)_(\d+)_(\d+)$")


def pdf_stem_of(doc_id: str) -> str | None:
    m = _TRAIL.match(doc_id)
    return m.group(1) if m else None


def find_image(pdf_stem: str, doc_id: str) -> Path | None:
    base = BATCH0 / pdf_stem / "classified_images"
    for clf in CLASSIFIER_DIRS:
        p = base / clf / "1_시스템개념도" / f"{doc_id}.png"
        if p.exists():
            return p
    # 개념도 폴더에 없으면 구성도 폴더도 확인 (분류 경계 사례 대비)
    for clf in CLASSIFIER_DIRS:
        p = base / clf / "2_시스템구성도" / f"{doc_id}.png"
        if p.exists():
            return p
    return None


def main() -> None:
    if not ADR_ONLY.is_dir():
        sys.exit(f"[중단] ADR_only 폴더 없음: {ADR_ONLY}")
    if not BATCH0.is_dir():
        sys.exit(f"[중단] batch_results_0 폴더 없음: {BATCH0}")

    doc_ids = sorted(p.stem for p in ADR_ONLY.glob("*.png"))
    print(f"정본 코퍼스: {len(doc_ids)}건 (ADR_only png 기준)")
    if len(doc_ids) != 65:
        print(f"  ⚠ 65건이 아닙니다({len(doc_ids)}건). 계속 진행하되 확인 필요.")

    rows, problems = [], []
    for doc_id in doc_ids:
        stem = pdf_stem_of(doc_id)
        if stem is None:
            problems.append((doc_id, "doc_id 형식 불일치(_page_idx 없음)"))
            continue

        img = find_image(stem, doc_id)
        texts = BATCH0 / stem / "extracted_texts"

        issue = []
        if img is None:
            # 원 위치에 없으면 ADR_only 사본으로 폴백 (reasoning 폴백 발생 — 기록)
            fallback = ADR_ONLY / f"{doc_id}.png"
            if fallback.exists():
                img = fallback
                issue.append("원 위치 이미지 없음 → ADR_only 사본 사용(reasoning 미적용)")
            else:
                problems.append((doc_id, "이미지를 어디서도 찾지 못함"))
                continue
        if not texts.is_dir():
            issue.append(f"texts_folder 없음: {texts}")
            problems.append((doc_id, issue[-1]))
            continue

        rows.append({"doc_id": doc_id, "image_path": str(img),
                     "texts_folder": str(texts)})
        if issue:
            problems.append((doc_id, "; ".join(issue)))

    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["doc_id", "image_path", "texts_folder"])
        w.writeheader()
        w.writerows(rows)

    print(f"\nmanifest 작성: {OUT_CSV}  ({len(rows)}건)")
    if problems:
        print(f"\n[확인 필요 항목] {len(problems)}건")
        for d, msg in problems:
            print(f"  - {d}: {msg}")
    else:
        print("문제 항목 없음 — 전 문서 원 위치 입력으로 해석됨.")


if __name__ == "__main__":
    main()
