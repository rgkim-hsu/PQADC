"""
RAG Module using Google Gemini API
Gemini API를 사용한 이미지 분석 및 RAG 기반 ADR 리포트 생성

Usage:
    # 특정 이미지 직접 지정
    python rag_module_gemini.py --image "경로/이미지.png" --texts "텍스트폴더"
    
    # 폴더에서 선택 (대화형)
    python rag_module_gemini.py --images-folder "이미지폴더" --texts "텍스트폴더"
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

_code_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_code_root / "core"))
from code_paths import setup_project_paths

setup_project_paths()

from dotenv import load_dotenv

# doc_pipeline 전용 → 2_CODE 공통 config → 저장소 루트 .env 순으로 로드
# (python-dotenv 기본은 override=False: 이미 셸에 있는 값은 덮어쓰지 않음)
_doc_pipeline_env = Path(__file__).resolve().parent / "config.env"
_code_env = Path(__file__).resolve().parents[1] / "config.env"
_repo_env = Path(__file__).resolve().parents[2] / ".env"
for _p in (_doc_pipeline_env, _code_env, _repo_env):
    if _p.is_file():
        load_dotenv(_p)

import google.generativeai as genai
from PIL import Image

from langchain_chroma import Chroma
from langchain_core.prompts import PromptTemplate
from embeddings_config import RAG_EMBEDDING_DISPLAY_NAME, get_rag_embeddings
from utils_common import unique_doc_filename_stem
from langchain.retrievers import EnsembleRetriever
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document

import base64
import shutil


def page_num_from_image_basename(basename: str):
    """
    이미지 파일명에서 해당 페이지(텍스트 파일명과 맞는 1-based 페이지 번호)를 추출합니다.
    """
    stem = os.path.splitext(basename)[0]
    parts = stem.split("_")
    if len(parts) >= 2:
        a, b = parts[-2], parts[-1]
        if a.isdigit() and b.isdigit():
            return int(a)
    if len(parts) >= 1 and parts[0].isdigit():
        return int(parts[0])
    return None


def doc_stem_from_texts_folder(texts_folder: str) -> str:
    """
    텍스트 추출 폴더에 맞는 PDF 스템
    """
    texts_folder = os.path.normpath(texts_folder)
    base = os.path.basename(texts_folder)
    parent = os.path.dirname(texts_folder)
    if base == "extracted_texts":
        return os.path.basename(parent)
    if base.endswith("_texts"):
        return base[: -len("_texts")]
    return base.replace("_texts", "")


def reasoning_file_path_from_classified_image(image_path: str) -> str:
    """
    분류 근거 파일 경로 반환
    """
    p = os.path.normpath(image_path)
    parent = os.path.dirname(p)
    llm_root = os.path.dirname(parent)
    stem = os.path.splitext(os.path.basename(p))[0]
    return os.path.join(llm_root, "reasoning", f"{stem}.txt")


def compact_reasoning_for_rag_context(reasoning_file_text: str) -> str:
    """
    reasoning 파일에서 컨텍스트용 핵심 정보만 추출
    """
    raw = (reasoning_file_text or "").strip()
    if not raw:
        return ""

    def _from_obj(obj: dict) -> str | None:
        if not isinstance(obj, dict):
            return None
        r = (obj.get("reasoning") or "").strip()
        k = obj.get("key_indicators")
        if isinstance(k, list):
            k_str = ", ".join(str(x) for x in k)
        elif k is not None:
            k_str = str(k).strip()
        else:
            k_str = ""
        if not r and not k_str:
            return None
        parts = []
        if r:
            parts.append(f"reasoning:\n{r}")
        if k_str:
            parts.append(f"key_indicators:\n{k_str}")
        return "\n\n".join(parts)

    def _first_balanced_json(s: str):
        start = s.find("{")
        if start < 0:
            return None
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(s)):
            ch = s[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(s[start : i + 1])
                    except json.JSONDecodeError:
                        return None
        return None

    for m in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", raw):
        inner = (m.group(1) or "").strip()
        obj = _first_balanced_json(inner)
        if isinstance(obj, dict):
            out = _from_obj(obj)
            if out:
                return out

    obj = _first_balanced_json(raw)
    if isinstance(obj, dict):
        out = _from_obj(obj)
        if out:
            return out

    m = re.search(
        r"분류 근거 \(Reasoning\)\s*\n=+\s*\n+(.*?)(?=^\s*주요 키워드\s*:|\Z)",
        raw,
        re.MULTILINE | re.DOTALL,
    )
    reasoning_part = (m.group(1).strip() if m else "").strip()
    if reasoning_part and ("```json" in reasoning_part or "```" in reasoning_part):
        inner = compact_reasoning_for_rag_context(reasoning_part)
        if inner:
            return inner

    km = re.search(r"^\s*주요 키워드\s*:\s*(.+)$", raw, re.MULTILINE)
    key_part = km.group(1).strip() if km else ""

    parts = []
    if reasoning_part:
        parts.append(f"reasoning:\n{reasoning_part}")
    if key_part:
        parts.append(f"key_indicators:\n{key_part}")
    if parts:
        return "\n\n".join(parts)

    return ""


def _repo_root_for_logs() -> str:
    return str(Path(__file__).resolve().parent.parent.parent)


def _rag_trace_log(message: str) -> None:
    """모든 이미지 RAG 처리 시 콘솔 + 3_RESULT/logs/rag_debug.log 에 상세 로그."""
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] [RAG-Gemini] {message}"
    print(line)
    try:
        log_dir = os.path.join(_repo_root_for_logs(), "3_RESULT", "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "rag_debug_gemini.log")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def get_gemini_api_key() -> str:
    """환경 변수에서 Gemini API 키 가져오기.

    Google 공식 예제·일부 설정 파일에서는 ``GOOGLE_API_KEY`` 이름을 쓰기도 하므로
    ``GEMINI_API_KEY``가 없으면 ``GOOGLE_API_KEY``를 동일하게 사용합니다.
    """
    api_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        raise ValueError(
            "Gemini API 키가 없습니다. 아래 중 하나로 설정하세요.\n"
            "  - 저장소 루트 `.env` 또는 `2_CODE/config.env`에 "
            "`GEMINI_API_KEY=...` 또는 `GOOGLE_API_KEY=...`\n"
            "  - 실행 시 `--api-key` 옵션"
        )
    return api_key


def get_gemini_model_name() -> str:
    """환경 변수에서 Gemini 모델명 가져오기 (기본값: gemini-2.0-flash)"""
    return os.environ.get("GEMINI_MODEL", "gemini-2.0-flash").strip()


class RAGSystemGemini:
    def __init__(self, chroma_db_path: str, gemini_api_key: str = None):
        print("RAG 시스템 초기화 중 (Gemini)...")
        self.chroma_db_path = chroma_db_path
        
        self.gemini_api_key = gemini_api_key or get_gemini_api_key()
        self.gemini_model_name = get_gemini_model_name()
        self._initialize_gemini()
        
        self.embeddings = get_rag_embeddings()
        self.vectorstore = self._initialize_vectorstore()
        self.retriever, self.prompt = self._initialize_retriever_and_prompt()
        
        print(f"RAG 시스템 초기화 완료 (Gemini: {self.gemini_model_name}, 임베딩: HuggingFace {RAG_EMBEDDING_DISPLAY_NAME})")

    def _initialize_gemini(self):
        """Gemini API 초기화"""
        print(f"Gemini API 초기화 중... (모델: {self.gemini_model_name})")
        genai.configure(api_key=self.gemini_api_key)
        self.gemini_model = genai.GenerativeModel(self.gemini_model_name)
        print("Gemini API 초기화 완료")

    def _initialize_vectorstore(self):
        path = self.chroma_db_path
        if not os.path.exists(path):
            return None
        try:
            return Chroma(
                persist_directory=path,
                embedding_function=self.embeddings,
            )
        except Exception as exc:
            print(
                "Chroma DB 로드 실패(손상·버전 불일치 가능): "
                f"{exc}\n"
                "기존 폴더를 백업한 뒤 빈 벡터 스토어를 만듭니다. "
                "`2_CODE/vectordb/add_to_chroma.py`로 PDF를 다시 인덱싱하세요."
            )
            backup = f"{path}.bak_corrupt_{int(time.time())}"
            shutil.move(path, backup)
            print(f"백업: {backup}")
            return Chroma.from_documents(
                [],
                embedding=self.embeddings,
                persist_directory=path,
            )

    def _initialize_retriever_and_prompt(self):
        if self.vectorstore:
            print("하이브리드 검색기 초기화 중...")
            all_docs_dict = self.vectorstore.get(include=["metadatas", "documents"])
            all_docs = [
                Document(page_content=content, metadata=meta)
                for content, meta in zip(all_docs_dict["documents"], all_docs_dict["metadatas"])
            ]

            chroma_retriever = self.vectorstore.as_retriever(search_kwargs={"k": 5})

            if not all_docs:
                print(
                    "경고: 벡터 스토어에 문서가 없습니다. RAG 컨텍스트가 비어 있을 수 있습니다. "
                    "add_to_chroma.py로 PDF를 넣어 주세요."
                )
                print("벡터 검색기만 사용합니다 (문서 없음).")
                ensemble_retriever = chroma_retriever
            else:
                bm25_retriever = BM25Retriever.from_documents(all_docs)
                bm25_retriever.k = 5
                ensemble_retriever = EnsembleRetriever(
                    retrievers=[chroma_retriever, bm25_retriever],
                    weights=[0.5, 0.5],
                )
                print("하이브리드 검색기 초기화 완료")
            
            prompt_template = """
