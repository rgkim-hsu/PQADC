import os
import sys
import fitz  # PyMuPDF
import cv2
import numpy as np


def configure_stdout():
    """Windows 콘솔 인코딩 이슈 방지"""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def render_page_to_image(page, zoom=2.0):
    """PDF 페이지를 고해상도 이미지(BGR)로 변환"""
    matrix = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=matrix, alpha=False)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 4:
        img = cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)
    else:
        img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    return img


def save_image(image_bgr, image_path):
    """Unicode 경로에서도 안전하게 저장"""
    ext = os.path.splitext(image_path)[1].lower() or ".png"
    ok, encoded = cv2.imencode(ext, image_bgr)
    if not ok:
        return False
    try:
        with open(image_path, "wb") as f:
            f.write(encoded.tobytes())
        return True
    except Exception:
        return False


def detect_image_regions(
    image_bgr,
    min_area_ratio=0.01,
    min_size_px=200,
    nonwhite_ratio=0.05,
):
    """흰 배경 위 객체를 컨투어로 찾아 영역 반환"""
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)

    # 흰색 배경 제거: 거의 흰색이 아닌 픽셀만 남김
    nonwhite = (gray < 245).astype(np.uint8) * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    nonwhite = cv2.morphologyEx(nonwhite, cv2.MORPH_CLOSE, kernel, iterations=2)

    contours, _ = cv2.findContours(nonwhite, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    h, w = gray.shape
    page_area = h * w
    min_area_px = int(page_area * min_area_ratio)

    boxes = []
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        area = bw * bh
        if bw < min_size_px or bh < min_size_px:
            continue
        if area < min_area_px:
            continue

        roi_mask = nonwhite[y:y + bh, x:x + bw]
        ratio = float(cv2.countNonZero(roi_mask)) / float(area)
        if ratio < nonwhite_ratio:
            continue

        boxes.append((x, y, bw, bh))

    return boxes


def extract_images_from_pdf(
    pdf_path,
    output_dir,
    zoom=2.0,
    min_area_ratio=0.01,
    min_size_px=200,
    nonwhite_ratio=0.05,
):
    """단일 PDF 파일에서 이미지 영역을 추출"""
    os.makedirs(output_dir, exist_ok=True)
    pdf_name = os.path.splitext(os.path.basename(pdf_path))[0]
    doc = fitz.open(pdf_path)
    image_paths = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        page_img = render_page_to_image(page, zoom=zoom)
        boxes = detect_image_regions(
            page_img,
            min_area_ratio=min_area_ratio,
            min_size_px=min_size_px,
            nonwhite_ratio=nonwhite_ratio,
        )

        for img_index, (x, y, bw, bh) in enumerate(boxes, start=1):
            crop = page_img[y:y + bh, x:x + bw]
            image_path = os.path.join(output_dir, f"{pdf_name}_{page_num + 1}_{img_index}.png")
            if save_image(crop, image_path):
                image_paths.append(image_path)

    doc.close()
    return image_paths


def extract_images_from_folder(
    folder_path,
    zoom=2.0,
    min_area_ratio=0.01,
    min_size_px=200,
    nonwhite_ratio=0.05,
):
    """폴더 내 모든 PDF 파일에서 이미지 추출"""
    output_base_dir = os.path.join(folder_path, "extracted_images_contour")
    os.makedirs(output_base_dir, exist_ok=True)

    # 폴더 내 모든 PDF 파일 찾기
    pdf_files = [f for f in os.listdir(folder_path) if f.lower().endswith('.pdf')]

    if not pdf_files:
        print("폴더에 PDF 파일이 없습니다.")
        return output_base_dir, []

    total_images = []

    for pdf_file in pdf_files:
        pdf_path = os.path.join(folder_path, pdf_file)
        pdf_name = os.path.splitext(pdf_file)[0]

        # 문서별 개별 폴더 생성
        doc_output_dir = os.path.join(output_base_dir, pdf_name)
        os.makedirs(doc_output_dir, exist_ok=True)

        print(f"처리 중: {pdf_file}")

        try:
            image_paths = extract_images_from_pdf(
                pdf_path,
                doc_output_dir,
                zoom=zoom,
                min_area_ratio=min_area_ratio,
                min_size_px=min_size_px,
                nonwhite_ratio=nonwhite_ratio,
            )
            total_images.extend(image_paths)
            print(f"  → {len(image_paths)}개 이미지 추출됨")
        except Exception as e:
            print(f"  → 오류 발생: {str(e)}")

    return output_base_dir, total_images


def main():
    configure_stdout()
    zoom = 2.0
    min_area_ratio = 0.01
    min_size_px = 200
    nonwhite_ratio = 0.05
    if len(sys.argv) > 1:
        folder_path = sys.argv[1].strip()
    else:
        folder_path = input("PDF 파일들이 있는 폴더 경로를 입력하세요: ").strip()

    if not os.path.exists(folder_path):
        print("폴더가 존재하지 않습니다.")
        return
    if os.path.isfile(folder_path) and folder_path.lower().endswith(".pdf"):
        pdf_path = folder_path
        pdf_name = os.path.splitext(os.path.basename(pdf_path))[0]
        output_base_dir = os.path.join(os.path.dirname(pdf_path), "extracted_images_contour")
        os.makedirs(output_base_dir, exist_ok=True)
        doc_output_dir = os.path.join(output_base_dir, pdf_name)
        os.makedirs(doc_output_dir, exist_ok=True)

        print(f"처리 중: {os.path.basename(pdf_path)}")
        image_paths = extract_images_from_pdf(
            pdf_path,
            doc_output_dir,
            zoom=zoom,
            min_area_ratio=min_area_ratio,
            min_size_px=min_size_px,
            nonwhite_ratio=nonwhite_ratio,
        )
        print(f"  → {len(image_paths)}개 이미지 추출됨")
        print(f"\n이미지가 {doc_output_dir} 폴더에 저장되었습니다.")
        return

    if not os.path.isdir(folder_path):
        print("입력한 경로가 폴더가 아닙니다.")
        return

    output_dir, image_paths = extract_images_from_folder(
        folder_path,
        zoom=zoom,
        min_area_ratio=min_area_ratio,
        min_size_px=min_size_px,
        nonwhite_ratio=nonwhite_ratio,
    )

    print(f"\n이미지가 {output_dir} 폴더에 저장되었습니다.")
    print(f"총 {len(image_paths)}개의 이미지가 추출되었습니다.")


if __name__ == "__main__":
    main()
