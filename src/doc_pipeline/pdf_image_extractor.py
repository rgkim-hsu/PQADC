import os
import fitz  # PyMuPDF
from PIL import Image
import io

def extract_images_from_pdf(pdf_path):
    # PDF 파일명과 디렉토리 추출
    pdf_dir = os.path.dirname(pdf_path)
    pdf_name = os.path.splitext(os.path.basename(pdf_path))[0]
    
    # 이미지 저장할 폴더 생성
    output_dir = os.path.join(pdf_dir, f"{pdf_name}_images")
    os.makedirs(output_dir, exist_ok=True)
    
    # PDF 열기
    doc = fitz.open(pdf_path)
    image_paths = []
    
    # 각 페이지에서 이미지 추출
    for page_num in range(len(doc)):
        page = doc[page_num]
        image_list = page.get_images()
        
        for img_index, img in enumerate(image_list):
            xref = img[0]
            base_image = doc.extract_image(xref)
            image_bytes = base_image["image"]
            
            # 이미지 저장
            image = Image.open(io.BytesIO(image_bytes))
            # CMYK 모드인 경우 RGB로 변환
            if image.mode == 'CMYK':
                image = image.convert('RGB')
            image_path = os.path.join(output_dir, f"{page_num + 1}_{img_index + 1}.png")
            image.save(image_path)
            image_paths.append(image_path)
    
    doc.close()
    return output_dir, image_paths

def main():
    # PDF 파일 경로 입력 받기
    pdf_path = input("PDF 파일 경로를 입력하세요: ")
    
    if not os.path.exists(pdf_path):
        print("파일이 존재하지 않습니다.")
        return
    
    # 이미지 추출
    output_dir, image_paths = extract_images_from_pdf(pdf_path)
    
    print(f"\n이미지가 {output_dir} 폴더에 저장되었습니다.")
    print(f"총 {len(image_paths)}개의 이미지가 추출되었습니다.")

if __name__ == "__main__":
    main() 