"""
표(테이블) 이미지 감지 모듈 (v2.3)

OpenCV 기반 격자/직선 패턴 분석으로 표 유사도 점수를 계산합니다.
classify_image_vlm에서는 ConvNeXt가 "다이어그램"으로 본 이미지에 대해
이 점수만으로 LLM을 건너뛰지 않습니다(박스·화살표 다이어그램이 표로 오탐되기 쉬움).
점수는 LLM 결과 메타데이터(table_score, table_reason)로만 전달됩니다.
"""

import cv2
import numpy as np
from PIL import Image
from typing import Tuple, Optional
from pathlib import Path


def is_likely_table(
    image_path: str,
    table_threshold_high: float = 0.7,
    table_threshold_low: float = 0.3
) -> Tuple[bool, float, str]:
    """
    이미지가 표(테이블)인지 감지합니다.
    
    수평/수직 직선의 밀도, 교차점 패턴, 격자 구조 등을 분석하여
    표일 가능성을 0~1 사이의 점수로 반환합니다.
    
    Args:
        image_path: 이미지 파일 경로
        table_threshold_high: 이 값 이상이면 확실한 표로 판정 (기본: 0.7)
        table_threshold_low: 이 값 미만이면 표가 아님 (기본: 0.3)
    
    Returns:
        (is_table, score, reason): 표 여부, 점수(0~1), 판정 이유
        - is_table: True면 표로 확정 (LLM 호출 불필요)
        - score: 표일 확률 (높을수록 표에 가까움)
        - reason: 판정 근거 설명
    
    판정 기준:
        - score >= table_threshold_high: 확실한 표 (True)
        - table_threshold_low < score < table_threshold_high: 애매함 (False, LLM 판단)
        - score <= table_threshold_low: 표 아님 (False)
    """
    try:
        # 이미지 로드
        pil_image = Image.open(image_path).convert('RGB')
        opencv_image = np.array(pil_image)
        gray = cv2.cvtColor(opencv_image, cv2.COLOR_RGB2GRAY)
        
        height, width = gray.shape
        
        # 1. 이진화 (적응형)
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV, 15, 10
        )
        
        # 2. 수평/수직 구조 강조 (모폴로지)
        # 수평선 감지
        horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (width // 30, 1))
        horizontal_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, horizontal_kernel, iterations=2)
        
        # 수직선 감지
        vertical_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, height // 30))
        vertical_lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN, vertical_kernel, iterations=2)
        
        # 3. Hough Line Transform (보조)
        edges = cv2.Canny(gray, 50, 150, apertureSize=3)
        lines = cv2.HoughLinesP(
            edges, 1, np.pi / 180, threshold=100,
            minLineLength=min(width, height) // 10,
            maxLineGap=20
        )
        
        # 4. 직선 분류 및 점수 계산
        h_lines_count = 0
        v_lines_count = 0
        
        if lines is not None:
            for line in lines:
                x1, y1, x2, y2 = line[0]
                angle = abs(np.arctan2(y2 - y1, x2 - x1) * 180 / np.pi)
                
                # 수평선 (0도 또는 180도 근처)
                if angle < 10 or angle > 170:
                    h_lines_count += 1
                # 수직선 (90도 근처)
                elif 80 < angle < 100:
                    v_lines_count += 1
        
        # 5. 모폴로지 결과로도 선 밀도 계산
        h_line_density = np.sum(horizontal_lines > 0) / horizontal_lines.size
        v_line_density = np.sum(vertical_lines > 0) / vertical_lines.size
        
        # 6. 교차점 감지 (격자 패턴)
        grid_points = cv2.bitwise_and(horizontal_lines, vertical_lines)
        grid_density = np.sum(grid_points > 0) / grid_points.size
        
        # 7. 표 점수 계산 (0~1)
        # 가중치: Hough 직선 개수, 선 밀도, 격자 밀도
        score_components = {
            'h_lines': min(h_lines_count / 10, 1.0) * 0.25,  # 수평선 많을수록
            'v_lines': min(v_lines_count / 10, 1.0) * 0.25,  # 수직선 많을수록
            'h_density': min(h_line_density * 100, 1.0) * 0.2,  # 수평선 밀도
            'v_density': min(v_line_density * 100, 1.0) * 0.2,  # 수직선 밀도
            'grid': min(grid_density * 500, 1.0) * 0.1  # 격자 교차점
        }
        
        table_score = sum(score_components.values())
        
        # 8. 판정
        if table_score >= table_threshold_high:
            is_table = True
            reason = (
                f"확실한 표 감지 (점수: {table_score:.3f})\n"
                f"  - 수평선: {h_lines_count}개 (밀도 {h_line_density:.4f})\n"
                f"  - 수직선: {v_lines_count}개 (밀도 {v_line_density:.4f})\n"
                f"  - 격자 밀도: {grid_density:.4f}"
            )
        elif table_score >= table_threshold_low:
            is_table = False  # 애매함 → LLM 판단
            reason = (
                f"표 가능성 중간 (점수: {table_score:.3f}, LLM 판단 필요)\n"
                f"  - 수평선: {h_lines_count}개, 수직선: {v_lines_count}개"
            )
        else:
            is_table = False
            reason = (
                f"표 아님 (점수: {table_score:.3f})\n"
                f"  - 수평선: {h_lines_count}개, 수직선: {v_lines_count}개"
            )
        
        return is_table, table_score, reason
        
    except Exception as e:
        # 에러 발생 시 안전하게 통과 (표가 아닌 것으로 간주)
        return False, 0.0, f"표 감지 실패: {e}"


def detect_table_with_ocr(
    image_path: str,
    min_aligned_words: int = 10
) -> Tuple[bool, float, str]:
    """
    OCR 기반 표 감지 (보조 기능)
    
    단어 박스의 정렬 패턴을 분석하여 표 여부를 판단합니다.
    pytesseract가 설치되어 있어야 사용 가능합니다.
    
    Args:
        image_path: 이미지 파일 경로
        min_aligned_words: 최소 정렬된 단어 수 (기본: 10)
    
    Returns:
        (is_table, score, reason): 표 여부, 점수, 이유
    
    Note:
        현재는 구현되어 있지 않으며, 필요 시 추가 가능합니다.
        pytesseract.image_to_data()로 단어 박스를 얻어 분석합니다.
    """
    # TODO: OCR 기반 정렬 분석 구현 (선택 사항)
    return False, 0.0, "OCR 표 감지 미구현"


def test_table_detector(image_path: str):
    """
    표 감지 테스트 함수
    
    단일 이미지에 대해 표 감지를 수행하고 결과를 출력합니다.
    
    Args:
        image_path: 테스트할 이미지 경로
    """
    print(f"\n{'='*60}")
    print(f"표 감지 테스트: {Path(image_path).name}")
    print(f"{'='*60}")
    
    is_table, score, reason = is_likely_table(image_path)
    
    print(f"\n결과: {'✅ 표' if is_table else '❌ 표 아님'}")
    print(f"점수: {score:.3f}")
    print(f"\n{reason}")
    print(f"\n{'='*60}")


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        # 커맨드라인에서 이미지 경로를 받아 테스트
        test_table_detector(sys.argv[1])
    else:
        print("사용법: python table_detector.py <image_path>")
        print("예시: python table_detector.py test_table.png")
