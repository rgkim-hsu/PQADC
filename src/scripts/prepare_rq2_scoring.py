# -*- coding: utf-8 -*-
"""
prepare_rq2_scoring.py — RQ2 채점 입력 폴더 조립

역할
----
채점 엔진(calculate_similarity.py)은 같은 document_id 그룹 안에서
레퍼런스×비교모델 쌍을 만든다. RQ2 풀의 doc_id 는 '{원doc}_r{rep}' 형태이므로,
레퍼런스 ADR 을 rep 별로 복제해 같은 그룹에 넣어 주어야 짝이 성립한다.

수행 내용
---------
1) 레퍼런스 원본(ADR_Results/*) 무결성 대장:
   - 최초 실행 시 reference_hashes.json 생성 (파일별 sha256)
   - 재실행 시 대장과 대조 — 원본이 변했으면 중단(레퍼런스 불변 원칙)
2) 완비성 검사: 정본 65 doc_id × 5 레퍼런스 = 325 파일 존재 확인
3) 채점 폴더 조립:
   - 레퍼런스: {doc}_r{rep}_{Model}_ADR.md 로 5배 복제 (325→1625)
   - 풀 출력 : rq2_pool 의 md 를 그대로 복사 (975)
   → 채점 폴더 총 2,600 파일. calculate_similarity.py 를 이 폴더에 실행.

사용
----
python prepare_rq2_scoring.py --pool ..\..\3_RESULT\rq2_pool ^
                              --out  ..\..\3_RESULT\rq2_scoring_input
(경로 인자를 생략하면 위 기본값 사용)
"""

from __future__ import annotations
import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent   # Bot@re-view
ADR_ONLY = REPO / "3_RESULT" / "ADR_only"
ADR_RESULTS = REPO / "3_RESULT" / "ADR_Results"
HASH_LEDGER = ADR_RESULTS / "reference_hashes.json"

REPS = 5
REF_MODELS = 5   # Claude, ChatGPT, gemini, Mistral, Qwen3_6
# 모델 토큰 명시 목록 — Qwen3_6 처럼 밑줄 포함 토큰의 오분할 방지
_REF_TOKENS = r"(?:Claude|GPT|Gemini|gemini|Mistral|Qwen3_6|claude|gpt|mistral|qwen3_6)"
_REF_PAT = re.compile(rf"^(?P<doc>.+)_(?P<model>{_REF_TOKENS})_ADR\.md$")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect_references() -> dict:
    """ADR_Results 하위 전 폴더에서 *_ADR.md 수집 → {(doc_id, model): path}"""
    refs = {}
    for md in ADR_RESULTS.rglob("*_ADR.md"):
        m = _REF_PAT.match(md.name)
        if not m:
            continue
        refs[(m.group("doc"), m.group("model"))] = md
    return refs


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ2 채점 입력 폴더 조립")
    ap.add_argument("--pool", default=str(REPO / "3_RESULT" / "rq2_pool"))
    ap.add_argument("--out", default=str(REPO / "3_RESULT" / "rq2_scoring_input"))
    args = ap.parse_args()

    pool_dir = Path(args.pool)
    out_dir = Path(args.out)

    # ── 0. 정본 doc_id 목록 ──
    doc_ids = sorted(p.stem for p in ADR_ONLY.glob("*.png"))
    print(f"정본 코퍼스: {len(doc_ids)}건")

    # ── 1. 레퍼런스 수집·완비성 ──
    refs = collect_references()
    models = sorted({m for (_, m) in refs})
    print(f"레퍼런스 모델 감지: {models}")
    if len(models) != REF_MODELS:
        print(f"  ⚠ 레퍼런스가 {REF_MODELS}종이 아님({len(models)}종) — 계속 전 확인 필요")

    missing = [(d, m) for d in doc_ids for m in models if (d, m) not in refs]
    if missing:
        print(f"[중단] 레퍼런스 누락 {len(missing)}건:")
        for d, m in missing[:15]:
            print(f"  - {d} × {m}")
        sys.exit(1)
    print(f"완비성 통과: {len(doc_ids)}문서 × {len(models)}레퍼런스 = "
          f"{len(doc_ids) * len(models)}파일 확인")

    # ── 2. 무결성 대장 ──
    ledger_now = {f"{d}::{m}": sha256_of(p) for (d, m), p in refs.items()
                  if d in set(doc_ids)}
    if HASH_LEDGER.exists():
        ledger_old = json.loads(HASH_LEDGER.read_text(encoding="utf-8"))
        changed = [k for k in ledger_old
                   if k in ledger_now and ledger_now[k] != ledger_old[k]]
        if changed:
            print(f"[중단] 레퍼런스 원본이 대장과 다름 — {len(changed)}건 변경 감지:")
            for k in changed[:10]:
                print(f"  - {k}")
            print("레퍼런스는 불변 자산입니다. 변경 사유를 확인하기 전에는 채점을 진행하지 마십시오.")
            sys.exit(1)
        print("무결성 통과: 원본이 대장과 일치")
    else:
        HASH_LEDGER.write_text(json.dumps(ledger_now, ensure_ascii=False, indent=1),
                               encoding="utf-8")
        print(f"무결성 대장 최초 생성: {HASH_LEDGER}  ({len(ledger_now)}건)")

    # ── 3. 채점 폴더 조립 ──
    out_dir.mkdir(parents=True, exist_ok=True)

    n_ref = n_ref_skip = 0
    for (d, m), src in sorted(refs.items()):
        if d not in set(doc_ids):
            continue
        for rep in range(1, REPS + 1):
            dst = out_dir / f"{d}_r{rep}_{m}_ADR.md"
            if dst.exists():
                n_ref_skip += 1
                continue
            shutil.copy2(src, dst)
            n_ref += 1

    n_pool = n_pool_skip = 0
    if pool_dir.is_dir():
        for src in sorted(pool_dir.glob("*_ADR.md")):
            dst = out_dir / src.name
            if dst.exists():
                n_pool_skip += 1
                continue
            shutil.copy2(src, dst)
            n_pool += 1
    else:
        print(f"  ⚠ 풀 폴더 없음({pool_dir}) — 레퍼런스만 조립. 풀 완성 후 재실행하면 이어서 복사됨.")

    total = len(list(out_dir.glob("*_ADR.md")))
    print(f"\n조립 결과 → {out_dir}")
    print(f"  레퍼런스 복제: 신규 {n_ref} / 건너뜀 {n_ref_skip} (목표 {len(doc_ids)*len(models)*REPS})")
    print(f"  풀 출력 복사 : 신규 {n_pool} / 건너뜀 {n_pool_skip} (목표 {len(doc_ids)*3*REPS})")
    print(f"  현재 총 파일 : {total} (완성 기준 {len(doc_ids)*len(models)*REPS + len(doc_ids)*3*REPS})")


if __name__ == "__main__":
    main()