당신은 20년 경력의 수석 솔루션 아키텍트입니다. 주어진 시스템 개념도 이미지와 관련 문서를 바탕으로 심층적인 기술 분석 보고서를 작성해야 합니다.

**[입력 정보]**
1. **시스템 개념도 이미지:** 첨부된 이미지를 참고하세요.
2. **관련 문서 컨텍스트:** {context}

**[분석 작업 지시]**
다음 사고 과정(Chain of Thought)에 따라 단계적으로 분석하고 최종 결과물을 생성하세요.

**1단계: 핵심 시스템 분석**
- 먼저, 이미지와 컨텍스트를 종합하여 이 시스템의 핵심 목표와 주요 컴포넌트, 그리고 데이터 흐름을 머릿속으로 파악합니다.
- 이 시스템이 해결하려는 가장 중요한 아키텍처적 과제는 무엇인지 정의합니다.

**2단계: ADR(Architecture Decision Record) 작성**
- 1단계에서 파악한 핵심 과제를 해결하기 위한 가장 중요한 아키텍처 '결정' 사항을 도출합니다.
- 아래의 형식에 맞춰 ADR을 상세히 작성합니다. 각 항목은 시스템의 컴포넌트와 구체적으로 연결되어야 합니다.

**3단계: 잠재적 위험(Risk) 도출**
- 2단계에서 결정된 아키텍처를 기반으로, 시스템 운영 시 발생할 수 있는 잠재적 위험을 최소 5개 이상 식별합니다.
- 위험은 기술적, 운영적, 보안적 관점을 모두 고려해야 합니다.

