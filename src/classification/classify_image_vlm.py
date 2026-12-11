"""
Vision LLM 기반 다이어그램 분류 (classify_image_vlm)
2단계 순서: 다이어그램 감지 → Vision LLM 직접 분류 (OCR 단계 제거)

코드 개선 사항:
- 매직 넘버 제거 (config_constants 사용)
- 유틸리티 함수 통합 (utils_common 사용)
- 타입 힌트 추가
"""

import os
import sys
import json
import base64
import io
import shutil
import requests
import torch
import numpy as np
import cv2
import time
import csv
import re
from typing import Optional, Dict, List, Tuple
from PIL import Image
import torchvision.transforms as transforms
from pathlib import Path
from datetime import datetime
from tqdm import tqdm

# 프로젝트 공통 모듈 import (2_CODE 루트 + core)
_CODE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_CODE_ROOT))
sys.path.insert(0, str(_CODE_ROOT / "core"))
try:
    from config_constants import (
        MIN_IMAGE_SIZE, MIN_TEXT_LENGTH, MIN_EDGE_DENSITY,
        MAX_IMAGE_SIZE, MAX_BASE64_LENGTH,
        IMAGE_QUALITY_START, IMAGE_QUALITY_MIN, IMAGE_QUALITY_STEP,
        CLASS_FOLDERS, IMAGE_EXTENSIONS,
        OLLAMA_URL, OLLAMA_TIMEOUT, OLLAMA_TEMPERATURE, OLLAMA_NUM_PREDICT,
    )
    from utils_common import sanitize_model_name_for_path
except ImportError:
    # 폴백: 상수를 여기서 정의
    MIN_IMAGE_SIZE = 200
    MIN_TEXT_LENGTH = 10
    MIN_EDGE_DENSITY = 0.01
    MAX_IMAGE_SIZE = (2048, 2048)
    MAX_BASE64_LENGTH = 500000
    IMAGE_QUALITY_START = 85
    IMAGE_QUALITY_MIN = 30
    IMAGE_QUALITY_STEP = 10
    CLASS_FOLDERS = ['1_시스템개념도', '2_시스템구성도', '3_기타', 'filtered_out']
    IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg')
    OLLAMA_URL = "http://localhost:11434/api/generate"
    OLLAMA_TIMEOUT = 600
    OLLAMA_TEMPERATURE = 0
    OLLAMA_NUM_PREDICT = 2000
    
    def sanitize_model_name_for_path(model_name: str) -> str:
        s = (model_name or "unknown").strip()
        for c in '\\/:*?"<>|':
            s = s.replace(c, "_")
        s = s.replace(":", "-")
        return s or "unknown"

# Windows PowerShell 콘솔 UTF-8 설정 (유니코드 출력 지원)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    # Python < 3.7은 reconfigure 미지원
    pass
except Exception as e:
    print(f"Warning: stdout encoding setup failed: {e}")

try:
    import pytesseract
except ImportError:
    pytesseract = None

# 로컬 모듈 import (classification/common 및 헬퍼)
common_path = Path(__file__).parent / 'common'
sys.path.insert(0, str(common_path))
sys.path.insert(0, str(Path(__file__).parent))

try:
    from convnext_diagram_classifier import ConvNeXtDiagramClassifier
    print("✅ ConvNeXt 모듈이 성공적으로 로드되었습니다.")
except ImportError as e:
    print(f"❌ 모듈 로드 실패: {e}")
    print("필요한 파일들이 common 폴더에 있는지 확인해주세요.")
    exit(1)

# 분류 헬퍼 함수 import
try:
    from classify_helpers import (
        check_file_already_classified,
        find_unique_image_path,
        copy_image_with_deduplication,
        save_reasoning_file,
        write_csv_timing_log
    )
    HELPERS_AVAILABLE = True
except ImportError:
    print("⚠️ classify_helpers 모듈을 찾을 수 없습니다. 기본 로직을 사용합니다.")
    HELPERS_AVAILABLE = False

def load_convnext_model():
    """ConvNeXt 모델 로드"""
    try:
        repo_root = Path(__file__).resolve().parents[2]
        model_path = str(repo_root / "4_MODELS" / "convnext_best.pth")
        if not os.path.exists(model_path):
            print(f"❌ 모델 파일을 찾을 수 없습니다: {model_path}")
            return None
        
        device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        print(f"🔧 사용 중인 디바이스: {device}")
        
        classifier = ConvNeXtDiagramClassifier(num_classes=2, device=device)
        classifier.build_model(pretrained=False, freeze_backbone=False)
        
        checkpoint = torch.load(model_path, map_location=device)
        classifier.model.load_state_dict(checkpoint['model_state_dict'])
        
        print("✅ ConvNeXt 모델 로드 완료")
        return classifier
    except Exception as e:
        print(f"❌ ConvNeXt 모델 로드 실패: {e}")
        return None

