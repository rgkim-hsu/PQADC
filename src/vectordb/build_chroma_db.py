"""
통합 PDF → Chroma 임베딩 스크립트

PDF 처리 순서:
1. pdf_text_extractor(PyMuPDF)로 페이지별 텍스트를 ``5_DB/chroma_pdf_text_cache/<해시>/`` 에 저장
   (PDF 옆 ``{이름}_texts`` 를 만들지 않아 1_DATA 등 입력 폴더가 지저분해지지 않음)
2. 저장된 텍스트를 읽어 청크 분할 후 임베딩

기능:
1. DB 폴더가 없으면: 1_DATA/RAG_data의 모든 PDF를 재귀적으로 임베딩
2. DB 폴더가 있으면: 이미 임베딩된 PDF를 건너뛰고 새 PDF만 임베딩
3. DB 이름: chroma_db_hf (RAG와 동일 HuggingFace 임베딩)

사용법:
    cd <저장소_루트>
    python 2_CODE/vectordb/build_chroma_db.py
"""
import hashlib
import os
import sys
from pathlib import Path
from typing import Set

_CODE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_CODE_ROOT / "core"))
from code_paths import setup_project_paths
from embeddings_config import RAG_EMBEDDING_DISPLAY_NAME, get_rag_embeddings

setup_project_paths()

from pdf_text_extractor import extract_text_from_pdf

from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import Chroma
from langchain_core.documents import Document

REPO_ROOT = _CODE_ROOT.parent
DB_DIR = REPO_ROOT / "5_DB" / "chroma_db_hf"
PDF_SOURCE_DIR = REPO_ROOT / "1_DATA" / "RAG_data"
# Chroma용 텍스트 추출 전용 (pdf_text_extractor 기본값은 PDF와 같은 폴더에 {이름}_texts 생성)
CHROMA_TEXT_CACHE = REPO_ROOT / "5_DB" / "chroma_pdf_text_cache"


def _chroma_extract_dir_for_pdf(pdf_path: Path) -> Path:
    """PDF 절대 경로 기준 고유 캐시 폴더 (입력 디렉터리에 _texts를 만들지 않음)."""
    key = hashlib.sha256(str(pdf_path.resolve()).encode("utf-8")).hexdigest()
    return CHROMA_TEXT_CACHE / key


def filter_nonempty_splits(splits: list) -> list[Document]:
    """
    텍스트가 비어 있거나 공백뿐인 청크는 임베딩할 수 없어 Chroma upsert가 실패한다.
    (스캔 PDF, 인코딩 미지원 /KSCms-UHC-H 등으로 추출이 빈 경우)
    """
    out: list[Document] = []
    for doc in splits:
        text = (getattr(doc, "page_content", None) or "").strip()
        if not text:
            continue
        out.append(Document(page_content=text, metadata=dict(doc.metadata or {})))
    return out


def load_pages_from_extracted_texts(pdf_path: Path) -> list[Document]:
    """
    extract_text_from_pdf로 만든 페이지별 .txt를 Document 리스트로 로드.
    metadata['source'] = 원본 PDF 경로 (증분 스킵·추적용)
    """
    cache_dir = _chroma_extract_dir_for_pdf(pdf_path)
    cache_dir.mkdir(parents=True, exist_ok=True)
    output_dir, text_paths = extract_text_from_pdf(
        str(pdf_path), output_dir=str(cache_dir)
    )
    pdf_resolved = str(pdf_path.resolve())
    docs: list[Document] = []
    for p in sorted(text_paths):
        p = Path(p)
        try:
            text = p.read_text(encoding="utf-8")
        except OSError as e:
            print(f"    경고: 읽기 실패 {p.name}: {e}")
            continue
        docs.append(
            Document(
                page_content=text,
                metadata={
                    "source": pdf_resolved,
                    "text_file": str(p.resolve()),
                },
            )
        )
    return docs


def find_all_pdfs(root_dir: Path) -> list[Path]:
    """하위 폴더 포함, 모든 PDF 파일 경로 반환 (재귀)."""
    if not root_dir.exists():
        return []
    return sorted(root_dir.rglob("*.pdf"))


