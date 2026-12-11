# -*- coding: utf-8 -*-
"""
generate_rq3_adrs.py — RQ3-a 재작업용 ADR 재생성 (프로젝트 10 × 결정 5 = 50항목)

입력: rq3_inputs/{프로젝트}/README.md  (GitHub 아키텍처 자료)
모델: qwen3.5:9b (주 분석 모델, RQ2 와 동일)
출력: rq3_adrs/{프로젝트}_qwen_ADR.md + rq3_manifest.jsonl (seed·해시 기록)

RQ2 와의 차이(논문 §8.5 재작업 절차에 명시할 사항):
- 입력이 개념도 이미지가 아닌 텍스트 아키텍처 자료(README)이다.
  일부 대상 프로젝트에 다이어그램이 부재하여 텍스트 입력으로 통일한다.
- 프로젝트당 1회 생성(정렬 분석은 불안정성 실험이 아님). seed 기록으로 재현 보장.
"""

from __future__ import annotations
import hashlib
import json
import random
import time
import urllib.request
from datetime import datetime
from pathlib import Path

MODEL = "qwen3.5:9b"
OLLAMA = "http://localhost:11434"
IN_DIR = Path("rq3_inputs")
OUT_DIR = Path("rq3_adrs")
N_DECISIONS = 5

PROMPT = """당신은 IoT 소프트웨어 아키텍트입니다. 아래 오픈소스 프로젝트의 아키텍처 자료를 분석하여,
이 시스템의 핵심 아키텍처 의사결정 정확히 {n}건을 ADR(Architecture Decision Record)로 작성하십시오.

출력 형식 (마크다운, 다른 텍스트 없이 이 구조만):

# 🏗️ 아키텍처 분석 보고서: {name}

## 📋 ADR-001: [결정 제목]
| 항목 | 내용 |
|------|------|
| **상황(Context)** | ... |
| **결정(Decision)** | ... |
| **근거(Rationale)** | ... |
| **결과(Consequences)** | ... |
| **트레이드오프(Trade-offs)** | ... |

(ADR-002 ~ ADR-{n:03d} 동일 형식 반복)

작성 원칙:
- 각 결정은 자료에 실제로 나타난 구조·기술 선택에 근거할 것 (추측 금지)
- 결정(Decision)은 구체적 기술·구조 선택을 한 문장으로 명시할 것
- 결과(Consequences)에는 그 결정이 코드 품질·유지보수에 미치는 영향을 포함할 것

=== 프로젝트 아키텍처 자료 ===
{context}
"""


def chat(model: str, text: str, seed: int) -> str:
    payload = {"model": model,
               "messages": [{"role": "user", "content": text}],
               "stream": False,
               "think": False,  # 추론 토큰이 출력 예산을 소진하는 것을 방지
               "options": {"seed": seed,
                           "num_ctx": 16384,     # 긴 README 입력 수용
                           "num_predict": 4096}}
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(f"{OLLAMA}/api/chat", data=raw,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=600) as r:
        body = json.loads(r.read().decode("utf-8"))
    return (body.get("message") or {}).get("content", "")


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    manifest = OUT_DIR / "rq3_manifest.jsonl"
    projects = sorted(p.name for p in IN_DIR.iterdir() if p.is_dir())
    print(f"대상 {len(projects)}개 프로젝트")

    for p in projects:
        out = OUT_DIR / f"{p}_qwen_ADR.md"
        if out.exists():
            prev = out.read_text(encoding="utf-8", errors="replace")
            if prev.count("ADR-0") >= N_DECISIONS:
                print(f"[{p}] 건너뜀 (완전 생성 존재)")
                continue
            print(f"[{p}] 기존 파일 불완전({prev.count('ADR-0')}건) — 재생성")
        ctx = (IN_DIR / p / "README.md").read_text(encoding="utf-8", errors="replace")
        ctx = ctx[:8000]  # 컨텍스트 상한 (출력 예산 확보)
        text, seed, el, n_adr = "", 0, 0.0, 0
        for attempt in range(1, 4):
            seed = random.SystemRandom().randrange(1, 2**31 - 1)
            t0 = time.time()
            text = chat(MODEL, PROMPT.format(n=N_DECISIONS, name=p, context=ctx), seed)
            el = time.time() - t0
            n_adr = text.count("ADR-0")
            if text and n_adr >= N_DECISIONS:
                break
            print(f"[{p}] 시도 {attempt}: ADR {n_adr}건/{len(text)}자 — 재시도")
        if not text or n_adr < N_DECISIONS:
            print(f"[{p}] ⚠ 3회 시도 후에도 불완전 (ADR {n_adr}건)")
        out.write_text(text, encoding="utf-8")
        with open(manifest, "a", encoding="utf-8") as mf:
            mf.write(json.dumps({
                "project": p, "model": MODEL, "seed": seed,
                "adr_headers": n_adr, "chars": len(text),
                "elapsed_sec": round(el, 1),
                "sha256": hashlib.sha256(text.encode()).hexdigest()[:16],
                "timestamp": datetime.now().isoformat(timespec="seconds"),
            }, ensure_ascii=False) + "\n")
        print(f"[{p}] 완료 ({el:.0f}s, {len(text)}자, ADR {n_adr}건, seed={seed})")

    print(f"\n출력: {OUT_DIR} / manifest: {manifest}")


if __name__ == "__main__":
    main()
