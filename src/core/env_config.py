"""
환경 변수 로더 및 설정 관리

.env 파일 또는 환경 변수에서 설정을 로드합니다.
타입 안정성과 기본값을 제공합니다.
"""

import os
from pathlib import Path
from typing import Optional, Union
from dataclasses import dataclass, field


# .env 파일 로드 (python-dotenv가 설치된 경우)
try:
    from dotenv import load_dotenv
    # 저장소 루트(Bot@re-view)의 .env — core/ 기준 parents[2]
    _env_file = Path(__file__).resolve().parents[2] / '.env'
    if _env_file.exists():
        load_dotenv(_env_file)
        ENV_LOADED = True
    else:
        ENV_LOADED = False
except ImportError:
    ENV_LOADED = False


def get_env(key: str, default: str = '', cast_type: type = str) -> Union[str, int, float, bool]:
    """환경 변수를 가져와 지정된 타입으로 변환합니다.
    
    Args:
        key: 환경 변수 키
        default: 기본값
        cast_type: 변환할 타입 (str, int, float, bool)
        
    Returns:
        변환된 값 또는 기본값
        
    Example:
        >>> timeout = get_env('OLLAMA_TIMEOUT', '600', int)
        >>> 600
    """
    value = os.getenv(key, default)
    
    if cast_type == bool:
        return value.lower() in ('true', '1', 'yes', 'on')
    
    try:
        return cast_type(value)
    except (ValueError, TypeError):
        return cast_type(default) if default else cast_type()


@dataclass
class OllamaConfig:
    """Ollama API 설정"""
    url: str = get_env('OLLAMA_URL', 'http://localhost:11434/api/generate')
    timeout: int = get_env('OLLAMA_TIMEOUT', '600', int)
    temperature: float = get_env('OLLAMA_TEMPERATURE', '0.0', float)
    num_predict: int = get_env('OLLAMA_NUM_PREDICT', '2000', int)
    default_model: str = get_env('DEFAULT_LLM_MODEL', 'ministral')


@dataclass
class ImageProcessingConfig:
    """이미지 처리 설정"""
    min_size: int = get_env('MIN_IMAGE_SIZE', '200', int)
    min_text_length: int = get_env('MIN_TEXT_LENGTH', '10', int)
    min_edge_density: float = get_env('MIN_EDGE_DENSITY', '0.01', float)
    
    max_width: int = get_env('MAX_IMAGE_WIDTH', '2048', int)
    max_height: int = get_env('MAX_IMAGE_HEIGHT', '2048', int)
    max_base64_length: int = get_env('MAX_BASE64_LENGTH', '500000', int)
    
    quality_start: int = get_env('IMAGE_QUALITY_START', '85', int)
    quality_min: int = get_env('IMAGE_QUALITY_MIN', '30', int)
    quality_step: int = get_env('IMAGE_QUALITY_STEP', '10', int)
    
    max_filename_counter: int = get_env('MAX_FILENAME_COUNTER', '100', int)
    
    @property
    def max_size(self) -> tuple:
        """최대 이미지 크기 (width, height)"""
        return (self.max_width, self.max_height)


@dataclass
class PathConfig:
    """디렉토리 경로 설정 (저장소 루트 = core 기준 상위 2단계)"""
    _repo_root: Path = field(default_factory=lambda: Path(__file__).resolve().parents[2])
    
    data_dir: str = get_env('DATA_DIR', '1_DATA')
    code_dir: str = get_env('CODE_DIR', '2_CODE')
    result_dir: str = get_env('RESULT_DIR', '3_RESULT')
    models_dir: str = get_env('MODELS_DIR', '4_MODELS')
    db_dir: str = get_env('DB_DIR', '5_DB')
    
    output_root: str = get_env('OUTPUT_ROOT', '3_RESULT/batch_results')
    logs_dir: str = get_env('LOGS_DIR', '3_RESULT/logs')
    
    def get_absolute_path(self, relative_path: str) -> Path:
        """상대 경로를 절대 경로로 변환
        
        Args:
            relative_path: 프로젝트 루트 기준 상대 경로
            
        Returns:
            절대 경로
        """
        return self._repo_root / relative_path
    
    @property
    def repo_root(self) -> Path:
        """프로젝트 루트 디렉토리"""
        return self._repo_root
    
    @property
    def output_root_path(self) -> Path:
        """출력 루트 절대 경로"""
        return self.get_absolute_path(self.output_root)
    
    @property
    def logs_path(self) -> Path:
        """로그 디렉토리 절대 경로"""
        return self.get_absolute_path(self.logs_dir)


@dataclass
class ModelConfig:
    """모델 파일 경로 설정"""
    convnext_path: str = get_env('CONVNEXT_MODEL_PATH', '4_MODELS/convnext_best.pth')
    resnet_path: str = get_env('RESNET_MODEL_PATH', '4_MODELS/resnet50_classification_model.pth')


@dataclass
class ChromaConfig:
    """Chroma DB 설정"""
    db_path: str = get_env('CHROMA_DB_PATH', '5_DB/chroma_db_hf')
    embedding_model: str = get_env(
        'EMBEDDING_MODEL', 'dragonkue/snowflake-arctic-embed-l-v2.0-ko'
    )
    embedding_device: str = get_env('EMBEDDING_DEVICE', 'cpu')


@dataclass
class LoggingConfig:
    """로깅 설정"""
    level: str = get_env('LOG_LEVEL', 'INFO')
    format: str = get_env('LOG_FORMAT', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    date_format: str = get_env('LOG_DATE_FORMAT', '%Y-%m-%d %H:%M:%S')
    file_enabled: bool = get_env('LOG_FILE_ENABLED', 'true', bool)
    console_enabled: bool = get_env('LOG_CONSOLE_ENABLED', 'true', bool)


@dataclass
class GPUConfig:
    """GPU 설정"""
    device: str = get_env('CUDA_DEVICE', 'cuda')
    batch_size: int = get_env('BATCH_SIZE', '32', int)
    num_workers: int = get_env('NUM_WORKERS', '4', int)


# 전역 설정 인스턴스
ollama_config = OllamaConfig()
image_config = ImageProcessingConfig()
path_config = PathConfig()
model_config = ModelConfig()
chroma_config = ChromaConfig()
logging_config = LoggingConfig()
gpu_config = GPUConfig()


def print_config() -> None:
    """현재 설정 정보를 출력합니다 (디버깅용)"""
    print("=" * 60)
    print("환경 설정 정보")
    print("=" * 60)
    print(f"ENV 파일 로드: {'✅' if ENV_LOADED else '❌ (기본값 사용)'}")
    print(f"\n[Ollama]")
    print(f"  URL: {ollama_config.url}")
    print(f"  Timeout: {ollama_config.timeout}s")
    print(f"  Temperature: {ollama_config.temperature}")
    print(f"\n[이미지 처리]")
    print(f"  최소 크기: {image_config.min_size}x{image_config.min_size}")
    print(f"  최대 크기: {image_config.max_size}")
    print(f"\n[경로]")
    print(f"  프로젝트 루트: {path_config.repo_root}")
    print(f"  출력 경로: {path_config.output_root_path}")
    print(f"\n[로깅]")
    print(f"  레벨: {logging_config.level}")
    print(f"  파일: {'활성화' if logging_config.file_enabled else '비활성화'}")
    print("=" * 60)


if __name__ == '__main__':
    print_config()
