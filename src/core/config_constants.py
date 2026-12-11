"""
프로젝트 전역 상수 정의 (매직 넘버 제거)

환경 변수(.env)에서 로드하거나 기본값을 사용합니다.
Type Hint와 Google 스타일 Docstring을 따릅니다.
"""

from typing import Tuple, List

# 환경 설정 로드
try:
    from env_config import (
        ollama_config,
        image_config,
    )
    
    # Ollama API 설정
    OLLAMA_URL: str = ollama_config.url
    OLLAMA_TIMEOUT: int = ollama_config.timeout
    OLLAMA_TEMPERATURE: float = ollama_config.temperature
    OLLAMA_NUM_PREDICT: int = ollama_config.num_predict
    
    # 이미지 필터링 상수
    MIN_IMAGE_SIZE: int = image_config.min_size
    MIN_TEXT_LENGTH: int = image_config.min_text_length
    MIN_EDGE_DENSITY: float = image_config.min_edge_density
    
    # 이미지 처리 상수
    MAX_IMAGE_SIZE: Tuple[int, int] = image_config.max_size
    MAX_BASE64_LENGTH: int = image_config.max_base64_length
    IMAGE_QUALITY_START: int = image_config.quality_start
    IMAGE_QUALITY_MIN: int = image_config.quality_min
    IMAGE_QUALITY_STEP: int = image_config.quality_step
    
    # 파일 처리 상수
    MAX_FILENAME_COUNTER: int = image_config.max_filename_counter
    
except ImportError:
    # 폴백: 하드코딩된 기본값
    # 이미지 필터링 상수
    MIN_IMAGE_SIZE: int = 200
    MIN_TEXT_LENGTH: int = 10
    MIN_EDGE_DENSITY: float = 0.01
    
    # 이미지 처리 상수
    MAX_IMAGE_SIZE: Tuple[int, int] = (2048, 2048)
    MAX_BASE64_LENGTH: int = 500000
    IMAGE_QUALITY_START: int = 85
    IMAGE_QUALITY_MIN: int = 30
    IMAGE_QUALITY_STEP: int = 10
    
    # 파일 처리 상수
    MAX_FILENAME_COUNTER: int = 100
    
    # Ollama API 설정
    OLLAMA_URL: str = "http://localhost:11434/api/generate"
    OLLAMA_TIMEOUT: int = 600
    OLLAMA_TEMPERATURE: float = 0.0
    OLLAMA_NUM_PREDICT: int = 2000

# 파일 확장자 (환경 변수와 무관한 상수)
IMAGE_EXTENSIONS: Tuple[str, ...] = ('.png', '.jpg', '.jpeg')
TEXT_EXTENSIONS: Tuple[str, ...] = ('.txt',)

# 분류 폴더명
CLASS_FOLDERS: List[str] = ['1_시스템개념도', '2_시스템구성도', '3_기타', 'filtered_out']
CONCEPT_FOLDER: str = '1_시스템개념도'
CONFIG_FOLDER: str = '2_시스템구성도'
# 3_기타: ConvNeXt 다이어그램 + LLM이 개념도/구성도로 확정하지 못한 경우
OTHER_FOLDER: str = '3_기타'
# filtered_out: 사전 필터 실패 또는 ConvNeXt 일반이미지 (classify_image_vlm)
FILTERED_FOLDER: str = 'filtered_out'
REASONING_FOLDER: str = 'reasoning'