**4단계: 최종 결과물 생성**
- 위의 2단계와 3단계의 결과물을 종합하여 최종 답변을 한국어로 작성합니다.
- 반드시 아래의 마크다운 형식을 정확히 따라 작성하세요.

---

**[최종 결과물 형식]**

# 🏗️ 아키텍처 분석 보고서

## 📋 ADR (Architecture Decision Record)

### ADR-001: [결정 사항 제목]

| 항목 | 내용 |
|------|------|
| **상황(Context)** | 시스템이 직면한 문제나 아키텍처적 과제를 구체적으로 설명 |
| **결정(Decision)** | 내린 구체적인 아키텍처 결정 사항 |
| **근거(Rationale)** | 이 결정을 내린 기술적, 논리적 근거 |
| **결과(Consequences)** | 이 결정으로 인한 긍정적/부정적 결과 |
| **트레이드오프(Trade-offs)** | 얻는 장점과 감수해야 할 단점 |

---

## ⚠️ 잠재적 위험 분석

### 1. [위험명]
- **설명:** 위험이 발생하는 구체적인 시나리오
- **심각도:** 🔴 High / 🟡 Medium / 🟢 Low
- **발생 가능성:** 🔴 High / 🟡 Medium / 🟢 Low
- **대응 방안:** 위험을 완화하거나 제거하기 위한 구체적인 조치