def is_diagram_image(image_path: str) -> Tuple[bool, str]:
    """
    이미지가 다이어그램(그림 또는 텍스트 기반)인지 필터링하는 함수.
    1. MIN_IMAGE_SIZE 이하의 작은 이미지 제외
    2. 텍스트가 거의 없는 이미지 제외 (선택적)
    3. 엣지(선) 밀도가 낮은 이미지 제외
    
    Args:
        image_path: 검사할 이미지 파일 경로
        
    Returns:
        (유효 여부, 필터링 사유)
    """
    try:
        with Image.open(image_path) as pil_image:
            pil_image_converted = pil_image.convert('RGB')
            
            # 1. 크기 필터링
            if pil_image_converted.width < MIN_IMAGE_SIZE or pil_image_converted.height < MIN_IMAGE_SIZE:
                return False, "크기 기준 미달"

            # 2. 텍스트 필터링 (pytesseract 사용 가능할 때만)
            if pytesseract is not None:
                try:
                    text = pytesseract.image_to_string(pil_image)
                    if len(text.strip()) < MIN_TEXT_LENGTH:
                        return False, "텍스트 부족"
                except pytesseract.TesseractError:
                    # Tesseract 실행 실패는 통과 (텍스트 필터링만 건너뜀)
                    pass
            
            # 3. 엣지 밀도 필터링
            opencv_image = np.array(pil_image_converted)
            gray_image = cv2.cvtColor(opencv_image, cv2.COLOR_RGB2GRAY)
            edges = cv2.Canny(gray_image, 100, 200)
            edge_density = np.sum(edges > 0) / edges.size
            
            if edge_density < MIN_EDGE_DENSITY:
                return False, "엣지 밀도 부족"
            
            return True, "유효한 다이어그램"

    except (IOError, OSError) as e:
        # 파일 손상, 접근 불가 등
        print(f"이미지 필터링 중 오류 발생 ({image_path}): {e}")
        return False, "파일 오류로 필터링"


def predict_diagram_type(convnext_model, image_path, confidence_threshold=None):
    """
    다이어그램 여부 분류 (순수 ConvNeXt 예측, 임계값 미적용)
    
    Args:
        convnext_model: ConvNeXt 모델 인스턴스
        image_path: 이미지 파일 경로
        confidence_threshold: (사용 안 함, 하위 호환성 유지)
    
    Returns:
        dict: {
            'predicted_class': '다이어그램' 또는 '일반이미지',
            'confidence': 신뢰도,
            'probabilities': 각 클래스별 확률
        }
    """
    try:
        image = Image.open(image_path).convert('RGB')
        
        transform = transforms.Compose([
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        ])
        
        image_tensor = transform(image).unsqueeze(0)
        device = next(convnext_model.model.parameters()).device
        image_tensor = image_tensor.to(device)
        
        convnext_model.model.eval()
        with torch.no_grad():
            output = convnext_model.model(image_tensor)
            probabilities = torch.softmax(output, dim=1)
            predicted_class = torch.argmax(output, dim=1).item()
            confidence = probabilities[0][predicted_class].item()
        
        class_names = ['다이어그램', '일반이미지']
        
        result = {
            'predicted_class': class_names[predicted_class],
            'confidence': confidence,
            'probabilities': {
                '다이어그램': probabilities[0][0].item(),
                '일반이미지': probabilities[0][1].item()
            }
        }
        
        return result
    except Exception as e:
        print(f"❌ 다이어그램 분류 실패: {e}")
        return None

def prepare_image_for_vision_llm(image_path: str) -> Optional[str]:
    """
    Vision LLM을 위한 이미지 준비 (리사이즈 및 base64 인코딩)
    
    Args:
        image_path: 원본 이미지 경로
        
    Returns:
        base64 인코딩된 이미지 문자열 (실패 시 None)
    """
    try:
        with Image.open(image_path) as img:
            # 이미지가 너무 크면 리사이즈
            if img.size[0] > MAX_IMAGE_SIZE[0] or img.size[1] > MAX_IMAGE_SIZE[1]:
                img.thumbnail(MAX_IMAGE_SIZE, Image.Resampling.LANCZOS)
            
            # 점진적 품질 감소로 크기 제한 맞추기
            quality = IMAGE_QUALITY_START
            while quality >= IMAGE_QUALITY_MIN:
                output = io.BytesIO()
                img.save(output, format='JPEG', quality=quality, optimize=True)
                image_data = output.getvalue()
                image_base64 = base64.b64encode(image_data).decode('utf-8')
                
                if len(image_base64) <= MAX_BASE64_LENGTH:
                    return image_base64
                
                quality -= IMAGE_QUALITY_STEP
            
            # 최소 품질로도 너무 크면 그대로 반환
            return image_base64
            
    except (IOError, OSError) as e:
        print(f"❌ 이미지 준비 실패 ({image_path}): {e}")
        return None

