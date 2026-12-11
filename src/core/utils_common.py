"""
공통 유틸리티 함수 모음 (중복 제거)

Type Hint와 Google 스타일 Docstring을 사용합니다.
로깅을 위한 logger를 포함합니다.
"""

import os
import re
from pathlib import Path
from typing import List, Optional

# 로깅 설정
try:
    from logging_config import setup_logger
    logger = setup_logger(__name__)
except ImportError:
    import logging
    logger = logging.getLogger(__name__)


def list_images(folder: str) -> List[str]:
    """폴더 내 이미지 파일 경로 리스트를 반환합니다 (정렬됨).
    
    Args:
        folder: 검색할 폴더 경로
        
    Returns:
        정렬된 이미지 파일 경로 리스트
        
    Example:
        >>> images = list_images('/path/to/images')
        >>> print(images[0])
        '/path/to/images/image_001.jpg'
    """
    if not os.path.exists(folder):
        logger.warning(f"폴더가 존재하지 않습니다: {folder}")
        return []
    
    try:
        return sorted(
            os.path.join(folder, f)
            for f in os.listdir(folder)
            if f.lower().endswith(('.png', '.jpg', '.jpeg'))
        )
    except (OSError, PermissionError) as e:
        logger.error(f"이미지 목록 조회 실패 ({folder}): {e}")
        return []


def list_texts(folder: str) -> List[str]:
    """폴더 내 텍스트 파일 경로 리스트를 반환합니다 (정렬됨).
    
    Args:
        folder: 검색할 폴더 경로
        
    Returns:
        정렬된 텍스트 파일 경로 리스트
    """
    if not os.path.exists(folder):
        logger.warning(f"폴더가 존재하지 않습니다: {folder}")
        return []
    
    try:
        return sorted(
            os.path.join(folder, f)
            for f in os.listdir(folder)
            if f.lower().endswith('.txt')
        )
    except (OSError, PermissionError) as e:
        logger.error(f"텍스트 목록 조회 실패 ({folder}): {e}")
        return []


def unique_doc_filename_stem(doc_name: str, image_stem: str) -> str:
    """문서 stem과 이미지 파일 stem을 이어 붙일 때 동일 접두 중복을 제거한다.

    PDF 추출기가 ``{pdf_stem}_89_2.png`` 형태로 저장하면 ``doc_name``과 앞부분이 같아
    ``{doc}_{doc}_89_2`` 처럼 길이가 두 배로 늘어나는 것을 막는다.

    Args:
        doc_name: PDF 파일명에서 확장자를 뺀 값(문서 식별자).
        image_stem: 이미지 파일명에서 확장자를 뺀 값.

    Returns:
        ADR/PRD/TestPlan 등 산출물 파일명에 쓸 stem (확장자·LLM 접미어 제외).

    Example:
        >>> unique_doc_filename_stem("report", "report_1_1")
        'report_1_1'
        >>> unique_doc_filename_stem("a", "b")
        'a_b'
    """
    dn = (doc_name or "").strip()
    ins = (image_stem or "").strip()
    if not dn:
        return ins or "unknown"
    if not ins:
        return dn or "unknown"
    if ins == dn:
        return dn
    if ins.startswith(dn + "_"):
        return ins
    return f"{dn}_{ins}"


def sanitize_filename(text: str) -> str:
    """파일명으로 사용 가능하게 문자열을 정규화합니다.
    
    괄호 내용을 제거하고, 특수문자를 언더스코어로 교체합니다.
    
    Args:
        text: 원본 문자열
        
    Returns:
        정규화된 파일명 (빈 문자열이면 'unknown' 반환)
        
    Example:
        >>> sanitize_filename("Test (2024).pdf")
        'Test.pdf'
        >>> sanitize_filename("My/File:Name")
        'My_File_Name'
    """
    if not text:
        return "unknown"
    
    # 괄호 내용 제거
    text = re.sub(r'\([^)]*\)', '', text)
    # 특수문자를 언더스코어로 교체
    text = re.sub(r'[^\w\-_\.]', '_', text)
    # 연속된 언더스코어 제거
    text = re.sub(r'_+', '_', text)
    # 앞뒤 언더스코어 제거
    text = text.strip('_')
    
    return text if text else "unknown"