### 2. [위험명]
- **설명:** 위험이 발생하는 구체적인 시나리오
- **심각도:** 🔴 High / 🟡 Medium / 🟢 Low
- **발생 가능성:** 🔴 High / 🟡 Medium / 🟢 Low
- **대응 방안:** 위험을 완화하거나 제거하기 위한 구체적인 조치

### 3. [위험명]
- **설명:** 위험이 발생하는 구체적인 시나리오
- **심각도:** 🔴 High / 🟡 Medium / 🟢 Low
- **발생 가능성:** 🔴 High / 🟡 Medium / 🟢 Low
- **대응 방안:** 위험을 완화하거나 제거하기 위한 구체적인 조치

### 4. [위험명]
- **설명:** 위험이 발생하는 구체적인 시나리오
- **심각도:** 🔴 High / 🟡 Medium / 🟢 Low
- **발생 가능성:** 🔴 High / 🟡 Medium / 🟢 Low
- **대응 방안:** 위험을 완화하거나 제거하기 위한 구체적인 조치

### 5. [위험명]
- **설명:** 위험이 발생하는 구체적인 시나리오
- **심각도:** 🔴 High / 🟡 Medium / 🟢 Low
- **발생 가능성:** 🔴 High / 🟡 Medium / 🟢 Low
- **대응 방안:** 위험을 완화하거나 제거하기 위한 구체적인 조치

---