def classify_with_vision_llm(image_path, model_name="ministral-3:14b"):
    """Vision LLM으로 이미지를 직접 분류"""
    try:
        # 이미지 준비
        image_base64 = prepare_image_for_vision_llm(image_path)
        if not image_base64:
            return None
        
        # Vision LLM 분류 프롬프트
        classification_prompt = """당신은 시스템 아키텍처 전문가입니다. 주어진 이미지를 직접 분석하여 다음 중 하나로 분류해주세요.

## 핵심 구분 포인트

| 구분 | 시스템 개념도 (Conceptual Diagram) | 시스템 구성도 (Configuration Diagram) |
|------|-----------------------------------|--------------------------------------|
| 관점 | What (무엇을 하는가?) | How (어떻게 구현하는가?) |
| 상세 수준 | 추상적, 단순함 (High-level) | 구체적, 상세함 (Low-level) |
| 포함 정보 | 핵심 기능, 데이터 흐름, 사용자 | 물리적/논리적 서버, DB, S/W 모듈, 네트워크 |
| 주요 대상 | 기획자, 경영진, 고객 (비전문가) | 개발자, 엔지니어, 관리자 (전문가) |
| 목적 | 시스템의 이해 및 공감대 형성 | 시스템의 개발, 구축 및 운영 |

## 분류 기준

**시스템개념도 (Conceptual Diagram)**:
- 비즈니스 프로세스, 사용자 관점, 요구사항 중심
- "사용자", "프로세스", "데이터", "흐름", "요구사항", "기능", "업무", "농부", "재배", "수확" 등
- 높은 수준의 추상화, 비즈니스 로직 중심
- What을 다룸 (무엇을 하는 시스템인가?)
- 순서도(flowchart) 형태라도 내용이 비즈니스 프로세스나 사용자 관점을 다루면 개념도

**시스템구성도 (Configuration Diagram)**:
- 기술적 구성요소, 하드웨어, 소프트웨어 중심
- "서버", "데이터베이스", "API", "센서", "IoT", "클라우드", "네트워크", "ESP32", "MQTT", "AWS" 등
- 구체적인 기술 스택, 인프라 중심
- How를 다룸 (어떻게 구현하는가?)
- **중요**: 순서도(flowchart) 형태라도 내용이 기술적 구성요소, 데이터 변환 방법, 프로토콜, 장비 설정 등을 다루면 시스템구성도
- 데이터 변환 룰, 프로토콜, 오프셋, 변환 방식 등 기술적 세부사항이 포함되면 시스템구성도

이미지를 자세히 분석하여 분류해주세요.

**반드시 다음 JSON 형식으로만 응답하세요. 다른 텍스트는 포함하지 마세요:**

```json
{
    "classification": "시스템개념도" 또는 "시스템구성도",
    "confidence": 0.0-1.0,
    "reasoning": "분류 근거 (위 표의 기준에 따라 설명)",
    "key_indicators": ["발견된", "주요", "키워드들"]
}
```"""
        
        # Ollama API 호출
        payload = {
            'model': model_name,
            'prompt': classification_prompt,
            'images': [image_base64],
            'stream': False,
            'options': {
                'temperature': OLLAMA_TEMPERATURE,
                'num_predict': OLLAMA_NUM_PREDICT
            }
        }
        
        print(f"🤖 Vision LLM ({model_name}) 분류 중...")
        llm_start_time = time.time()
        response = requests.post(OLLAMA_URL, json=payload, timeout=OLLAMA_TIMEOUT)
        response.raise_for_status()
        result_data = response.json()
        llm_elapsed_time = time.time() - llm_start_time
        
        if 'response' in result_data:
            response_text = result_data['response']
            
            # JSON 파싱 시도
            # 먼저 JSON 블록 추출 시도 (```json ... ``` 형식)
            json_text = response_text.strip()
            
            # ```json ... ``` 블록이 있으면 추출
            if "```json" in json_text:
                start_idx = json_text.find("```json") + 7
                end_idx = json_text.find("```", start_idx)
                if end_idx != -1:
                    json_text = json_text[start_idx:end_idx].strip()
            elif "```" in json_text:
                # 일반 ``` 블록
                start_idx = json_text.find("```") + 3
                end_idx = json_text.find("```", start_idx)
                if end_idx != -1:
                    json_text = json_text[start_idx:end_idx].strip()
            
            # { } 블록만 추출
            if "{" in json_text and "}" in json_text:
                start_idx = json_text.find("{")
                end_idx = json_text.rfind("}") + 1
                json_text = json_text[start_idx:end_idx]
            
            # JSON 내부의 제어 문자 처리 (줄바꿈 문자를 \n으로 이스케이프)
            # 문자열 필드 내의 실제 줄바꿈을 찾아서 이스케이프
            # "reasoning": "로 시작하는 부분의 줄바꿈 처리
            json_text = re.sub(r'("reasoning"\s*:\s*"[^"]*?)\n([^"]*?")', r'\1\\n\2', json_text, flags=re.DOTALL)
            # 여러 줄에 걸친 문자열 처리
            json_text = re.sub(r'("reasoning"\s*:\s*"[^"]*?)\r\n([^"]*?")', r'\1\\n\2', json_text, flags=re.DOTALL)
            json_text = re.sub(r'("reasoning"\s*:\s*"[^"]*?)\r([^"]*?")', r'\1\\n\2', json_text, flags=re.DOTALL)
            
            # JSON 파싱 시도
            try:
                result = json.loads(json_text)
                print(f"✅ Vision LLM 분류 완료: {result.get('classification', 'Unknown')} (신뢰도: {result.get('confidence', 0.0):.3f}, 소요시간: {llm_elapsed_time:.2f}초)")
                result['llm_time'] = llm_elapsed_time  # 시간 정보 추가
                return result
            except json.JSONDecodeError as e:
                # JSON 파싱 실패 시 텍스트에서 직접 정보 추출
                # 이미 JSON 형식이므로 더 정확하게 파싱 시도
                parsed_result = extract_from_json_text(response_text)
                if parsed_result and parsed_result.get('classification') not in ['분류불가', '파싱실패']:
                    print(f"✅ 텍스트 파싱으로 분류 완료: {parsed_result.get('classification', 'Unknown')} (소요시간: {llm_elapsed_time:.2f}초)")
                    parsed_result['llm_time'] = llm_elapsed_time
                    return parsed_result
                
                # 최종 대체: 일반 텍스트 파싱
                print(f"⚠️ JSON 파싱 실패: {str(e)}")
                print(f"   응답 텍스트 (처음 200자): {response_text[:200]}...")
                print("   텍스트에서 정보 추출 시도")
                parsed_result = parse_text_response(response_text)
                if parsed_result:
                    print(f"   텍스트 파싱 결과: {parsed_result.get('classification', 'Unknown')} (소요시간: {llm_elapsed_time:.2f}초)")
                    parsed_result['llm_time'] = llm_elapsed_time
                return parsed_result
        else:
            print(f"⚠️ Ollama API 응답 형식이 예상과 다릅니다.")
            return None
            
    except requests.exceptions.ConnectionError:
        print(f"❌ 연결 오류: Ollama 서버에 연결할 수 없습니다.")
        print(f"Ollama가 실행 중인지 확인하세요: ollama serve")
        return None
    except requests.exceptions.Timeout:
        print(f"❌ 타임아웃: Vision LLM 응답이 10분을 초과했습니다.")
        return None
    except Exception as e:
        print(f"❌ Vision LLM 분류 실패: {e}")
        return None