def get_embedded_pdfs(vectorstore) -> Set[str]:
    """
    Chroma DB의 메타데이터에서 이미 임베딩된 원본 PDF 경로 추출.
    각 청크 metadata['source']에 PDF 절대 경로를 넣음.
    """
    try:
        all_docs = vectorstore.get(include=["metadatas"])
        sources = {meta.get("source") for meta in all_docs.get("metadatas", []) if meta.get("source")}
        # 정규화: 윈도우 대소문자/슬래시 무시하려면 소문자·역슬래시 통일
        normalized = {Path(s).resolve().as_posix().lower() for s in sources if s}
        return normalized
    except Exception as e:
        print(f"경고: 기존 DB 메타데이터 읽기 실패 ({e}). 빈 목록으로 간주합니다.")
        return set()


def build_chroma_db():
    db_exists = DB_DIR.exists() and any(DB_DIR.iterdir())
    
    print("=" * 70)
    print(f"  통합 Chroma DB 빌더 (HuggingFace {RAG_EMBEDDING_DISPLAY_NAME})")
    print("=" * 70)
    print(f"PDF 소스: {PDF_SOURCE_DIR}")
    print(f"텍스트 캐시: {CHROMA_TEXT_CACHE} (PDF 입력 폴더에 _texts 미생성)")
    print(f"DB 경로 : {DB_DIR}")
    print(f"DB 상태 : {'존재 (증분 모드)' if db_exists else '없음 (전체 빌드)'}\n")

    all_pdfs = find_all_pdfs(PDF_SOURCE_DIR)
    if not all_pdfs:
        print(f"❌ {PDF_SOURCE_DIR}에 PDF가 없습니다.")
        return

    print(f"📄 발견된 PDF: {len(all_pdfs)}개\n")

    embeddings = get_rag_embeddings()
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
    )

    # Chroma vectorstore 초기화 (없으면 새로 생성)
    vectorstore = Chroma(
        persist_directory=str(DB_DIR),
        embedding_function=embeddings,
    )

    # 이미 임베딩된 PDF 확인
    embedded_sources = get_embedded_pdfs(vectorstore)
    print(f"📚 기존 DB에 임베딩된 PDF: {len(embedded_sources)}개\n")

    to_process = []
    for pdf_path in all_pdfs:
        normalized_path = pdf_path.resolve().as_posix().lower()
        if normalized_path in embedded_sources:
            print(f"⏭️  건너뛰기 (이미 임베딩됨): {pdf_path.name}")
        else:
            to_process.append(pdf_path)

    if not to_process:
        print("\n✅ 모든 PDF가 이미 임베딩되어 있습니다.")
        return

    print(f"\n🚀 새로 임베딩할 PDF: {len(to_process)}개\n")
    for i, pdf_path in enumerate(to_process, 1):
        print(f"[{i}/{len(to_process)}] 처리 중: {pdf_path.name} ...")
        try:
            print("  📝 PyMuPDF로 페이지별 텍스트 파일 추출 중...")
            pages = load_pages_from_extracted_texts(pdf_path)
            if not pages:
                print(f"  ⚠️  추출된 텍스트가 없습니다. 건너뜁니다.")
                continue
            splits = text_splitter.split_documents(pages)
            splits = filter_nonempty_splits(splits)
            if not splits:
                print(
                    "  ⚠️  추출·분할 후 유효 텍스트 청크가 없습니다. "
                    "(스캔본·인코딩 문제 가능) 건너뜁니다."
                )
                continue
            vectorstore.add_documents(splits)
            print(f"  ✅ 완료 ({len(splits)} 청크)")
        except Exception as e:
            print(f"  ❌ 실패: {e}")

    vectorstore.persist()
    print("\n" + "=" * 70)
    print(f"✅ 완료! 총 {len(to_process)}개 PDF가 Chroma DB에 추가되었습니다.")
    print(f"   DB 위치: {DB_DIR}")
    print("=" * 70)


if __name__ == "__main__":
    build_chroma_db()
