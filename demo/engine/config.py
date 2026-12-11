# -*- coding: utf-8 -*-
"""데모 설정. 우선순위: 환경변수 > demo/config.local.json > 기본값."""
from __future__ import annotations

import json
import os
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = DEMO_DIR / "data"
RUNS_DIR = DEMO_DIR / "runs"

_DEFAULTS = {
    # 실험 원본 루트 (rag_module·Chroma·개념도 이미지가 있는 곳). 없으면 번들만 사용.
    "botare_root": r"D:\Drives\rgApexAI\Bot@re-view",
    "ollama_url": "http://127.0.0.1:11434",
    # RQ2 생성 풀과 같은 Ollama 태그 (data/rq2/model_params.json 기준)
    "models": {"gemma": "gemma4:12b", "qwen": "qwen3.5:9b", "ministral": "ministral-3:14b"},
    "m_default": "qwen",
    # 논문 τ* 작동점 (제3장 제4절 3항 나목): τ_S −20%, τ_V +20%
    "mult_S": 0.8,
    "mult_V": 1.2,
    "host": "127.0.0.1",
    "port": 8765,
    "open_browser": True,
    # LIVE 생성 설정
    "num_predict": None,          # 출력 토큰 상한. None = 모델 기본값 (RQ2 생성 풀과 같은 조건)
    "live_timeout_sec": 600,
    # LIVE 생성의 내부 추론(thinking) 설정. None = 보내지 않음(런타임 기본값). 부록 4: 시연 환경에서 Qwen 3.5, Gemma 4 는 끈다
    "think": {"gemma": False, "qwen": False, "ministral": None},
    # LIVE 판정에 쓸 보정 프로파일: auto(현재 실행 환경과 일치하는 것) | rq2_202607 | current_YYYYMMDD
    "calibration_profile": "auto",
    "use_rag": True,              # rag_module 하이브리드 검색 사용 (가능할 때)
    "structure_search": False,    # 기본은 끔: 생성은 벡터, BM25 검색 컨텍스트만 쓴다(논문 구성). True 면 구조 검색(SPARQL)의 제약 섹션을 LIVE 생성 프롬프트에 넣는다(전수 비교 실험의 B 구성)
    "hf_offline": True,           # 임베딩 모델을 로컬 캐시에서만 로드 (외부 연결 0건 유지)
    "pool_stream_cps": 900,       # 풀 재생 시 화면 출력 속도(문자/초)
    # 탭 4 GitHub 폐쇄 루프: 공개 API 읽기 전용 조회 (GitHub·SonarCloud)
    "online_timeout_sec": 8,
    "github_token": None,         # 선택: 비인증 한도(시간당 60회)가 부족할 때만
}


CONFIG_ERROR: str | None = None   # config.local.json 을 읽지 못했을 때의 사유


def _load() -> dict:
    cfg = dict(_DEFAULTS)
    local = DEMO_DIR / "config.local.json"
    if local.exists():
        try:
            cfg.update(json.loads(local.read_text(encoding="utf-8-sig")))
        except Exception as e:  # 설정 오류로 데모가 죽지 않게 — 대신 화면 상태줄에 표시한다 (/api/status)
            global CONFIG_ERROR
            CONFIG_ERROR = f"config.local.json 읽기 실패 — 기본값으로 실행 중 (토큰·로컬 설정 무시됨): {e}"[:300]
            print(f"[config] {CONFIG_ERROR}")
    env = {
        "botare_root": os.environ.get("BOTARE_ROOT"),
        "ollama_url": os.environ.get("OLLAMA_HOST"),
        "port": os.environ.get("DEMO_PORT"),
    }
    for k, v in env.items():
        if v:
            cfg[k] = int(v) if k == "port" else v
    if not str(cfg["ollama_url"]).startswith("http"):
        cfg["ollama_url"] = "http://" + str(cfg["ollama_url"])
    return cfg


CFG = _load()


def botare_root() -> Path | None:
    p = Path(CFG["botare_root"])
    return p if p.exists() else None