def extract_from_json_text(response_text):
    """JSON 텍스트에서 직접 정보 추출 (파싱 실패 시)"""
    try:
        # classification 추출
        classification = None
        if '"classification"' in response_text:
            match = re.search(r'"classification"\s*:\s*"([^"]+)"', response_text)
            if match:
                classification = match.group(1)
        
        # confidence 추출
        confidence = 0.5
        if '"confidence"' in response_text:
            match = re.search(r'"confidence"\s*:\s*([0-9]*\.?[0-9]+)', response_text)
            if match:
                try:
                    confidence = float(match.group(1))
                    if confidence > 1.0:
                        confidence = confidence / 100.0
                except:
                    pass
        
        # key_indicators 추출
        key_indicators = []
        if '"key_indicators"' in response_text:
            # 배열 내의 문자열 추출
            indicators_match = re.search(r'"key_indicators"\s*:\s*\[(.*?)\]', response_text, re.DOTALL)
            if indicators_match:
                indicators_text = indicators_match.group(1)
                # 각 문자열 추출
                for match in re.finditer(r'"([^"]+)"', indicators_text):
                    key_indicators.append(match.group(1))
        
        if classification:
            reasoning = _extract_reasoning_from_response(response_text)
            if not reasoning:
                reasoning = response_text.strip()[:20000]
            return {
                "classification": classification,
                "confidence": confidence,
                "reasoning": reasoning,
                "key_indicators": key_indicators,
            }
        return None
    except Exception as e:
        return None

def parse_text_response(response_text):
    """JSON이 아닌 텍스트 응답을 파싱하여 분류 결과 추출"""
    try:
        classification = "분류불가"
        confidence = 0.5
        reasoning = (response_text or "").strip()[:20000]
        key_indicators = []
        
        response_lower = (response_text or "").lower()
        
        # JSON 파싱 실패 시 본문에서 라벨 추출 (get_final_classification과 동일한 우선순위)
        compact = re.sub(r"\s+", "", response_text or "")
        if "시스템구성도" in compact:
            classification = "시스템구성도"
        elif "시스템개념도" in compact:
            classification = "시스템개념도"
        elif "구성도" in response_text and "개념도" not in response_text:
            classification = "시스템구성도"
        elif "개념도" in response_text and "구성도" not in response_text:
            classification = "시스템개념도"
        elif "configuration" in response_lower and "conceptual" not in response_lower:
            classification = "시스템구성도"
        elif "conceptual" in response_lower:
            classification = "시스템개념도"
        elif any(k in response_lower for k in ("프로토콜", "mqtt", "api", "센서", "서버", "데이터베이스")):
            classification = "시스템구성도"
        elif any(k in response_lower for k in ("프로세스", "업무", "흐름", "요구사항")):
            classification = "시스템개념도"
        
        # 신뢰도 추출 (더 정확하게)
        # 숫자 패턴 찾기 (0.0-1.0 범위)
        confidence_match = re.search(r'["\']?confidence["\']?\s*[:=]\s*([0-9]*\.?[0-9]+)', response_text, re.IGNORECASE)
        if confidence_match:
            try:
                confidence = float(confidence_match.group(1))
                if confidence > 1.0:
                    confidence = confidence / 100.0  # 퍼센트를 소수로 변환
            except:
                pass
        
        # 키워드 추출
        keywords = ["사용자", "프로세스", "데이터", "서버", "데이터베이스", "API", "센서", "IoT", "프로토콜", "변환", "장비", "설정"]
        for keyword in keywords:
            if keyword in response_text:
                key_indicators.append(keyword)
        
        return {
            "classification": classification,
            "confidence": confidence,
            "reasoning": reasoning,
            "key_indicators": key_indicators
        }
    except Exception as e:
        print(f"❌ 텍스트 파싱 실패: {e}")
        return {
            "classification": "파싱실패",
            "confidence": 0.0,
            "reasoning": f"파싱 오류: {str(e)}",
            "key_indicators": []
        }