def sanitize_model_name_for_path(model_name: str) -> str:
    """Ollama 모델명을 폴더명으로 사용 가능하게 정규화합니다.
    
    콜론(:)을 하이픈(-)으로, 경로 구분자를 언더스코어로 변경합니다.
    
    Args:
        model_name: Ollama 모델명 (예: 'ministral-3:14b')
        
    Returns:
        폴더명으로 사용 가능한 문자열 (예: 'ministral-3-14b')
        
    Example:
        >>> sanitize_model_name_for_path("ministral-3:14b")
        'ministral-3-14b'
    """
    s = (model_name or "unknown").strip()
    
    # 경로 구분자 및 특수문자 제거
    for c in '\\/:*?"<>|':
        s = s.replace(c, "_")
    
    # 콜론은 하이픈으로 (버전 표시용)
    s = s.replace(":", "-")
    
    return s or "unknown"


def write_text_file(path: str, content: str, encoding: str = 'utf-8') -> bool:
    """텍스트 파일을 작성합니다 (디렉토리 자동 생성).
    
    Args:
        path: 파일 경로
        content: 파일 내용
        encoding: 인코딩 방식 (기본: utf-8)
        
    Returns:
        성공 여부
        
    Raises:
        OSError: 파일 작성 실패 시
    """
    try:
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(file_path, 'w', encoding=encoding) as f:
            f.write(content)
        
        logger.debug(f"파일 작성 완료: {path}")
        return True
        
    except (OSError, PermissionError) as e:
        logger.error(f"파일 작성 실패 ({path}): {e}")
        return False


def read_text_file(path: str, encoding: str = 'utf-8', default: str = "") -> str:
    """텍스트 파일을 읽습니다 (에러 시 기본값 반환).
    
    Args:
        path: 파일 경로
        encoding: 인코딩 방식 (기본: utf-8)
        default: 에러 시 반환할 기본값
        
    Returns:
        파일 내용 또는 기본값
    """
    try:
        with open(path, 'r', encoding=encoding) as f:
            return f.read()
    except FileNotFoundError:
        logger.warning(f"파일을 찾을 수 없습니다: {path}")
        return default
    except (OSError, UnicodeDecodeError) as e:
        logger.error(f"파일 읽기 실패 ({path}): {e}")
        return default


def get_file_size_safe(path: Path) -> int:
    """파일 크기를 안전하게 반환합니다 (에러 시 0).
    
    Args:
        path: 파일 경로 (Path 객체)
        
    Returns:
        파일 크기 (바이트) 또는 0
    """
    try:
        return path.stat().st_size
    except (OSError, FileNotFoundError):
        return 0


def find_unique_filepath(target_path: Path, max_counter: int = 100) -> Optional[Path]:
    """중복되지 않는 파일 경로를 찾습니다 (카운터 추가).
    
    파일이 이미 존재하면 '_1', '_2' 등을 추가하여 고유한 경로를 찾습니다.
    
    Args:
        target_path: 대상 파일 경로
        max_counter: 최대 시도 횟수 (기본: 100)
        
    Returns:
        사용 가능한 경로, 최대 카운터 초과 시 None
        
    Example:
        >>> path = Path('output/file.txt')
        >>> unique = find_unique_filepath(path)
        >>> print(unique)
        Path('output/file_1.txt')
    """
    if not target_path.exists():
        return target_path
    
    stem = target_path.stem
    suffix = target_path.suffix
    parent = target_path.parent
    
    for counter in range(1, max_counter + 1):
        new_path = parent / f"{stem}_{counter}{suffix}"
        if not new_path.exists():
            return new_path
    
    logger.warning(f"최대 카운터 초과 ({max_counter}): {target_path}")
    return None


def is_same_file_by_size(path1: Path, path2: Path) -> bool:
    """두 파일이 동일한지 크기로 빠르게 판단합니다.
    
    완벽한 비교는 아니지만, 중복 체크에 충분히 유용합니다.
    
    Args:
        path1: 첫 번째 파일 경로
        path2: 두 번째 파일 경로
        
    Returns:
        크기가 같으면 True
    """
    try:
        return path1.stat().st_size == path2.stat().st_size
    except (OSError, FileNotFoundError):
        return False


def ensure_dir(path: str) -> bool:
    """디렉토리 존재를 보장합니다 (없으면 생성).
    
    Args:
        path: 디렉토리 경로
        
    Returns:
        성공 여부
    """
    try:
        os.makedirs(path, exist_ok=True)
        return True
    except (OSError, PermissionError) as e:
        logger.error(f"디렉토리 생성 실패 ({path}): {e}")
        return False

