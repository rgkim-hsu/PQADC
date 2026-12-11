import os
import fitz  # PyMuPDF


def extract_text_from_pdf(pdf_path, output_dir=None):
    # PDF 파일명과 디렉토리 추출
    pdf_dir = os.path.dirname(pdf_path)
    pdf_name = os.path.splitext(os.path.basename(pdf_path))[0]
    
    # 텍스트 저장할 폴더 생성
    if output_dir is None:
        output_dir = os.path.join(pdf_dir, f"{pdf_name}_texts")
    os.makedirs(output_dir, exist_ok=True)
    
    # PDF 열기
    doc = fitz.open(pdf_path)
    text_paths = []
    
    # 각 페이지에서 텍스트 추출
    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text()
        
        # 텍스트 파일 저장
        text_path = os.path.join(output_dir, f"{pdf_name}_{page_num + 1}.txt")
        with open(text_path, 'w', encoding='utf-8') as f:
            f.write(text)
        text_paths.append(text_path)
    
    doc.close()
    return output_dir, text_paths

def main():
    # PDF 파일 경로 입력 받기
    pdf_path = input("PDF 파일 경로를 입력하세요: ")
    
    if not os.path.exists(pdf_path):
        print("파일이 존재하지 않습니다.")
        return
    
    # 텍스트 추출
    output_dir, text_paths = extract_text_from_pdf(pdf_path)
    
    print(f"\n텍스트가 {output_dir} 폴더에 저장되었습니다.")
    print(f"총 {len(text_paths)}개의 텍스트 파일이 생성되었습니다.")

if __name__ == "__main__":
    main() 