def get_final_classification(diagram_result, llm_result):
    """최종 분류 결과 결정 (1_시스템개념도, 2_시스템구성도, 3_기타, filtered_out).

    - ConvNeXt 일반이미지: filtered_out (호출부에서 보통 분기 처리; 방어적 일관성)
    - 다이어그램인데 LLM이 개념도/구성도로 확정하지 못함: 3_기타
    """
    # 다이어그램이 아니면 filtered_out (일반 이미지)
    if diagram_result['predicted_class'] == '일반이미지':
        return 'filtered_out'
    
    # 다이어그램인데 LLM 분류 실패하면 3_기타
    if not llm_result:
        return '3_기타'
    
    # LLM 분류 결과에 따라 결정
    llm_classification = llm_result.get('classification', '').strip()
    
    # 분류 실패 케이스 처리
    if llm_classification in ['분류불가', '분류실패', '파싱실패', '']:
        return '3_기타'
    
    # 키워드 기반 분류 (단순하고 관대하게)
    llm_classification_lower = llm_classification.lower()
    
    # 시스템구성도 키워드 (우선순위 높음)
    if any(keyword in llm_classification_lower for keyword in ['구성도', 'configuration', '구성', '설정', '프로토콜', '변환', '센서', '장비']):
        return '2_시스템구성도'
    
    # 시스템개념도 키워드
    if any(keyword in llm_classification_lower for keyword in ['개념도', 'conceptual', '개념', '프로세스', '흐름', '업무']):
        return '1_시스템개념도'
    
    # 기본적으로 '구성도' 또는 '개념도' 문자열 포함 여부로 판단
    if '개념도' in llm_classification:
        return '1_시스템개념도'
    elif '구성도' in llm_classification:
        return '2_시스템구성도'
    else:
        # 분류 실패 시 3_기타
        print(f"⚠️ LLM 분류 결과를 인식할 수 없음: '{llm_classification}' -> 3_기타로 분류")
        return '3_기타'

# sanitize_model_name_for_path는 utils_common.py에서 import하거나
# import 실패 시 위에서 폴백 정의됨 (상단 import 섹션 참조)


def process_single_image_vision(image_path, convnext_model, model_name="ministral-3:14b"):
    """단일 이미지를 Vision LLM으로 처리"""
    try:
        # Step 1: 다이어그램 여부 분류
        print("\n🔍 Step 1: 다이어그램 여부 분류")
        diagram_result = predict_diagram_type(convnext_model, image_path)
        
        if not diagram_result:
            print("❌ 다이어그램 분류에 실패했습니다.")
            return None
        
        print(f"   결과: {diagram_result['predicted_class']}")
        print(f"   신뢰도: {diagram_result['confidence']:.4f} ({diagram_result['confidence']*100:.2f}%)")
        
        # 다이어그램이 아닌 경우 종료
        if diagram_result['predicted_class'] == '일반이미지':
            print("⚠️ 이 이미지는 다이어그램이 아닙니다. 분석을 종료합니다.")
            return None
        
        # Step 2: Vision LLM 기반 구성도/개념도 분류
        print("\n🤖 Step 2: Vision LLM 기반 구성도/개념도 분류")
        llm_result = classify_with_vision_llm(image_path, model_name)
        
        if not llm_result:
            print("❌ Vision LLM 분류에 실패했습니다.")
            return None
        
        print(f"   분류 결과: {llm_result.get('classification', 'Unknown')}")
        print(f"   신뢰도: {llm_result.get('confidence', 0.0):.3f}")
        print(f"   분류 근거: {llm_result.get('reasoning', 'N/A')}")
        if llm_result.get('key_indicators'):
            print(f"   주요 키워드: {', '.join(llm_result['key_indicators'])}")
        
        # 최종 분류 결정
        final_class = get_final_classification(diagram_result, llm_result)
        print(f"\n📊 최종 분류 결과: {final_class}")
        
        return {
            'diagram_result': diagram_result,
            'llm_result': llm_result,
            'final_classification': final_class
        }
        
    except Exception as e:
        print(f"❌ 이미지 처리 중 오류 발생: {e}")
        return None

