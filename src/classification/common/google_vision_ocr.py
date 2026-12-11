"""
Google Cloud Vision API를 사용한 고성능 OCR 텍스트 추출
서비스 계정 키 파일과 환경변수 지원
"""

import os
import json
import base64
import logging
import time
import cv2
import numpy as np
from pathlib import Path
from typing import List, Dict, Any
from PIL import Image
import io
from google.cloud import vision
from google.oauth2 import service_account

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

class GoogleVisionOCR:
    """Google Cloud Vision API OCR 클래스"""
    
    def __init__(self, credentials_path: str = None, project_id: str = None):
        """
        Google Vision API 초기화
        
        Args:
            credentials_path: 서비스 계정 키 파일 경로
            project_id: Google Cloud 프로젝트 ID
        """
        self.credentials_path = credentials_path or os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
        self.project_id = project_id or os.getenv('GOOGLE_CLOUD_PROJECT_ID')
        
        if not self.credentials_path:
            raise ValueError("Google Cloud 인증 정보가 필요합니다. 환경변수 GOOGLE_APPLICATION_CREDENTIALS를 설정하거나 credentials_path를 전달하세요.")
        
        # Google Vision 클라이언트 초기화
        try:
            credentials = service_account.Credentials.from_service_account_file(self.credentials_path)
            self.client = vision.ImageAnnotatorClient(credentials=credentials)
            logger.info("Google Vision 클라이언트 초기화 성공")
        except Exception as e:
            raise RuntimeError(f"Google Vision 클라이언트 초기화 실패: {str(e)}")
        
        # 캐시 디렉토리는 classification 폴더 기준으로 설정
        cache_dir = Path(__file__).parent.parent / "google_vision_cache"
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(exist_ok=True)
        
        logger.info("Google Vision API OCR 초기화 완료")
    
    def detect_and_correct_rotation(self, img):
        """
        이미지 회전 감지 및 보정
        
        Args:
            img (numpy.ndarray): OpenCV 이미지
            
        Returns:
            numpy.ndarray: 회전이 보정된 이미지
            bool: 회전이 적용되었는지 여부
        """
        try:
            # 그레이스케일로 변환
            if len(img.shape) == 3:
                gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
            else:
                gray = img.copy()
            
            # 텍스트 라인 검출을 위한 이미지 전처리
            thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
            
            # 수평 프로젝션 프로파일 계산 (행 별 흰색 픽셀 수)
            h_proj = np.sum(thresh, axis=1)
            
            # 수직 프로젝션 프로파일 계산 (열 별 흰색 픽셀 수)
            v_proj = np.sum(thresh, axis=0)
            
            # 수평 및 수직 변동성 측정
            h_var = np.var(h_proj)
            v_var = np.var(v_proj)
            
            # 회전 각도 결정
            angle = 0
            rotated = False
            
            # 수평 변동성이 수직 변동성보다 작으면 90도 회전 가능성이 높음
            if h_var < v_var:
                # 90도 또는 270도 회전 결정
                # 이미지 왼쪽과 오른쪽 부분의 텍스트 밀도를 비교
                left_half = np.sum(thresh[:, :thresh.shape[1]//2])
                right_half = np.sum(thresh[:, thresh.shape[1]//2:])
                
                if left_half > right_half:
                    angle = 90  # 시계 방향 90도 회전
                else:
                    angle = -90  # 반시계 방향 90도 회전
                rotated = True
            
            # 회전 적용
            if rotated:
                height, width = img.shape[:2]
                center = (width // 2, height // 2)
                
                # 회전 행렬 생성
                rotation_matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
                
                # 회전 후 이미지 크기 계산
                abs_cos = abs(rotation_matrix[0, 0])
                abs_sin = abs(rotation_matrix[0, 1])
                
                new_width = int(height * abs_sin + width * abs_cos)
                new_height = int(height * abs_cos + width * abs_sin)
                
                # 회전 행렬 조정
                rotation_matrix[0, 2] += new_width / 2 - center[0]
                rotation_matrix[1, 2] += new_height / 2 - center[1]
                
                # 이미지 회전
                rotated_img = cv2.warpAffine(img, rotation_matrix, (new_width, new_height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
                
                logger.info(f"이미지가 {angle}도 회전되었습니다.")
                return rotated_img, True
            
            return img, False
            
        except Exception as e:
            logger.error(f"이미지 회전 감지 중 오류 발생: {str(e)}")
            return img, False

    def preprocess_image(self, image_path: str) -> bytes:
        """이미지 전처리 및 바이너리 변환"""
        try:
            # 파일 존재 여부 확인
            if not os.path.exists(image_path):
                logger.error(f"이미지 파일이 존재하지 않습니다: {image_path}")
                return None
                
            # PIL을 사용하여 이미지 로드
            try:
                pil_img = Image.open(image_path)
                # 이미지가 실제로 로드되었는지 확인
                pil_img.verify()
                # 이미지 다시 열기 (verify 후에는 닫히므로)
                pil_img = Image.open(image_path)
            except Exception as e:
                logger.error(f"PIL로 이미지를 로드할 수 없습니다: {image_path} - {str(e)}")
                return None
                
            # PIL 이미지를 OpenCV 형식으로 변환
            img = np.array(pil_img)
            
            # 이미지 크기 조정 (너무 크면 API에 전송하기 위해 크기 조정)
            height, width = img.shape[:2]
            max_dimension = 3000  # 최대 치수
            
            if max(height, width) > max_dimension:
                scale_factor = max_dimension / max(height, width)
                new_height = int(height * scale_factor)
                new_width = int(width * scale_factor)
                img = cv2.resize(img, (new_width, new_height), interpolation=cv2.INTER_AREA)
                logger.info(f"이미지 크기 조정: {width}x{height} -> {new_width}x{new_height}")
            
            # 회전 감지 및 보정
            rotated_img, was_rotated = self.detect_and_correct_rotation(img)
            if was_rotated:
                img = rotated_img
                
            # 이미지 품질 향상
            # 그레이스케일 변환
            if len(img.shape) == 3:  # 컬러 이미지인 경우
                gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
            else:  # 이미 그레이스케일인 경우
                gray = img
                
            # 노이즈 제거
            denoised = cv2.fastNlMeansDenoising(gray, None, 5, 7, 21)
            
            # 대비 향상
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(denoised)
            
            # 다시 이미지 객체로 변환
            processed_img = Image.fromarray(enhanced)
            
            # 이미지를 메모리에 저장
            buffer = io.BytesIO()
            processed_img.save(buffer, format="JPEG", quality=95)
            image_binary = buffer.getvalue()
            
            return image_binary
            
        except Exception as e:
            logger.error(f"이미지 전처리 실패 {image_path}: {e}")
            return None
    
    def _load_from_cache(self, image_path: str) -> Dict[str, Any]:
        """캐시에서 결과 로드"""
        cache_file = self.cache_dir / f"{Path(image_path).stem}.json"
        if cache_file.exists():
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"캐시 로드 실패 {cache_file}: {e}")
        return None
    
    def _save_to_cache(self, image_path: str, result: Dict[str, Any]):
        """결과를 캐시에 저장"""
        cache_file = self.cache_dir / f"{Path(image_path).stem}.json"
        try:
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"캐시 저장 실패 {cache_file}: {e}")
    
    def _save_text_file(self, image_path: str, result: Dict[str, Any]):
        """OCR 결과를 텍스트 파일로 저장"""
        try:
            # 이미지 파일명에서 확장자를 제거하고 .txt로 변경
            image_path_obj = Path(image_path)
            txt_filename = image_path_obj.stem + ".txt"
            txt_path = image_path_obj.parent / txt_filename
            
            # 텍스트 파일 작성
            with open(txt_path, 'w', encoding='utf-8') as f:
                f.write(f"이미지: {image_path_obj.name}\n")
                f.write(f"OCR 엔진: Google Cloud Vision API\n")
                f.write(f"평균 신뢰도: {result['avg_confidence']:.3f}\n")
                f.write("=" * 50 + "\n\n")
                
                if result['full_text']:
                    f.write("전체 텍스트:\n")
                    f.write(result['full_text'])
                    f.write("\n\n")
                
                if result['texts']:
                    f.write("개별 텍스트 블록:\n")
                    for i, text in enumerate(result['texts'], 1):
                        confidence = result['confidence_scores'][i-1] if i-1 < len(result['confidence_scores']) else 0
                        f.write(f"{i}. {text} (신뢰도: {confidence:.3f})\n")
                    f.write("\n")
            
            logger.info(f"텍스트 파일 저장 완료: {txt_path}")
            
        except Exception as e:
            logger.error(f"텍스트 파일 저장 실패 {image_path}: {e}")
    
    def extract_text(self, image_path: str, use_cache: bool = True, save_txt: bool = False) -> Dict[str, Any]:
        """
        이미지에서 텍스트 추출
        
        Args:
            image_path: 이미지 파일 경로
            use_cache: 캐시 사용 여부
            save_txt: 텍스트 파일로 저장 여부
            
        Returns:
            추출된 텍스트 정보
        """
        # 캐시 확인
        if use_cache:
            cached_result = self._load_from_cache(image_path)
            if cached_result:
                logger.info(f"캐시에서 로드: {image_path}")
                # 캐시에서 로드한 경우에도 텍스트 파일 저장 요청이 있으면 저장
                if save_txt:
                    self._save_text_file(image_path, cached_result)
                return cached_result
        
        try:
            # 이미지 전처리
            image_binary = self.preprocess_image(image_path)
            if not image_binary:
                return self._create_empty_result()
            
            # Google Vision API 호출
            result = self._extract_text_with_google_vision(image_binary, image_path)
            
            # 캐시 저장
            if use_cache and result:
                self._save_to_cache(image_path, result)
            
            # 텍스트 파일 저장
            if save_txt and result:
                self._save_text_file(image_path, result)
            
            return result
                
        except Exception as e:
            logger.error(f"텍스트 추출 실패 {image_path}: {e}")
            return self._create_empty_result()
    
    def extract_texts_from_folder(self, folder_path: str, save_txt: bool = True, use_cache: bool = True) -> Dict[str, Any]:
        """
        폴더 내 모든 이미지에서 텍스트 추출
        
        Args:
            folder_path: 이미지 폴더 경로
            save_txt: 텍스트 파일로 저장 여부
            use_cache: 캐시 사용 여부
            
        Returns:
            처리 결과 통계
        """
        folder_path_obj = Path(folder_path)
        if not folder_path_obj.exists():
            logger.error(f"폴더가 존재하지 않습니다: {folder_path}")
            return None
        
        # 지원하는 이미지 확장자
        image_extensions = ['.png', '.jpg', '.jpeg', '.bmp', '.tiff', '.webp']
        
        # 이미지 파일 찾기
        image_files = []
        for ext in image_extensions:
            image_files.extend(folder_path_obj.glob(f"*{ext}"))
            image_files.extend(folder_path_obj.glob(f"*{ext.upper()}"))
        
        if not image_files:
            logger.warning(f"이미지 파일을 찾을 수 없습니다: {folder_path}")
            return None
        
        logger.info(f"총 {len(image_files)}개의 이미지 파일을 처리합니다.")
        
        # 통계
        stats = {
            'total': len(image_files),
            'success': 0,
            'failed': 0,
            'total_confidence': 0,
            'confidence_count': 0,
            'results': []
        }
        
        # 각 이미지 처리
        for image_file in image_files:
            try:
                logger.info(f"처리 중: {image_file.name}")
                result = self.extract_text(str(image_file), use_cache=use_cache, save_txt=save_txt)
                
                if result and result['full_text']:
                    stats['success'] += 1
                    stats['results'].append({
                        'image': image_file.name,
                        'text': result['full_text'],
                        'confidence': result['avg_confidence']
                    })
                    
                    # 신뢰도 통계
                    if result['avg_confidence'] > 0:
                        stats['total_confidence'] += result['avg_confidence']
                        stats['confidence_count'] += 1
                else:
                    stats['failed'] += 1
                    
            except Exception as e:
                logger.error(f"이미지 처리 실패 {image_file.name}: {e}")
                stats['failed'] += 1
        
        # 최종 통계 출력
        logger.info(f"처리 완료: 성공 {stats['success']}/{stats['total']}")
        if stats['confidence_count'] > 0:
            avg_confidence = stats['total_confidence'] / stats['confidence_count']
            logger.info(f"평균 신뢰도: {avg_confidence:.3f}")
        
        return stats
    
    def _extract_text_with_google_vision(self, image_binary: bytes, image_path: str) -> Dict[str, Any]:
        """Google Vision API를 사용하여 이미지에서 텍스트 추출"""
        try:
            # 이미지 객체 생성
            image = vision.Image(content=image_binary)
            
            # OCR 요청
            response = self.client.text_detection(image=image)
            
            # 응답 처리
            if response.error.message:
                raise RuntimeError(f"Google Vision API 오류: {response.error.message}")
                
            # 텍스트 추출
            texts = response.text_annotations
            
            if not texts:
                logger.warning(f"텍스트가 감지되지 않았습니다: {image_path}")
                return self._create_empty_result()
                
            # 전체 텍스트
            full_text = texts[0].description
            
            # 개별 텍스트 블록
            individual_texts = []
            confidence_scores = []
            
            for annotation in texts[1:]:  # 첫 번째는 전체 텍스트이므로 제외
                text = annotation.description.strip()
                if text:
                    individual_texts.append(text)
                    # 신뢰도 점수 (Google Vision API는 개별 텍스트에 대한 신뢰도를 제공하지 않으므로 평균값 사용)
                    confidence_scores.append(0.9)  # 기본값
            
            # 평균 신뢰도 계산
            avg_confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0.9
            
            result = {
                'texts': individual_texts,
                'full_text': full_text,
                'confidence_scores': confidence_scores,
                'avg_confidence': avg_confidence,
                'image_path': image_path,
                'engine': 'google_vision_api'
            }
            
            logger.info(f"텍스트 추출 성공: {image_path}, 텍스트 길이: {len(full_text)}")
            return result
            
        except Exception as e:
            logger.error(f"Google Vision API 호출 중 오류 발생: {str(e)}")
            return self._create_empty_result()
    
    def _process_api_response(self, api_response: Dict, image_path: str) -> Dict[str, Any]:
        """API 응답 처리"""
        try:
            responses = api_response.get('responses', [])
            if not responses:
                return self._create_empty_result()
            
            response = responses[0]
            
            # 텍스트 추출
            texts = []
            full_text = ""
            keywords = []
            confidence_scores = []
            
            # TEXT_DETECTION 결과 처리
            text_annotations = response.get('textAnnotations', [])
            if text_annotations:
                # 첫 번째는 전체 텍스트
                full_text = text_annotations[0].get('description', '')
                
                # 개별 텍스트 블록
                for annotation in text_annotations[1:]:
                    text = annotation.get('description', '').strip()
                    if text:
                        texts.append(text)
                        
                        # 신뢰도 점수
                        confidence = annotation.get('confidence', 0)
                        confidence_scores.append(confidence)
            
            # DOCUMENT_TEXT_DETECTION 결과도 확인
            full_text_annotation = response.get('fullTextAnnotation', {})
            if full_text_annotation and not full_text:
                full_text = full_text_annotation.get('text', '')
            
            # 평균 신뢰도 계산
            avg_confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0
            
            return {
                'texts': texts,
                'full_text': full_text,
                'confidence_scores': confidence_scores,
                'avg_confidence': avg_confidence,
                'image_path': image_path,
                'engine': 'google_vision_api'
            }
            
        except Exception as e:
            logger.error(f"API 응답 처리 실패 {image_path}: {e}")
            return self._create_empty_result()
    
    
    def _create_empty_result(self) -> Dict[str, Any]:
        """빈 결과 생성"""
        return {
            'texts': [],
            'full_text': '',
            'confidence_scores': [],
            'avg_confidence': 0,
            'image_path': '',
            'engine': 'google_vision_api'
        }

def main():
    """테스트 함수"""
    # Google Cloud 인증 정보 확인
    credentials_path = os.getenv('GOOGLE_APPLICATION_CREDENTIALS')
    
    if not credentials_path:
        print("❌ Google Cloud 인증 정보가 설정되지 않았습니다.")
        print("환경변수 GOOGLE_APPLICATION_CREDENTIALS를 설정하거나 서비스 계정 키 파일 경로를 지정하세요.")
        return
    
    try:
        # OCR 초기화
        ocr = GoogleVisionOCR(credentials_path=credentials_path)
        
        # 테스트 이미지 폴더
        test_folder = "../dataset_path/1_시스템개념도"
        
        if os.path.exists(test_folder):
            print(f"폴더 내 모든 이미지에서 텍스트 추출 및 저장 테스트...")
            
            # 폴더 내 모든 이미지 처리 (텍스트 파일로 저장)
            stats = ocr.extract_texts_from_folder(test_folder, save_txt=True, use_cache=True)
            
            if stats:
                print(f"\n처리 결과:")
                print(f"총 이미지: {stats['total']}개")
                print(f"성공: {stats['success']}개")
                print(f"실패: {stats['failed']}개")
                if stats['confidence_count'] > 0:
                    avg_confidence = stats['total_confidence'] / stats['confidence_count']
                    print(f"평균 신뢰도: {avg_confidence:.3f}")
                
                # 첫 번째 결과 미리보기
                if stats['results']:
                    print(f"\n첫 번째 결과 미리보기:")
                    first_result = stats['results'][0]
                    print(f"이미지: {first_result['image']}")
                    print(f"텍스트: {first_result['text'][:100]}...")
                    print(f"신뢰도: {first_result['confidence']:.3f}")
        else:
            print("테스트 디렉토리를 찾을 수 없습니다.")
            
    except Exception as e:
        print(f"❌ 오류 발생: {e}")
        print("Google Cloud 인증 정보와 서비스 계정 키 파일을 확인하세요.")

if __name__ == "__main__":
    main()
