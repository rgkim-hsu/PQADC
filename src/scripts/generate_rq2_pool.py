# -*- coding: utf-8 -*-
"""
generate_rq2_pool.py — RQ2 생성 풀(65문서 × 3모델 × 5반복 = 975 출력) 구축

위치: 2_CODE/scripts/ 에 두고 실행 (rag_module 등 기존 파이프라인 재사용)

설계 원칙
---------
1) 운영 파이프라인(rag_module.RAGSystem)을 그대로 재사용한다.
   프롬프트·RAG 검색·이미지 처리 경로를 바꾸지 않으므로, 측정되는 변동은
   실제 운영에서 발생하는 디코딩 비결정성 그 자체다(정의 3.1 within-model).

2) 생성 파라미터 처리 (§7.6 재현성):
   - temperature 등은 운영값(모델 기본값)을 절대 덮어쓰지 않는다.
     대신 /api/show 로 각 모델의 실효 파라미터를 조회해 manifest에 기록한다.
   - seed 는 rep 마다 무작위 생성해 options 로 명시 주입하고 기록한다.
     → 반복 간 출력은 서로 다르되(비결정성 측정 가능), 각 출력은
       기록된 seed 로 사후 재현 가능하다.
   현행 _ollama_chat_invoke 에는 options 인자가 없으므로, 이 스크립트가
   options 주입 버전으로 monkeypatch 한다(원 코드는 수정하지 않음).

3) 파일명 규칙: {doc_id}_r{rep}_{model_token}_ADR.md
   calculate_similarity.py 의 파서가 r{rep} 를 document_id 로 흡수하므로
   채점 엔진을 무수정 재사용할 수 있다(dedup 충돌 없음).
   축약 단계(rq2_reduce.py)에서 정규식 _r(\\d+)$ 로 rep 를 재분리한다.

4) 루프 순서: 모델(외) → 문서(중) → 반복(내).
   RTX 2080 Ti 11GB 에서 모델 스왑 thrash 를 피하기 위해 한 모델을
   메모리에 올린 채 전체 문서·반복을 마치고 다음 모델로 넘어간다.

5) 재개(resume) 가능: 이미 존재하는 출력 파일은 건너뛴다.
   → 중단·재시작해도 완료분을 다시 생성하지 않는다.

6) 셀 완료 시 즉시 퇴화(degenerate) 점검: 5회 출력이 모두 동일하면
   경고를 남긴다(temperature=0 등으로 비결정성이 소멸한 신호).

입력 manifest (CSV, 필수 열: doc_id, image_path, texts_folder)
   KCI 실험과 동일한 65건의 (문서, 개념도 이미지, 텍스트 폴더) 목록.
   기존 batch 실행에 쓰인 목록을 그대로 CSV 화하면 된다.

출력
   --output-dir 아래:
     {doc_id}_r{rep}_{model}_ADR.md   (순수 생성 본문만; 메타 헤더 없음)
     pool_manifest.jsonl              (출력별 seed·모델·시각·소요시간 기록)
     model_params.json                (/api/show 로 조회한 모델별 실효 파라미터)

사용 예
   python generate_rq2_pool.py -m manifest.csv -o ../../3_RESULT/rq2_pool
   python generate_rq2_pool.py -m manifest.csv -o out --models gemma qwen
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

# ── 기존 파이프라인 경로 설정 (rag_module 과 동일 방식) ─────────────────────
_here = Path(__file__).resolve().parent          # 2_CODE/scripts
_code_root = _here.parent                        # 2_CODE
sys.path.insert(0, str(_code_root / "core"))
sys.path.insert(0, str(_code_root / "doc_pipeline"))

import rag_module  # noqa: E402  (운영 파이프라인 재사용)

# ── 상수 ─────────────────────────────────────────────────────────────────────
REPS = 5
MODEL_TOKENS = ["gemma", "qwen", "ministral"]    # KCI 로컬 3모델과 동일
DISPLAY = {"gemma": "Gemma", "qwen": "Qwen", "ministral": "Ministral"}
TIMEOUT_SEC = 300


# ── options 주입 가능한 chat invoke (원본 시그니처 + options) ────────────────
def _chat_invoke_with_options(
    model: str,
    user_text: str,
    images_b64: list,
    *,
    timeout_sec: int = TIMEOUT_SEC,
) -> str:
    """rag_module._ollama_chat_invoke 대체본.

    전역 _CURRENT_OPTIONS 를 payload["options"] 로 주입한다.
    temperature 는 넣지 않는다(운영 기본값 유지). seed 만 명시한다.
    """
    url = rag_module._ollama_base_url() + "/api/chat"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": user_text, "images": images_b64}],
        "stream": False,
    }
    if _CURRENT_OPTIONS:
        payload["options"] = dict(_CURRENT_OPTIONS)
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url, data=raw, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    msg = body.get("message") or {}
    content = msg.get("content")
    return content if isinstance(content, str) else ("" if content is None else str(content))


_CURRENT_OPTIONS: dict = {}
rag_module._ollama_chat_invoke = _chat_invoke_with_options  # monkeypatch


# ── 모델 실효 파라미터 조회 (/api/show) — 기록용, 변경하지 않음 ──────────────
def fetch_model_params(ollama_model_name: str) -> dict:
    url = rag_module._ollama_base_url() + "/api/show"
    raw = json.dumps({"model": ollama_model_name}).encode("utf-8")
    req = urllib.request.Request(
        url, data=raw, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return {
            "parameters": body.get("parameters", ""),
            "details": body.get("details", {}),
        }
    except Exception as e:  # 조회 실패는 치명적이지 않음 — 기록만 비움
        return {"error": str(e)}


def resolve_ollama_name(token: str) -> str:
    """config_models 우선, 실패 시 rag_module 과 동일한 fallback 매핑."""
    try:
        from config_models import get_ollama_model
        return get_ollama_model(token, "gemma4:12b")
    except ImportError:
        return {
            "gemma": "gemma4:12b",
            "qwen": "qwen3.5:9b",
            "ministral": "ministral-3:14b",
        }.get(token, "gemma4:12b")


# ── manifest 로드 ────────────────────────────────────────────────────────────
def load_manifest(path: str) -> list:
    rows = []
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        need = {"doc_id", "image_path", "texts_folder"}
        missing = need - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"manifest 필수 열 누락: {missing}")
        for r in reader:
            if r["doc_id"].strip():
                rows.append({k: r[k].strip() for k in need})
    return rows


# ── 본체 ─────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser(description="RQ2 생성 풀 구축 (65×3×5)")
    ap.add_argument("-m", "--manifest", required=True, help="문서 목록 CSV")
    ap.add_argument("-o", "--output-dir", required=True, help="출력 디렉토리")
    ap.add_argument("--models", nargs="+", default=MODEL_TOKENS,
                    choices=MODEL_TOKENS, help="생성 모델 (기본: 3개 전부)")
    ap.add_argument("--reps", type=int, default=REPS, help="반복 수 (기본 5)")
    ap.add_argument("--chroma-db", default=None,
                    help="Chroma DB 경로 (기본: 5_DB/chroma_db_hf)")
    args = ap.parse_args()

    repo_root = _code_root.parent
    chroma_path = args.chroma_db or str(repo_root / "5_DB" / "chroma_db_hf")
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "pool_manifest.jsonl"
    params_path = out_dir / "model_params.json"

    docs = load_manifest(args.manifest)
    print(f"문서 {len(docs)}건 × 모델 {len(args.models)}개 × 반복 {args.reps}회 "
          f"= 목표 {len(docs) * len(args.models) * args.reps} 출력")

    # 모델 실효 파라미터 기록 (측정 조건 θ 의 문서화 — 논문 §8.3 보고용)
    model_params = {}
    for token in args.models:
        name = resolve_ollama_name(token)
        model_params[token] = {"ollama_model": name, **fetch_model_params(name)}
        print(f"  [{DISPLAY[token]}] ollama={name}")
    params_path.write_text(
        json.dumps(model_params, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    rag = rag_module.RAGSystem(chroma_path)

    done = skipped = failed = 0
    t_start = time.time()

    # 루프: 모델(외) → 문서(중) → 반복(내)  — VRAM 스왑 최소화
    for token in args.models:
        ollama_name = resolve_ollama_name(token)
        print(f"\n{'='*70}\n모델 [{DISPLAY[token]}] ({ollama_name}) 시작\n{'='*70}")

        for d in docs:
            doc_id = d["doc_id"]
            cell_files = []

            for rep in range(1, args.reps + 1):
                fname = f"{doc_id}_r{rep}_{token}_ADR.md"
                fpath = out_dir / fname
                cell_files.append(fpath)

                if fpath.exists() and fpath.stat().st_size > 0:
                    skipped += 1
                    continue

                # rep 별 무작위 seed — 명시 주입 + 기록 (재현 가능한 비결정성)
                seed = random.SystemRandom().randrange(1, 2**31 - 1)
                global _CURRENT_OPTIONS
                _CURRENT_OPTIONS = {"seed": seed}

                t0 = time.time()
                try:
                    result = rag.process_image(
                        d["image_path"], d["texts_folder"],
                        llm_model=token, llm_display=DISPLAY[token],
                        result_dir=None,        # 자체 저장 (메타 헤더 오염 방지)
                    )
                except Exception as e:
                    failed += 1
                    print(f"  [실패] {fname}: {e}")
                    continue
                elapsed = time.time() - t0

                if not result or len(result.strip()) < 200:
                    failed += 1
                    print(f"  [실패] {fname}: 출력이 비었거나 너무 짧음 "
                          f"({len(result.strip()) if result else 0}자)")
                    continue

                fpath.write_text(result, encoding="utf-8")
                done += 1

                with open(manifest_path, "a", encoding="utf-8") as mf:
                    mf.write(json.dumps({
                        "file": fname, "doc_id": doc_id, "model": token,
                        "ollama_model": ollama_name, "rep": rep, "seed": seed,
                        "elapsed_sec": round(elapsed, 1),
                        "output_chars": len(result),
                        "sha256": hashlib.sha256(result.encode()).hexdigest()[:16],
                        "timestamp": datetime.now().isoformat(timespec="seconds"),
                    }, ensure_ascii=False) + "\n")

                print(f"  [완료] {fname} ({elapsed:.0f}s, {len(result)}자, seed={seed})")

            # 셀 완료 시 퇴화 점검: 반복 출력이 모두 동일하면 경고
            hashes = set()
            for fp in cell_files:
                if fp.exists():
                    hashes.add(hashlib.sha256(fp.read_bytes()).hexdigest())
            if len([fp for fp in cell_files if fp.exists()]) >= 2 and len(hashes) == 1:
                print(f"  ⚠ [퇴화 경고] {doc_id}/{token}: 반복 출력이 전부 동일. "
                      f"temperature=0 또는 seed 미반영 의심 — 설정 확인 필요.")

    total_min = (time.time() - t_start) / 60
    print(f"\n{'='*70}")
    print(f"완료 {done} / 건너뜀 {skipped} / 실패 {failed}  (총 {total_min:.0f}분)")
    print(f"출력: {out_dir}")
    print(f"manifest: {manifest_path}")
    print(f"모델 파라미터 기록: {params_path}")


if __name__ == "__main__":
    main()