def process_folder_vision(extracted_images_path, convnext_model, model_name="ministral-3:14b", selected_doc_name=None, selected_doc_path=None):
    """extracted_images 폴더의 이미지들을 Vision LLM으로 분류하여 classified_images에 저장.

    저장 위치: classified_images/<sanitize(model_name)>/ 아래에 클래스 폴더(1_/2_/3_/filtered_out).

    폴더 의미:
    - filtered_out: 사전 필터(is_diagram_image) 실패, ConvNeXt 일반이미지, ConvNeXt 예측 실패
    - 3_기타: ConvNeXt 다이어그램이나 LLM이 개념도/구성도로 확정하지 못한 경우
    
    ⚠️ 폴더 구조 (v2.1 수정):
    - extracted_images 바로 하위에 이미지 파일이 위치
    - 문서명 중복 폴더 제거 (extracted_images/<pdf_name>/ ❌)
    - 올바른 구조: extracted_images/*.png ✅
    
    분류 근거(reasoning) 텍스트는 최종이 1_시스템개념도·2_시스템구성도일 때만 reasoning/ 에 기록.

    Args:
        extracted_images_path: 이미지가 있는 폴더 경로
        convnext_model: ConvNeXt 모델 인스턴스
        model_name: Ollama 모델명
        selected_doc_name: (사용 안 함, 하위 호환성)
        selected_doc_path: 특정 폴더만 처리 (선택)
    """
    
    if selected_doc_path:
        # 특정 폴더 지정 (하위 호환성)
        extracted_path = Path(selected_doc_path)
        if not extracted_path.exists():
            print(f"❌ 폴더를 찾을 수 없습니다: {selected_doc_path}")
            return
    else:
        extracted_path = Path(extracted_images_path)
        if not extracted_path.exists():
            print(f"❌ extracted_images 폴더를 찾을 수 없습니다: {extracted_images_path}")
            return
    
    # classified_images/<LLM>/ … (동일 문서에 여러 모델로 분류해 비교 가능)
    base_path = extracted_path.parent
    classified_path = base_path / "classified_images"
    classified_path.mkdir(exist_ok=True)
    llm_dir_name = sanitize_model_name_for_path(model_name)
    llm_root = classified_path / llm_dir_name
    llm_root.mkdir(parents=True, exist_ok=True)
    print(f"📁 분류 결과 저장 경로: {llm_root} (모델: {model_name})")
    
    # 이미지 수집: extracted_images 바로 하위에서 이미지 찾기 (하위 폴더 없음)
    image_files = [
        img for img in extracted_path.iterdir()
        if img.is_file() and img.suffix.lower() in IMAGE_EXTENSIONS
    ]
    
    if not image_files:
        print(f"❌ 이미지가 없습니다: {extracted_path}")
        return
    
    print(f"📸 {len(image_files)}개의 이미지 발견")
    
    # 분류 폴더 생성 (LLM 루트 바로 하위)
    for class_name in CLASS_FOLDERS:
        (llm_root / class_name).mkdir(parents=True, exist_ok=True)
    
    total_images = 0
    classified_count = {'1_시스템개념도': 0, '2_시스템구성도': 0, '3_기타': 0, 'filtered_out': 0}
    
    # 전체 분류 과정 시간 통계
    timing_log = []
    total_times = []
    filter_times = []
    convnext_times = []
    llm_times = []
    
    # CSV 파일 경로 생성
    csv_path = llm_root / f"classification_timing_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    csv_file = None
    csv_writer = None
    
    # CSV 파일 초기화
    try:
        csv_file = open(csv_path, 'w', newline='', encoding='utf-8-sig')
        csv_writer = csv.DictWriter(csv_file, fieldnames=['image', 'final_class', 'filtered', 'filter_time', 'convnext_time', 'llm_time', 'copy_time', 'total_time'])
        csv_writer.writeheader()
        csv_file.flush()
        print(f"📊 시간 로그 파일 생성: {csv_path}")
    except Exception as e:
        print(f"⚠️ CSV 파일 생성 실패: {e}")
        csv_file = None
        csv_writer = None
    
    # 분류 폴더: llm_root 바로 하위 (문서명 중복 제거)
    doc_classified_path = llm_root
    
    print(f"\n{'='*60}")
    print(f"📄 이미지 분류 시작")
    print(f"{'='*60}")
    
    # 각 이미지 분류
    for image_path in tqdm(image_files, desc="  분류 중"):
        image_start_time = time.time()
        timing_info = {
            'image': image_path.name,
            'filter_time': 0,
            'convnext_time': 0,
            'llm_time': 0,
            'copy_time': 0,
            'total_time': 0,
            'final_class': None,
            'filtered': False
        }
        
        try:
            # Step 0: 기본 필터링 (크기, 텍스트, 엣지 밀도)
            filter_start = time.time()
            is_valid, filter_reason = is_diagram_image(str(image_path))
            filter_time = time.time() - filter_start
            timing_info['filter_time'] = filter_time
            filter_times.append(filter_time)
            
            if not is_valid:
                # 필터링된 이미지는 filtered_out 폴더로 복사
                if HELPERS_AVAILABLE:
                    success, copy_time, _ = copy_image_with_deduplication(
                        image_path,
                        doc_classified_path / 'filtered_out',
                        doc_classified_path,
                        CLASS_FOLDERS
                    )
                else:
                    copy_start = time.time()
                    filtered_out_path = find_unique_image_path(
                        doc_classified_path / 'filtered_out',
                        image_path.name
                    ) if HELPERS_AVAILABLE else doc_classified_path / 'filtered_out' / image_path.name

                    if not filtered_out_path:
                        filtered_out_path = doc_classified_path / 'filtered_out' / image_path.name

                    try:
                        shutil.copy2(image_path, filtered_out_path)
                        success = True
                    except (OSError, PermissionError):
                        success = False
                    copy_time = time.time() - copy_start

                timing_info['copy_time'] = copy_time
                timing_info['total_time'] = time.time() - image_start_time
                timing_info['final_class'] = 'filtered_out'
                timing_info['filtered'] = True
                total_times.append(timing_info['total_time'])

                if success:
                    classified_count['filtered_out'] += 1
                    total_images += 1

                timing_log.append(timing_info)
                write_csv_timing_log(csv_writer, csv_file, timing_info)
                continue

            # 이미 분류된 이미지인지 확인
            if HELPERS_AVAILABLE:
                already_classified = check_file_already_classified(
                    image_path, doc_classified_path, CLASS_FOLDERS
                )
            else:
                already_classified = any(
                    (doc_classified_path / cls / image_path.name).exists()
                    for cls in CLASS_FOLDERS
                )

            if already_classified:
                continue

            # 복사 여부 추적 변수
            copied = False
            final_class = None

            try:
                # 다이어그램 여부 분류
                convnext_start = time.time()
                diagram_result = predict_diagram_type(convnext_model, str(image_path))
                convnext_time = time.time() - convnext_start
                timing_info['convnext_time'] = convnext_time
                convnext_times.append(convnext_time)

                llm_result = None
                if not diagram_result:
                    final_class = 'filtered_out'
                elif diagram_result['predicted_class'] == '일반이미지':
                    final_class = 'filtered_out'
                else:
                    # 다이어그램인 경우 Vision LLM으로 분류
                    llm_result = classify_with_vision_llm(str(image_path), model_name)
                    
                    if llm_result and 'llm_time' in llm_result:
                        llm_time = llm_result['llm_time']
                        timing_info['llm_time'] = llm_time
                        llm_times.append(llm_time)
                    
                    final_class = get_final_classification(diagram_result, llm_result)

                # 분류 근거 저장
                if HELPERS_AVAILABLE:
                    save_reasoning_file(
                        image_path,
                        final_class,
                        doc_classified_path / 'reasoning',
                        diagram_result,
                        llm_result
                    )
                else:
                    if final_class in ('1_시스템개념도', '2_시스템구성도') and llm_result:
                        reasoning_folder = doc_classified_path / 'reasoning'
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
                            reasoning_body = (llm_result.get('reasoning') or '').strip()
                            if reasoning_body:
                                lines.extend(["", "=" * 60, "분류 근거 (Reasoning)", "=" * 60, "", reasoning_body])
                            with open(reasoning_file, 'w', encoding='utf-8') as f:
                                f.write('\n'.join(lines))
                        except Exception as e:
                            print(f"  ⚠️ Reasoning 파일 저장 실패: {e}")

                # 이미지 복사
                if HELPERS_AVAILABLE:
                    success, copy_time, target_path = copy_image_with_deduplication(
                        image_path,
                        doc_classified_path / final_class,
                        doc_classified_path,
                        CLASS_FOLDERS
                    )
                    if success and target_path:
                        copied = True
                        classified_count[final_class] += 1
                        total_images += 1
                    elif success:
                        copied = True
                else:
                    copy_start = time.time()
                    target_folder = doc_classified_path / final_class
                    target_path = target_folder / image_path.name

                    try:
                        if not target_path.exists():
                            shutil.copy2(image_path, target_path)
                            copied = True
                            classified_count[final_class] += 1
                            total_images += 1
                        else:
                            copied = True
                        copy_time = time.time() - copy_start
                    except (OSError, PermissionError) as e:
                        print(f"  ⚠️ 복사 실패: {e}")
                        copy_time = time.time() - copy_start

                timing_info['copy_time'] = copy_time
                timing_info['final_class'] = final_class
                timing_info['total_time'] = time.time() - image_start_time
                total_times.append(timing_info['total_time'])
                timing_log.append(timing_info)
                write_csv_timing_log(csv_writer, csv_file, timing_info)

            except Exception as e:
                print(f"  ❌ 이미지 처리 실패 ({image_path.name}): {e}")
                # 오류 발생 시 3_기타로 복사
                if not copied:
                    if HELPERS_AVAILABLE:
                        success, copy_time, _ = copy_image_with_deduplication(
                            image_path,
                            doc_classified_path / '3_기타',
                            doc_classified_path,
                            CLASS_FOLDERS
                        )
                        if success:
                            classified_count['3_기타'] += 1
                            total_images += 1
                    else:
                        try:
                            copy_start = time.time()
                            target_path = doc_classified_path / '3_기타' / image_path.name
                            if not target_path.exists():
                                shutil.copy2(image_path, target_path)
                                classified_count['3_기타'] += 1
                                total_images += 1
                            copy_time = time.time() - copy_start
                        except (OSError, PermissionError):
                            copy_time = 0.0

                    timing_info['copy_time'] = copy_time
                    timing_info['final_class'] = '3_기타'
                    timing_info['total_time'] = time.time() - image_start_time
                    total_times.append(timing_info['total_time'])
                    timing_log.append(timing_info)
                    write_csv_timing_log(csv_writer, csv_file, timing_info)

        except Exception as outer_e:
            print(f"  ❌ 이미지 처리 중 예상치 못한 오류: {outer_e}")
            import traceback
            traceback.print_exc()
    
    # 최종 요약
    print(f"\n{'='*60}")
    print("📋 분류 완료 요약")
    print(f"{'='*60}")
    print(f"총 처리된 이미지: {total_images}개")
    print(f"  1_시스템개념도: {classified_count['1_시스템개념도']}개")
    print(f"  2_시스템구성도: {classified_count['2_시스템구성도']}개")
    print(f"  3_기타: {classified_count['3_기타']}개 (다이어그램·LLM 미확정)")
    print(f"  filtered_out: {classified_count['filtered_out']}개 (사전 필터 제외 + ConvNeXt 일반이미지)")
    
    # 전체 분류 과정 시간 통계
    if timing_log:
        print(f"\n⏱️  전체 분류 과정 시간 통계:")
        print(f"  총 처리된 이미지: {len(timing_log)}개")
        
        # 전체 시간 통계
        if total_times:
            avg_total = sum(total_times) / len(total_times)
            min_total = min(total_times)
            max_total = max(total_times)
            sum_total = sum(total_times)
            print(f"\n  📊 전체 처리 시간:")
            print(f"    평균: {avg_total:.2f}초")
            print(f"    최소: {min_total:.2f}초")
            print(f"    최대: {max_total:.2f}초")
            print(f"    총합: {sum_total:.2f}초 ({sum_total/60:.2f}분)")
        
        # 필터링 시간 통계
        if filter_times:
            avg_filter = sum(filter_times) / len(filter_times)
            sum_filter = sum(filter_times)
            print(f"\n  🔍 필터링 시간 (Step 0):")
            print(f"    평균: {avg_filter:.3f}초")
            print(f"    총합: {sum_filter:.2f}초 ({sum_filter/60:.2f}분)")
        
        # ConvNeXt 분류 시간 통계
        if convnext_times:
            avg_convnext = sum(convnext_times) / len(convnext_times)
            sum_convnext = sum(convnext_times)
            print(f"\n  🎯 ConvNeXt 분류 시간 (Step 1):")
            print(f"    평균: {avg_convnext:.3f}초")
            print(f"    총합: {sum_convnext:.2f}초 ({sum_convnext/60:.2f}분)")
        
        # LLM 분류 시간 통계
        if llm_times:
            avg_llm = sum(llm_times) / len(llm_times)
            min_llm = min(llm_times)
            max_llm = max(llm_times)
            sum_llm = sum(llm_times)
            print(f"\n  🤖 Vision LLM 분류 시간 (Step 2):")
            print(f"    평균: {avg_llm:.2f}초")
            print(f"    최소: {min_llm:.2f}초")
            print(f"    최대: {max_llm:.2f}초")
            print(f"    총합: {sum_llm:.2f}초 ({sum_llm/60:.2f}분)")
        
        # 복사 시간 통계
        copy_times = [t['copy_time'] for t in timing_log if t['copy_time'] > 0]
        if copy_times:
            avg_copy = sum(copy_times) / len(copy_times)
            sum_copy = sum(copy_times)
            print(f"\n  📁 파일 복사 시간:")
            print(f"    평균: {avg_copy:.3f}초")
            print(f"    총합: {sum_copy:.2f}초")
        
        # CSV 파일 닫기 (이미 각 이미지 처리 시마다 기록됨)
        if csv_file:
            try:
                csv_file.close()
                print(f"\n  📊 시간 로그 파일 저장 완료: {csv_path}")
            except Exception as e:
                print(f"  ⚠️ CSV 파일 닫기 실패: {e}")
    
    print(f"\n📁 분류 결과 저장 위치: {classified_path}")
    print("✅ 모든 이미지 분류가 완료되었습니다!")

