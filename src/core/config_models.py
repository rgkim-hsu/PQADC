"""
LLM 모델 설정 통합 (중복 제거)
전체 프로젝트에서 사용하는 Ollama 모델 매핑을 한 곳에서 관리
"""

import re

# Ollama Vision LLM 모델 매핑
# 최종 실험(2026-04, ADR 코퍼스 585건)은 gemma4:12b로 수행하였다.
# 초기 예비 실행에서 사용한 gemma4:e4b는 최종 결과에 포함되지 않는다.
# 3_RESULT 산출물 폴더명 'gemma4_e4b'는 당시 상수값에서 유래한 레거시 라벨이다.
OLLAMA_MODELS = {
    'gemma': 'gemma4:12b',
    'qwen': 'qwen3.5:9b',
    'llama': 'llama3.2-vision',
    'ministral': 'ministral-3:14b',
}

# 사용자 선택용 디스플레이 매핑 (UI에서 사용)
OLLAMA_DISPLAY_MODELS = {
    'gemma(gemma4:12b)': 'gemma4:12b',
    'qwen(qwen3.5:9b)': 'qwen3.5:9b',
    'llama(llama3.2-vision)': 'llama3.2-vision',
    'ministral(ministral-3:14b)': 'ministral-3:14b',
}

# 배치 스크립트용 선택지 (번호 선택)
LLM_CHOICES = {
    "1": ("gemma", "gemma4:12b"),
    "2": ("qwen", "qwen3.5:9b"),
    "3": ("llama", "llama3.2-vision"),
    "4": ("ministral", "ministral-3:14b"),
}

def get_ollama_model(model_key: str, default: str = 'ministral-3:14b') -> str:
    """LLM 키로 실제 Ollama 모델 태그 반환"""
    return OLLAMA_MODELS.get(model_key, default)


def short_llm_tag_for_filename(llm: str) -> str:
    """생성 문서 파일명에 쓰는 짧은 LLM 식별자 (gemma, qwen, llama, ministral).

    Ollama 태그(`gemma4:12b`)나 `gemma_gemma4_12b` 같은 복합 문자열은 한 키로 축약한다.
    """
    if not llm:
        return "unknown"
    s = str(llm).strip().lower()
    s = re.sub(r"\([^)]*\)", "", s)
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    if s in OLLAMA_MODELS:
        return s
    for _key, full in OLLAMA_MODELS.items():
        if full.lower() == s:
            return _key
    first = s.split("_")[0]
    if first in OLLAMA_MODELS:
        return first
    for key in sorted(OLLAMA_MODELS.keys(), key=len, reverse=True):
        if s.startswith(key + "_") or s == key:
            return key
    for _key, full in OLLAMA_MODELS.items():
        full_norm = full.lower().replace(":", "_").replace(".", "_")
        if full_norm in s or s in full.lower().replace(":", ""):
            return _key
    return first if first else "unknown"