**중요:** 위의 형식을 정확히 따라 작성하고, 각 섹션의 번호와 이모지를 포함하여 가독성을 높이세요. 서론이나 부가적인 설명 없이 바로 결과물만 제시하세요.
"""
            
            prompt = PromptTemplate(
                template=prompt_template,
                input_variables=["context"]
            )
            return ensemble_retriever, prompt
        return None, None

    def _load_page_text_from_extracted(self, image_path, texts_folder):
        """extracted_texts 의 텍스트 파일 로드"""
        base = os.path.basename(image_path)
        page_num = page_num_from_image_basename(base)
        if page_num is None:
            print(f"경고: {base}에서 페이지 번호를 추출할 수 없습니다.")
            _rag_trace_log(
                f"[_load_page_text] image_path={image_path} → 페이지 번호 추출 실패"
            )
            return ""

        doc_prefix = doc_stem_from_texts_folder(texts_folder)
        text_file = os.path.join(texts_folder, f"{doc_prefix}_{page_num}.txt")

        _rag_trace_log(f"[_load_page_text] image_path={image_path}")
        _rag_trace_log(
            f"[_load_page_text] page_num={page_num} doc_prefix={doc_prefix!r} "
            f"text_file={text_file} exists={os.path.exists(text_file)}"
        )

        if os.path.exists(text_file):
            with open(text_file, "r", encoding="utf-8") as f:
                content = f.read()
            _rag_trace_log(f"[_load_page_text] 페이지 텍스트 길이={len(content)}")
            return content

        _rag_trace_log(f"[_load_page_text] 텍스트 파일 없음: {text_file}")
        return ""

    def get_supplementary_text(self, image_path, texts_folder):
        """
        ADR 컨텍스트용 보조 텍스트: reasoning 파일 우선, 없으면 같은 PDF 페이지 텍스트
        """
        rp = reasoning_file_path_from_classified_image(image_path)
        _rag_trace_log(
            f"[get_supplementary] reasoning_path={rp} exists={os.path.exists(rp)}"
        )
        if os.path.isfile(rp):
            with open(rp, "r", encoding="utf-8") as f:
                content = f.read()
            compact = compact_reasoning_for_rag_context(content)
            _rag_trace_log(
                f"[get_supplementary] reasoning 원본={len(content)}자 → compact={len(compact)}자"
            )
            return compact, "reasoning"

        _rag_trace_log(
            "[get_supplementary] reasoning 없음 → extracted_texts 페이지 텍스트로 폴백"
        )
        page = self._load_page_text_from_extracted(image_path, texts_folder)
        if page:
            return page, "page"
        return "", "none"

    def get_related_text(self, image_path, texts_folder):
        """하위 호환: 보조 텍스트 문자열만 반환."""
        text, _ = self.get_supplementary_text(image_path, texts_folder)
        return text

    def _call_gemini_with_image(self, prompt_text: str, image_path: str, timeout_sec: int = 300) -> str:
        """Gemini API를 사용하여 이미지와 텍스트를 함께 처리"""
        try:
            img = Image.open(image_path)
            
            response = self.gemini_model.generate_content(
                [prompt_text, img],
                generation_config=genai.types.GenerationConfig(
                    temperature=0.2,
                    max_output_tokens=8192,
                ),
                request_options={"timeout": timeout_sec}
            )
            
            if response.text:
                return response.text
            return ""
        except Exception as e:
            _rag_trace_log(f"[Gemini API Error] {str(e)}")
            raise

    def process_image(self, image_path, texts_folder, result_dir=None):
        print(f"\n이미지 처리 시작: {os.path.basename(image_path)}")
        
        total_start_time = time.time()
        
        self.llm_display = f"Gemini ({self.gemini_model_name})"
        self.embedding_display = f"HuggingFace ({RAG_EMBEDDING_DISPLAY_NAME})"

        if not os.path.exists(image_path):
            print(f"이미지 파일이 존재하지 않습니다: {image_path}")
            return "이미지 파일을 찾을 수 없습니다."
        
        print("reasoning / 페이지 텍스트 로딩 중...")
        supplementary_text, supp_source = self.get_supplementary_text(
            image_path, texts_folder
        )
        print("보조 텍스트 로딩 완료")
        
        if self.retriever and self.prompt:
            print("RAG 처리 중... (Gemini API 호출)")
            try:
                search_start_time = time.time()
                
                image_name = os.path.basename(image_path)
                folder_name = os.path.basename(os.path.dirname(image_path))
                
                if "1_시스템개념도" in folder_name:
                    search_query = "시스템 개념도, 아키텍처, 시스템 구조"
                elif "2_시스템구성도" in folder_name:
                    search_query = "시스템 구성도, 컴포넌트, 시스템 구성요소"
                else:
                    search_query = "시스템 문서, 기술 문서"
                
                print("하이브리드 검색으로 관련 문서 검색 중...")
                relevant_docs = self.retriever.invoke(search_query)
                print("관련 문서 검색 완료")

                _rag_trace_log(f"[process_image] image={os.path.basename(image_path)}")
                _rag_trace_log(f"[process_image] search_query={search_query!r}")
                _rag_trace_log(f"[process_image] 검색된 문서 개수={len(relevant_docs)}")

                search_time = time.time() - search_start_time

                retrieved_context = "\n".join([doc.page_content for doc in relevant_docs])

                if supp_source == "reasoning":
                    supp_label = "이미지 분류 근거 (reasoning)"
                elif supp_source == "page":
                    supp_label = "현재 페이지 텍스트 (reasoning 파일 없음)"
                else:
                    supp_label = "참고 텍스트 없음"

                ctx_only = (
                    f"검색된 관련 문서:\n{retrieved_context}\n\n{supp_label}:\n{supplementary_text}"
                )
                
                prompt_text = self.prompt.format(context=ctx_only)
                
                _rag_trace_log(
                    f"[process_image] LLM에 넣는 context(검색+보조텍스트) 길이={len(ctx_only)}"
                )

                llm_start_time = time.time()

                result = self._call_gemini_with_image(
                    prompt_text,
                    image_path,
                    timeout_sec=300,
                )
                
                llm_time = time.time() - llm_start_time
                total_time = time.time() - total_start_time
                
                print("RAG 처리 완료")
                
                if result_dir:
                    try:
                        os.makedirs(result_dir, exist_ok=True)
                        doc_name = doc_stem_from_texts_folder(texts_folder)
                        image_name_without_ext = os.path.splitext(image_name)[0]
                        embedding_short = "gemini"
                        file_stem = unique_doc_filename_stem(doc_name, image_name_without_ext)
                        result_file = os.path.join(result_dir, f"{file_stem}_{embedding_short}.md")
                        
                        with open(result_file, 'w', encoding='utf-8') as f:
                            f.write(f"# 이미지 분석 결과\n\n")
                            f.write(f"**이미지:** {image_name}\n")
                            f.write(f"**사용된 LLM:** {self.llm_display}\n")
                            f.write(f"**사용된 임베딩 모델:** {self.embedding_display}\n")
                            f.write(f"**벡터 검색 시간:** {search_time:.2f}초\n")
                            f.write(f"**LLM 처리 시간:** {llm_time:.2f}초\n")
                            f.write(f"**전체 처리 시간:** {total_time:.2f}초\n\n")
                            f.write("---\n\n")
                            f.write(result)
                        
                        print(f"\n분석 결과가 {result_file}에 저장되었습니다.")
                    except Exception as e:
                        print(f"결과 저장 중 오류 발생: {str(e)}")
                
                return result
            except Exception as e:
                print(f"RAG 처리 중 오류 발생: {str(e)}")
                return f"RAG 처리 중 오류가 발생했습니다: {str(e)}"
        return "검색기가 초기화되지 않았습니다."


def list_images_in_folder(folder_path: str) -> list:
    """폴더 내 이미지 파일 목록 반환"""
    if not os.path.exists(folder_path):
        return []
    
    image_extensions = {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp'}
    images = []
    
    for root, dirs, files in os.walk(folder_path):
        for f in files:
            if os.path.splitext(f)[1].lower() in image_extensions:
                images.append(os.path.join(root, f))
    
    return sorted(images)


def interactive_image_selection(images_folder: str) -> str:
    """대화형으로 이미지 선택"""
    concept_folder = os.path.join(images_folder, "1_시스템개념도")
    if os.path.exists(concept_folder):
        images = list_images_in_folder(concept_folder)
        search_folder = concept_folder
    else:
        images = list_images_in_folder(images_folder)
        search_folder = images_folder
    
    if not images:
        print(f"선택 가능한 이미지가 없습니다: {search_folder}")
        return None
    
    print(f"\n{'='*60}")
    print(f"이미지 폴더: {search_folder}")
    print(f"{'='*60}")
    print("\n사용 가능한 이미지 목록:")
    
    for idx, img_path in enumerate(images, 1):
        rel_path = os.path.relpath(img_path, search_folder)
        print(f"  {idx}. {rel_path}")
    
    print(f"\n  0. 종료")
    print(f"{'='*60}")
    
    while True:
        try:
            choice = input("\n처리할 이미지 번호를 선택하세요: ").strip()
            if not choice:
                continue
            
            choice_num = int(choice)
            if choice_num == 0:
                return None
            
            if 1 <= choice_num <= len(images):
                return images[choice_num - 1]
            
            print(f"1-{len(images)} 사이의 번호를 입력하세요.")
        except ValueError:
            print("숫자를 입력해주세요.")
        except (EOFError, KeyboardInterrupt):
            print("\n종료합니다.")
            return None


def parse_args():
    parser = argparse.ArgumentParser(
        description="Gemini API를 사용한 RAG 기반 이미지 분석",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
사용 예시:
  # 특정 이미지 직접 분석
  python rag_module_gemini.py --image "path/to/image.png" --texts "path/to/texts"
  
  # 폴더에서 이미지 선택 (대화형)
  python rag_module_gemini.py --images-folder "path/to/images" --texts "path/to/texts"
  
  # API 키 직접 지정
  python rag_module_gemini.py --image "image.png" --texts "texts" --api-key "your_key"
"""
    )
    
    parser.add_argument(
        "--image", "-i",
        type=str,
        help="분석할 이미지 파일 경로 (직접 지정 모드)"
    )
    
    parser.add_argument(
        "--images-folder", "-f",
        type=str,
        help="이미지가 있는 폴더 경로 (대화형 선택 모드)"
    )
    
    parser.add_argument(
        "--texts", "-t",
        type=str,
        required=True,
        help="텍스트 추출 폴더 경로 (필수)"
    )
    
    parser.add_argument(
        "--api-key", "-k",
        type=str,
        help="Gemini API 키 (미지정시 GEMINI_API_KEY 환경변수 사용)"
    )
    
    parser.add_argument(
        "--model", "-m",
        type=str,
        default=None,
        help="Gemini 모델명 (기본값: gemini-2.0-flash)"
    )
    
    parser.add_argument(
        "--output", "-o",
        type=str,
        default=None,
        help="결과 저장 디렉토리 (기본값: 3_RESULT/batch_results/gemini_embedding)"
    )
    
    return parser.parse_args()