def main():
    print("🌱 Vision LLM 기반 다이어그램 분류 시스템")
    print("=" * 60)
    
    # ConvNeXt 모델 로드
    print("\n📦 ConvNeXt 모델 로딩 중...")
    convnext_model = load_convnext_model()
    
    if not convnext_model:
        print("❌ ConvNeXt 모델이 필요합니다.")
        return
    
    print(f"\n📊 모델 상태:")
    print(f"  ConvNeXt: ✅")
    print(f"  Vision LLM: ministral-3:14b (Ollama API)")
    
    # 경로 입력
    print("\n" + "=" * 60)
    print("📁 분석할 이미지 경로 또는 extracted_images 폴더 경로를 입력하세요.")
    print("예: E:\\1_Work\\ryan_project\\document\\KCI_Test_Doc\\extracted_images")
    print("또는: E:\\1_Work\\ryan_project\\document\\KCI_Test_Doc\\extracted_images\\문서폴더명")
    
    input_path = input("\n경로 입력: ").strip().strip('"').strip("'")
    
    if not input_path:
        print("❌ 경로가 입력되지 않았습니다.")
        return
    
    if not os.path.exists(input_path):
        print(f"❌ 경로를 찾을 수 없습니다: {input_path}")
        return
    
    input_path_obj = Path(input_path)
    
    # 폴더인지 파일인지 확인
    if input_path_obj.is_dir():
        # extracted_images 폴더인지 확인
        if input_path_obj.name == "extracted_images":
            print(f"📁 폴더 모드: {input_path}")
            doc_name = input("처리할 문서 폴더명 (엔터=전체 처리): ").strip()
            try:
                if doc_name:
                    process_folder_vision(input_path, convnext_model, model_name="ministral-3:14b", selected_doc_name=doc_name)
                else:
                    process_folder_vision(input_path, convnext_model, model_name="ministral-3:14b")
            except Exception as e:
                print(f"❌ 폴더 처리 중 오류 발생: {e}")
                import traceback
                traceback.print_exc()
        else:
            # extracted_images 하위 문서 폴더인지 확인
            extracted_parent = None
            for parent in input_path_obj.parents:
                if parent.name == "extracted_images":
                    extracted_parent = parent
                    break
            
            if extracted_parent:
                print(f"📁 단일 문서 폴더 모드: {input_path}")
                try:
                    process_folder_vision(str(extracted_parent), convnext_model, model_name="ministral-3:14b", selected_doc_path=str(input_path_obj))
                except Exception as e:
                    print(f"❌ 폴더 처리 중 오류 발생: {e}")
                    import traceback
                    traceback.print_exc()
            else:
                print("❌ extracted_images 폴더 또는 그 하위 문서 폴더를 입력해주세요.")
    else:
        # 단일 이미지 파일 처리
        print(f"📸 이미지 파일 모드: {input_path}")
        try:
            result = process_single_image_vision(input_path, convnext_model, model_name="ministral-3:14b")
            if result:
                print("\n" + "=" * 60)
                print("📋 최종 분석 결과")
                print("=" * 60)
                print(f"다이어그램 여부: {result['diagram_result']['predicted_class']} ({result['diagram_result']['confidence']*100:.1f}%)")
                if result['llm_result']:
                    print(f"Vision LLM 분류: {result['llm_result'].get('classification', 'Unknown')} ({result['llm_result'].get('confidence', 0.0):.3f})")
                print(f"최종 분류: {result['final_classification']}")
                print("✅ 모든 분석이 완료되었습니다!")
        except Exception as e:
            print(f"❌ 이미지 처리 중 오류 발생: {e}")
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    main()
