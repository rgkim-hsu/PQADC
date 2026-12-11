# -*- coding: utf-8 -*-
"""
generate_rq5_b1_pool.py — RQ5 대조군 B1 반복 생성 풀 (7.4.2절)

목적
----
7.4.2절의 대조군 B1은 "동일 입력에 대해 통제 없이 단일 생성한 ADR"이며,
전형 사례와 최악 사례 두 표본을 사전 등록 규칙으로 뽑기 위해 k회 반복분이 필요하다.
본 스크립트는 generate_rq3_adrs.py 와 모델·프롬프트·생성 파라미터를 완전히 동일하게
유지한 채 반복 축(rep 1..k)만 추가한다. 통제(PQADC)·의미 검증은 적용하지 않는다.

generate_rq3_adrs.py 와의 유일한 차이
  (1) 대상: 7.4.1절 사전 등록 3개 프로젝트로 한정
  (2) 반복: 프로젝트당 k회 (기본 5)
  (3) seed: SystemRandom 이 아니라 (프로젝트, rep, 등록일) 해시로 결정 —
      사전 등록 시점에 seed 가 확정되므로 사후 선택의 여지가 없다.

출력
----
  rq5_b1_pool/{프로젝트}_r{k}_qwen_ADR.md     ← measure_signals.py 파일명 규약과 호환
  rq5_b1_pool/rq5_b1_manifest.jsonl          ← seed·sha256·소요시간 대장

실행
----
  python generate_rq5_b1_pool.py --in-dir rq3_inputs --out rq5_b1_pool
  (중단 후 재실행하면 완전 생성된 파일은 건너뛴다)

이후 절차
  python rule_validator.py -i rq5_b1_pool -r rules_draft.yaml -o rq5_b1_rule_check.csv
  python measure_signals.py -i rq5_b1_pool -c rq5_b1_rule_check.csv -o rq5_b1_signals.csv
  python select_rq5_b1.py  -s rq5_b1_signals.csv -o rq5_b1_selection.csv
"""

from __future__ import annotations
import argparse
import hashlib
import json
import time
import urllib.request
from datetime import datetime
from pathlib import Path

MODEL = "qwen3.5:9b"
OLLAMA = "http://localhost:11434"
N_DECISIONS = 5

# 7.4.1절 사전 등록 대상 (자료에 의해 결정됨 — 임의 변경 금지)
TARGETS = ["HomeBlaze", "Plant-Disease-Detection", "Smart-Farm-moxer"]
REG_DATE = "20260906"          # 사전 등록일 — seed 유도에 사용, 고정

# generate_rq3_adrs.py 와 동일한 프롬프트 (문자 단위 동일 유지)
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


def seed_for(project: str, rep: int) -> int:
    """사전 등록 가능한 결정론적 seed."""
    h = hashlib.sha256(f"{project}|r{rep}|{REG_DATE}".encode()).hexdigest()
    return int(h, 16) % (2 ** 31 - 1) + 1


def chat(model: str, text: str, seed: int) -> str:
    payload = {"model": model,
               "messages": [{"role": "user", "content": text}],
               "stream": False,
               "think": False,
               "options": {"seed": seed, "num_ctx": 16384, "num_predict": 4096}}
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(f"{OLLAMA}/api/chat", data=raw,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=900) as r:
        body = json.loads(r.read().decode("utf-8"))
    return (body.get("message") or {}).get("content", "")


def main() -> None:
    ap = argparse.ArgumentParser(description="RQ5 대조군 B1 반복 생성 풀")
    ap.add_argument("--in-dir", default="rq3_inputs", help="프로젝트별 README.md 상위 폴더")
    ap.add_argument("--out", default="rq5_b1_pool")
    ap.add_argument("-k", "--reps", type=int, default=5)
    ap.add_argument("--projects", nargs="*", default=None,
                    help="기본값은 7.4.1절 사전 등록 3개. 지정 시 사전 등록 위반이므로 사유를 기록할 것.")
    args = ap.parse_args()

    projects = args.projects or TARGETS
    if args.projects:
        print("⚠ 사전 등록 대상과 다른 프로젝트가 지정되었습니다. 사유를 대장에 기록하십시오.")

    in_dir, out = Path(args.in_dir), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    manifest = out / "rq5_b1_manifest.jsonl"

    missing = [p for p in projects if not (in_dir / p / "README.md").exists()]
    if missing:
        raise SystemExit(f"[중단] 입력 없음: {missing} — --in-dir 경로를 확인하세요.")

    total = len(projects) * args.reps
    done = 0
    print(f"대상 {len(projects)}개 프로젝트 × {args.reps}회 = {total}건 (model={MODEL})\n")

    for p in projects:
        ctx = (in_dir / p / "README.md").read_text(encoding="utf-8", errors="replace")[:8000]
        for rep in range(1, args.reps + 1):
            done += 1
            fp = out / f"{p}_r{rep}_qwen_ADR.md"
            if fp.exists() and fp.read_text(encoding="utf-8", errors="replace").count("ADR-0") >= N_DECISIONS:
                print(f"[{done}/{total}] {p} r{rep} — 건너뜀 (완전 생성 존재)")
                continue

            seed = seed_for(p, rep)
            text, el, n_adr = "", 0.0, 0
            for attempt in range(1, 4):
                t0 = time.time()
                text = chat(MODEL, PROMPT.format(n=N_DECISIONS, name=p, context=ctx), seed)
                el = time.time() - t0
                n_adr = text.count("ADR-0")
                if text and n_adr >= N_DECISIONS:
                    break
                print(f"    시도 {attempt}: ADR {n_adr}건/{len(text)}자 — 재시도 (동일 seed 유지)")
            if not text or n_adr < N_DECISIONS:
                print(f"    ⚠ 3회 시도 후에도 불완전 (ADR {n_adr}건) — 그대로 저장하고 대장에 기록")

            fp.write_text(text, encoding="utf-8")
            with open(manifest, "a", encoding="utf-8") as mf:
                mf.write(json.dumps({
                    "project": p, "rep": rep, "model": MODEL, "seed": seed,
                    "seed_formula": f"sha256('{p}|r{rep}|{REG_DATE}') mod (2^31-1) + 1",
                    "adr_headers": n_adr, "chars": len(text),
                    "complete": n_adr >= N_DECISIONS,
                    "elapsed_sec": round(el, 1),
                    "sha256": hashlib.sha256(text.encode()).hexdigest(),
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                }, ensure_ascii=False) + "\n")
            print(f"[{done}/{total}] {p} r{rep} — {el:.0f}s, {len(text)}자, ADR {n_adr}건, seed={seed}")

    print(f"\n완료 → {out}  (대장: {manifest.name})")
    print("다음 단계:")
    print(f"  python rule_validator.py -i {out} -r rules_draft.yaml -o rq5_b1_rule_check.csv")
    print(f"  python measure_signals.py -i {out} -c rq5_b1_rule_check.csv -o rq5_b1_signals.csv")
    print( "  python select_rq5_b1.py  -s rq5_b1_signals.csv -o rq5_b1_selection.csv")


if __name__ == "__main__":
    main()