def main():
    args = parse_args()
    
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    result_base_dir = args.output or os.path.join(repo_root, "3_RESULT", "batch_results", "gemini_embedding")
    chroma_db_path = os.path.join(repo_root, "5_DB", "chroma_db_hf")
    
    if args.model:
        os.environ["GEMINI_MODEL"] = args.model
    
    if args.api_key:
        os.environ["GEMINI_API_KEY"] = args.api_key
    
    if not os.path.exists(args.texts):
        print(f"텍스트 폴더가 존재하지 않습니다: {args.texts}")
        return
    
    if args.image:
        if not os.path.exists(args.image):
            print(f"이미지 파일이 존재하지 않습니다: {args.image}")
            return
        selected_image = args.image
    elif args.images_folder:
        if not os.path.exists(args.images_folder):
            print(f"이미지 폴더가 존재하지 않습니다: {args.images_folder}")
            return
        selected_image = interactive_image_selection(args.images_folder)
        if not selected_image:
            print("이미지가 선택되지 않았습니다. 종료합니다.")
            return
    else:
        print("--image 또는 --images-folder 중 하나를 지정해야 합니다.")
        return
    
    print(f"\n선택된 이미지: {selected_image}")
    print(f"텍스트 폴더: {args.texts}")
    print(f"결과 저장 위치: {result_base_dir}")
    print("="*60)
    
    try:
        rag_system = RAGSystemGemini(chroma_db_path)
        
        result = rag_system.process_image(
            selected_image,
            args.texts,
            result_dir=result_base_dir
        )
        
        print("\n" + "="*60)
        print("분석 완료!")
        print("="*60)
        
    except ValueError as e:
        print(f"\n오류: {e}")
        print("\n로드되는 설정 파일(있으면 순서대로):")
        print(f"  - {_doc_pipeline_env}")
        print(f"  - {_code_env}")
        print(f"  - {_repo_env}")
    except Exception as e:
        print(f"\n처리 중 오류 발생: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
