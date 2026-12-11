"""
이미지 분류 관련 헬퍼 함수들
process_folder_vision의 복잡도 감소를 위한 분리된 함수들
"""

import shutil
import time
from pathlib import Path
from typing import Dict, List, Tuple, Optional


def check_file_already_classified(
    image_path: Path,
    doc_classified_path: Path,
    class_folders: List[str]
) -> bool:
    """
    여러 분류 폴더에서 동일 파일(크기 기준) 존재 여부 확인
    
    Args:
        image_path: 확인할 이미지 경로
        doc_classified_path: 분류 폴더 루트 경로
        class_folders: 확인할 클래스 폴더명 리스트
        
    Returns:
        이미 분류된 파일이면 True
    """
    image_name = image_path.name
    stem = image_path.stem
    suffix = image_path.suffix
    
    try:
        image_size = image_path.stat().st_size
    except (OSError, FileNotFoundError):
        return False
    
    for class_folder in class_folders:
        class_folder_path = doc_classified_path / class_folder
        if not class_folder_path.exists():
            continue
        
        # 원본 파일명 확인
        if (class_folder_path / image_name).exists():
            try:
                if (class_folder_path / image_name).stat().st_size == image_size:
                    return True
            except (OSError, FileNotFoundError):
                pass
        
        # 변형 파일명 확인 (stem_1, stem_2 등)
        try:
            for existing_file in class_folder_path.glob(f"{stem}*{suffix}"):
                existing_stem = existing_file.stem
                if existing_stem == stem or existing_stem.startswith(f"{stem}_"):
                    try:
                        if existing_file.stat().st_size == image_size:
                            return True
                    except (OSError, FileNotFoundError):
                        pass
        except Exception:
            pass
    
    return False


def find_unique_image_path(
    target_folder: Path,
    image_name: str,
    max_counter: int = 100
) -> Optional[Path]:
    """
    중복되지 않는 이미지 파일 경로 찾기
    
    Args:
        target_folder: 저장할 폴더
        image_name: 원본 파일명
        max_counter: 최대 카운터 (초과 시 None)
        
    Returns:
        사용 가능한 경로 (None이면 최대 카운터 초과)
    """
    target_path = target_folder / image_name
    if not target_path.exists():
        return target_path
    
    stem = Path(image_name).stem
    suffix = Path(image_name).suffix
    
    for counter in range(1, max_counter + 1):
        new_path = target_folder / f"{stem}_{counter}{suffix}"
        if not new_path.exists():
            return new_path
    
    return None


def copy_image_with_deduplication(
    source_path: Path,
    target_folder: Path,
    doc_classified_path: Path,
    all_class_folders: List[str],
    max_counter: int = 100
) -> Tuple[bool, float, Optional[Path]]:
    """
    이미지를 대상 폴더에 복사 (중복 체크 포함)
    
    Args:
        source_path: 원본 이미지 경로
        target_folder: 대상 폴더 (예: classified_images/1_시스템개념도/)
        doc_classified_path: 문서별 분류 루트 (중복 체크용)
        all_class_folders: 모든 클래스 폴더명 (중복 체크용)
        max_counter: 최대 파일명 카운터
        
    Returns:
        (복사 성공 여부, 소요 시간, 복사된 파일 경로)
    """
    copy_start = time.time()
    
    try:
        image_size = source_path.stat().st_size
    except (OSError, FileNotFoundError):
        return False, 0.0, None
    
    # 모든 분류 폴더에서 동일 파일 존재 여부 확인
    for check_folder in all_class_folders:
        check_path = doc_classified_path / check_folder / source_path.name
        if check_path.exists():
            try:
                if check_path.stat().st_size == image_size:
                    # 이미 같은 파일이 존재
                    copy_time = time.time() - copy_start
                    return True, copy_time, check_path
            except (OSError, FileNotFoundError):
                pass
        
        # 변형 파일명도 확인
        try:
            stem = source_path.stem
            suffix = source_path.suffix
            folder_path = doc_classified_path / check_folder
            for existing_file in folder_path.glob(f"{stem}*{suffix}"):
                if existing_file.stat().st_size == image_size:
                    copy_time = time.time() - copy_start
                    return True, copy_time, existing_file
        except Exception:
            pass
    
    # 중복되지 않은 경로 찾기
    target_path = find_unique_image_path(target_folder, source_path.name, max_counter)
    if not target_path:
        copy_time = time.time() - copy_start
        return False, copy_time, None
    
    # 파일 복사
    try:
        shutil.copy2(source_path, target_path)
        copy_time = time.time() - copy_start
        return True, copy_time, target_path
    except (OSError, PermissionError) as e:
        print(f"  ⚠️ 파일 복사 실패 ({source_path.name}): {e}")
        copy_time = time.time() - copy_start
        return False, copy_time, None


def save_reasoning_file(
    image_path: Path,
    final_class: str,
    reasoning_folder: Path,
    diagram_result: Optional[Dict],
    llm_result: Optional[Dict]
) -> bool:
    """
    분류 근거(reasoning) 파일 저장
    
    Args:
        image_path: 원본 이미지 경로
        final_class: 최종 분류 결과
        reasoning_folder: reasoning 폴더 경로
        diagram_result: ConvNeXt 결과
        llm_result: Vision LLM 결과
        
    Returns:
        저장 성공 여부
    """
    if final_class not in ('1_시스템개념도', '2_시스템구성도'):
        return False
    
    if not llm_result:
        return False
    
    reasoning_folder.mkdir(exist_ok=True)
    reasoning_file = reasoning_folder / f"{image_path.stem}.txt"
    
    try:
        lines = [
            f"이미지: {image_path.name}",
            f"최종 분류 폴더: {final_class}",
        ]
        
        if diagram_result:
            lines.append(
                f"ConvNeXt: {diagram_result.get('predicted_class')} "
                f"(신뢰도 {diagram_result.get('confidence', 0):.4f})"
            )
        else:
            lines.append("ConvNeXt: 다이어그램 감지 실패 (모델 결과 없음)")
        
        lines.append(
            f"Vision LLM 분류: {llm_result.get('classification', 'Unknown')} "
            f"(신뢰도 {llm_result.get('confidence', 0):.3f})"
        )
        
        reasoning_body = (llm_result.get('reasoning') or '').strip()
        if not reasoning_body:
            reasoning_body = (llm_result.get('raw_response') or '').strip()
        if not reasoning_body:
            reasoning_body = "(모델 응답에서 근거 텍스트를 찾지 못했습니다.)"
        
        lines.extend([
            "",
            "=" * 60,
            "분류 근거 (Reasoning)",
            "=" * 60,
            "",
            reasoning_body
        ])
        
        if llm_result.get('key_indicators'):
            lines.extend([
                "",
                f"주요 키워드: {', '.join(llm_result['key_indicators'])}"
            ])
        
        with open(reasoning_file, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))
        
        return True
        
    except (OSError, PermissionError) as e:
        print(f"  ⚠️ Reasoning 파일 저장 실패: {e}")
        return False


def write_csv_timing_log(csv_writer, csv_file, timing_info: Dict) -> None:
    """
    CSV 타이밍 로그 기록 (에러 무시)
    
    Args:
        csv_writer: csv.DictWriter 객체
        csv_file: 파일 객체
        timing_info: 기록할 타이밍 정보
    """
    if not csv_writer:
        return
    
    try:
        csv_writer.writerow(timing_info)
        if csv_file:
            csv_file.flush()
    except Exception as e:
        print(f"  ⚠️ CSV 기록 실패: {e}")
