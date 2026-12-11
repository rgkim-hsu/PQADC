"""
프로젝트 전역 로깅 설정

Google 스타일 Docstring을 사용합니다.
로그 레벨, 포맷, 핸들러를 통합 관리합니다.
"""

import logging
import sys
from pathlib import Path
from typing import Optional
from datetime import datetime


def setup_logger(
    name: str,
    log_file: Optional[str] = None,
    level: int = logging.INFO,
    console_output: bool = True
) -> logging.Logger:
    """로거 인스턴스를 생성하고 설정합니다.
    
    Args:
        name: 로거 이름 (일반적으로 __name__ 사용)
        log_file: 로그 파일 경로 (None이면 파일 로깅 비활성화)
        level: 로그 레벨 (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        console_output: 콘솔 출력 여부
        
    Returns:
        설정된 Logger 인스턴스
        
    Example:
        >>> logger = setup_logger(__name__, 'app.log')
        >>> logger.info('Application started')
    """
    logger = logging.getLogger(name)
    logger.setLevel(level)
    
    # 기존 핸들러 제거 (중복 방지)
    if logger.hasHandlers():
        logger.handlers.clear()
    
    # 포맷 설정
    formatter = logging.Formatter(
        fmt='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # 콘솔 핸들러
    if console_output:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(level)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
    
    # 파일 핸들러
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    
    return logger


def get_logger(name: str) -> logging.Logger:
    """기존 로거를 가져오거나 새로 생성합니다.
    
    Args:
        name: 로거 이름
        
    Returns:
        Logger 인스턴스
    """
    logger = logging.getLogger(name)
    if not logger.hasHandlers():
        # 기본 설정으로 로거 생성
        return setup_logger(name)
    return logger


def set_log_level(logger: logging.Logger, level: int) -> None:
    """로거의 로그 레벨을 변경합니다.
    
    Args:
        logger: Logger 인스턴스
        level: 새로운 로그 레벨
    """
    logger.setLevel(level)
    for handler in logger.handlers:
        handler.setLevel(level)


# 프로젝트 루트 로거 (기본값)
_default_log_dir = Path(__file__).resolve().parents[2] / "3_RESULT" / "logs"
_default_log_file = _default_log_dir / f"app_{datetime.now().strftime('%Y%m%d')}.log"

# 모듈 레벨 기본 로거
default_logger = setup_logger(
    'bot_review',
    str(_default_log_file),
    level=logging.INFO
)


# 편의 함수들
def debug(msg: str, *args, **kwargs) -> None:
    """Debug 레벨 로그"""
    default_logger.debug(msg, *args, **kwargs)


def info(msg: str, *args, **kwargs) -> None:
    """Info 레벨 로그"""
    default_logger.info(msg, *args, **kwargs)


def warning(msg: str, *args, **kwargs) -> None:
    """Warning 레벨 로그"""
    default_logger.warning(msg, *args, **kwargs)


def error(msg: str, *args, **kwargs) -> None:
    """Error 레벨 로그"""
    default_logger.error(msg, *args, **kwargs)


def critical(msg: str, *args, **kwargs) -> None:
    """Critical 레벨 로그"""
    default_logger.critical(msg, *args, **kwargs)


def exception(msg: str, *args, **kwargs) -> None:
    """Exception 로그 (스택 트레이스 포함)"""
    default_logger.exception(msg, *args, **kwargs)
