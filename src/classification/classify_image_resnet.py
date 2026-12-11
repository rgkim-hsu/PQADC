"""
ResNet50 기반 이미지 분류 (app.py / 단독 실행)
(구 classify_image_multistep)
"""
import os
from pathlib import Path
import torch
import torchvision.models as models
import torchvision.transforms as transforms
from PIL import Image
import shutil
import pytesseract
import cv2
import numpy as np

# Tesseract OCR 경로 설정 (필요에 따라 수정)
# Windows의 경우: pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
# Linux의 경우: pytesseract.pytesseract.tesseract_cmd = r'/usr/bin/tesseract'

class ImageClassifier:
    def __init__(self, model_path):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        
        # 모델 생성
        self.model = models.resnet50(weights=None)
        num_ftrs = self.model.fc.in_features
        self.model.fc = torch.nn.Linear(num_ftrs, 3)  # 3개 클래스
        
        # state_dict 로드
        checkpoint = torch.load(model_path, map_location=self.device)
        if isinstance(checkpoint, dict) and 'model_state_dict' in checkpoint:
            self.model.load_state_dict(checkpoint['model_state_dict'])
        else:
            self.model.load_state_dict(checkpoint)
            
        self.model.eval()
        
        self.transform = transforms.Compose([
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        ])
        
        self.classes = ['1_시스템개념도', '2_시스템구성도', '3_기타']  # 데이터셋 폴더 구조와 일치하도록 수정

    def classify_image(self, image_path):
        try:
            # 이미지 로드 및 RGB 변환
            image = Image.open(image_path).convert('RGB')
            image_tensor = self.transform(image).unsqueeze(0)
            
            with torch.no_grad():
                outputs = self.model(image_tensor)
                _, predicted = torch.max(outputs, 1)
                confidence = torch.nn.functional.softmax(outputs, dim=1)[0][predicted].item()
                
            return self.classes[predicted.item()], confidence
        except Exception as e:
            print(f"이미지 분류 중 오류 발생: {str(e)}")
            return "기타", 0.0

def is_diagram_image(image_path):
    """
    이미지가 다이어그램(그림 또는 텍스트 기반)인지 필터링하는 함수.
    1. 200x200 픽셀 이하의 작은 이미지 제외
    2. 텍스트가 거의 없는 이미지 제외
    3. 엣지(선) 밀도가 낮은 이미지 제외
    """
    try:
        pil_image = Image.open(image_path)
        
        # 1. 크기 필터링 (200x200 이하 제외)
        pil_image_converted = pil_image.convert('RGB')
        
        # height and width must be > 0 오류 발생 가능 지점
        if pil_image_converted.width < 200 or pil_image_converted.height < 200:
            return False, "크기 기준 미달"

        # 2. 텍스트 필터링 (텍스트가 너무 적은 이미지 제외)
        try:
            text = pytesseract.image_to_string(pil_image)
            # 텍스트가 10글자 미만이면 제외
            if len(text.strip()) < 10:
                return False, "텍스트 부족"
        except pytesseract.TesseractNotFoundError:
            print("Tesseract가 설치되지 않았거나 경로가 올바르지 않습니다. 텍스트 필터링을 건너뜁니다.")
            pass
        
        # 3. 엣지 밀도 필터링
        # OpenCV로 변환하여 엣지 검출
        opencv_image = np.array(pil_image_converted)
        gray_image = cv2.cvtColor(opencv_image, cv2.COLOR_RGB2GRAY)
        edges = cv2.Canny(gray_image, 100, 200) # Canny 엣지 검출
        
        # 엣지 픽셀의 비율 (밀도) 계산
        edge_density = np.sum(edges > 0) / (edges.shape[0] * edges.shape[1])

        # 엣지 밀도가 0.01 미만이면 불필요한 이미지로 판단
        # 이 임계값은 데이터셋에 따라 조정 필요 (0.005 ~ 0.02 사이의 값으로 실험 추천)
        if edge_density < 0.01:
            return False, "엣지 밀도 부족"
        
        return True, "유효한 다이어그램"

    except Exception as e:
        # 파일 손상, 크기 0 등 예외 발생 시 필터링
        print(f"이미지 필터링 중 오류 발생: {str(e)}")
        return False, "파일 오류로 필터링"

def classify_images_in_folder(folder_path, model_path):
    classifier = ImageClassifier(model_path)
    
    # 분류 결과를 저장할 폴더들 생성
    for class_name in classifier.classes:
        class_folder = os.path.join(folder_path, class_name)
        if not os.path.exists(class_folder):
            os.makedirs(class_folder)

    # 필터링된 이미지를 저장할 폴더 생성
    filtered_out_folder = os.path.join(folder_path, "filtered_out")
    if not os.path.exists(filtered_out_folder):
        os.makedirs(filtered_out_folder)
    
    # 이미지 분류 및 이동
    for filename in os.listdir(folder_path):
        if filename.lower().endswith(('.png', '.jpg', '.jpeg')):
            image_path = os.path.join(folder_path, filename)
            
            # 이미지가 이미 분류된 폴더에 있는 경우 건너뛰기
            if any(os.path.dirname(image_path).endswith(class_name) for class_name in classifier.classes) or \
               os.path.dirname(image_path).endswith("filtered_out"):
                continue

            # 필터링 로직 추가
            is_valid, reason = is_diagram_image(image_path)
            if not is_valid:
                print(f"이미지 {filename}이(가) 필터링되었습니다. (이유: {reason})")
                shutil.move(image_path, os.path.join(filtered_out_folder, filename))
                continue
            
            label, confidence = classifier.classify_image(image_path)
            print(f"이미지 {filename}이(가) {label}로 분류되었습니다. (신뢰도: {confidence:.2f})")
            
            # 이미지를 해당 클래스 폴더로 이동
            target_path = os.path.join(folder_path, label, filename)
            shutil.move(image_path, target_path)

def main():
    # 모델 경로
    repo_root = Path(__file__).resolve().parents[2]
    model_path = os.path.join(str(repo_root), "4_MODELS", "resnet50_best.pth")
    
    # 모델 파일 존재 여부 확인
    if not os.path.exists(model_path):
        print(f"모델 파일이 존재하지 않습니다: {model_path}")
        return
    
    # 이미지 폴더 경로 입력 받기
    images_folder = input("이미지가 있는 폴더 경로를 입력하세요: ")
    
    if not os.path.exists(images_folder):
        print("폴더가 존재하지 않습니다.")
        return
    
    classify_images_in_folder(images_folder, model_path)
    print("\n이미지 분류가 완료되었습니다.")

if __name__ == "__main__":
    main()