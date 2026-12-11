import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# ui/배치 스크립트 없이 rag_module만 import되는 경우에도 경로 통일
_code_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_code_root / "core"))
from code_paths import setup_project_paths

setup_project_paths()

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "config.env"))  # config.env 파일 로드

from langchain_chroma import Chroma
from langchain_ollama import OllamaLLM
from langchain_core.prompts import PromptTemplate
from embeddings_config import RAG_EMBEDDING_DISPLAY_NAME, get_rag_embeddings
from utils_common import unique_doc_filename_stem
# -- 추가된 라이브러리 --
from langchain.retrievers import EnsembleRetriever
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document
# --------------------

import base64
import shutil


def page_num_from_image_basename(basename: str):
    """
    이미지 파일명에서 해당 페이지(텍스트 파일명과 맞는 1-based 페이지 번호)를 추출합니다.

    - pdf_image_extractor_scanned: ``{pdf_stem}_{page}_{img_index}.png`` (pdf_stem에 _ 포함 가능)
    - pdf_image_extractor (app.py): ``{page}_{img_index}.png`` (첫 토큰이 페이지)

    반환: 페이지 번호(int) 또는 추출 실패 시 None.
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
    텍스트 추출 폴더에 맞는 PDF 스템 (파일명: ``{stem}_{page}.txt``, pdf_text_extractor.py).

    - ``.../<stem>/extracted_texts/`` → stem은 상위 폴더명 (batch·app_vision)
    - ``.../{stem}_texts/`` (추출기 기본 출력) → 폴더명에서 ``_texts`` 제거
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
    classify_image_vlm / classify_helpers: 분류 근거는
    ``classified_images/<LLM>/reasoning/<이미지파일stem>.txt`` 에 저장된다.
    이미지 경로: ``.../<LLM>/1_시스템개념도|2_시스템구성도|.../파일.png``
    """
    p = os.path.normpath(image_path)
    parent = os.path.dirname(p)
    llm_root = os.path.dirname(parent)
    stem = os.path.splitext(os.path.basename(p))[0]
    return os.path.join(llm_root, "reasoning", f"{stem}.txt")


def compact_reasoning_for_rag_context(reasoning_file_text: str) -> str:
    """
    reasoning 저장본 전체가 아니라 JSON/저장 형식에서
    ``reasoning`` 과 ``key_indicators`` 필드만 LLM 컨텍스트용으로 묶는다.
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

    # 1) ```json ... ``` 블록 (중첩 JSON 대비: fence 안에서 균형 중괄호로 파싱)
    for m in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", raw):
        inner = (m.group(1) or "").strip()
        obj = _first_balanced_json(inner)
        if isinstance(obj, dict):
            out = _from_obj(obj)
            if out:
                return out

    # 2) 본문에 포함된 첫 JSON 객체
    obj = _first_balanced_json(raw)
    if isinstance(obj, dict):
        out = _from_obj(obj)
        if out:
            return out

    # 3) classify_helpers 저장 형식 (헤더 + 주요 키워드 줄)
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
    line = f"[{ts}] [RAG] {message}"
    print(line)
    try:
        log_dir = os.path.join(_repo_root_for_logs(), "3_RESULT", "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "rag_debug.log")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# PromptTemplate 의 {image} 슬롯: base64는 넣지 않고 Ollama /api/chat 의 images 로만 전달
_OLLAMA_CHAT_IMAGE_SLOT = (
    "이 요청의 `images` 필드에 base64로 첨부된 이미지가 시스템 개념도입니다. "
    "본문 텍스트에는 그림 데이터가 없으므로 첨부 이미지를 반드시 참고하세요."
)


def _ollama_base_url() -> str:
    u = (os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").strip()
    if not u.startswith("http://") and not u.startswith("https://"):
        u = "http://" + u
    return u.rstrip("/")


def _ollama_chat_invoke(
    model: str,
    user_text: str,
    images_b64: list[str],
    *,
    timeout_sec: int = 300,
) -> str:
    """POST /api/chat (stream=false). 멀티모달 이미지는 messages[].images."""
    url = _ollama_base_url() + "/api/chat"
    payload = {
        "model": model,
        "messages": [
            {"role": "user", "content": user_text, "images": images_b64}
        ],
        "stream": False,
    }
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=raw,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama HTTP {e.code}: {err_body}") from e

    msg = body.get("message") or {}
    content = msg.get("content")
    if content is None:
        return ""
    return content if isinstance(content, str) else str(content)


class RAGSystem:
    def __init__(self, chroma_db_path):
        print("RAG 시스템 초기화 중...")
        self.chroma_db_path = chroma_db_path
        
        # 허깅페이스 임베딩 (vectordb 스크립트·embeddings_config와 동일)
        self.embeddings = get_rag_embeddings()
        
        self.vectorstore = self._initialize_vectorstore()
        # -- 변경된 부분: 초기화 메서드 호출 --
        self.retriever, self.prompt = self._initialize_retriever_and_prompt()
        # ---------------------------------
        print(f"RAG 시스템 초기화 완료 (임베딩: HuggingFace {RAG_EMBEDDING_DISPLAY_NAME})")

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
            print("LLM 모델 로딩 중...")
            # config_models 사용
            try:
                from config_models import get_ollama_model
                model_name = get_ollama_model('gemma', 'gemma4:12b')
            except ImportError:
                model_name = "gemma4:12b"
            
            self.llm = OllamaLLM(model=model_name, timeout=300)
            print("LLM 모델 로딩 완료")
            
            # --- 하이브리드 검색기(EnsembleRetriever) 설정 시작 ---
            print("하이브리드 검색기 초기화 중...")
            # 1. ChromaDB에서 모든 문서를 가져와 LangChain Document 형식으로 변환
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
            # --- 하이브리드 검색기 설정 종료 ---
            
            # --- 단계적 사고(Chain-of-Thought) 프롬프트 설정 시작 ---
            prompt_template = """
당신은 20년 경력의 수석 솔루션 아키텍트입니다. 주어진 시스템 개념도 이미지와 관련 문서를 바탕으로 심층적인 기술 분석 보고서를 작성해야 합니다.

**[입력 정보]**
1. **시스템 개념도 이미지:** {image}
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
            # --- 단계적 사고(Chain-of-Thought) 프롬프트 설정 종료 ---
            
            prompt = PromptTemplate(
                template=prompt_template,
                input_variables=["image", "context"]
            )
            return ensemble_retriever, prompt
        return None, None
    # ------------------------------------------

    def _load_page_text_from_extracted(self, image_path, texts_folder):
        """extracted_texts 의 ``{PDF스템}_{페이지}.txt`` (pdf_text_extractor)."""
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
            _rag_trace_log(
                f"[_load_page_text] 페이지 텍스트 미리보기(앞 1500자):\n{content[:1500]}"
            )
            return content

        _rag_trace_log(f"[_load_page_text] 텍스트 파일 없음: {text_file}")
        return ""

    def get_supplementary_text(self, image_path, texts_folder):
        """
        ADR 컨텍스트용 보조 텍스트: **reasoning 파일 우선**, 없으면 **같은 PDF 페이지 텍스트**.
        reasoning 파일이 있으면 전체가 아니라 JSON/저장 형식에서
        ``reasoning``·``key_indicators`` 만 ``compact_reasoning_for_rag_context`` 로 압축해 넣는다.
        경로: ``classified_images/<LLM>/reasoning/<이미지stem>.txt`` (classify_helpers.save_reasoning_file)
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
            _rag_trace_log(
                f"[get_supplementary] reasoning(compact) 미리보기(앞 1500자):\n{compact[:1500]}"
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

    def process_image(self, image_path, texts_folder, llm_model=None, llm_display=None, embedding_display=None, result_dir=None):
        print(f"\n이미지 처리 시작: {os.path.basename(image_path)}")
        
        total_start_time = time.time()

        ollama_model_name = "gemma4:12b"
        if llm_model is not None:
            print(f"선택된 LLM: {llm_model}")
            # config_models 사용
            try:
                from config_models import get_ollama_model
                model_name = get_ollama_model(llm_model, 'gemma4:12b')
            except ImportError:
                model_map = {
                    'gemma': 'gemma4:12b',
                    'qwen': 'qwen3.5:9b',
                    'llama': 'llama3.2-vision',
                    'ministral': 'ministral-3:14b',
                }
                model_name = model_map.get(llm_model, "gemma4:12b")

            ollama_model_name = model_name
            self.llm = OllamaLLM(model=model_name, timeout=300)
        elif hasattr(self, "llm") and self.llm is not None:
            ollama_model_name = getattr(self.llm, "model", None) or ollama_model_name
        
        self.llm_display = llm_display or llm_model or "gemma"
        self.embedding_display = embedding_display or "huggingface"

        try:
            with open(image_path, 'rb') as f:
                image_data = f.read()
                image_base64 = base64.b64encode(image_data).decode('utf-8')
        except Exception as e:
            print(f"이미지 파일 읽기 실패: {str(e)}")
            return "이미지 파일을 읽을 수 없습니다."
        
        print("reasoning / 페이지 텍스트 로딩 중...")
        supplementary_text, supp_source = self.get_supplementary_text(
            image_path, texts_folder
        )
        print("보조 텍스트 로딩 완료")
        
        if hasattr(self, 'llm') and self.retriever and self.prompt:
            print("RAG 처리 중... (최대 5분 소요)")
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
                # -- 변경된 부분: ensemble_retriever 사용 --
                relevant_docs = self.retriever.invoke(search_query)
                # ----------------------------------------
                print("관련 문서 검색 완료")

                _rag_trace_log(f"[process_image] image={os.path.basename(image_path)}")
                _rag_trace_log(f"[process_image] search_query={search_query!r}")
                _rag_trace_log(f"[process_image] 검색된 문서 개수={len(relevant_docs)}")
                for i, doc in enumerate(relevant_docs):
                    meta = getattr(doc, "metadata", None) or {}
                    prev = (doc.page_content or "")[:600]
                    _rag_trace_log(
                        f"[process_image] retrieved[{i}] metadata={meta} "
                        f"len={len(doc.page_content or '')} preview={prev!r}"
                    )

                search_time = time.time() - search_start_time

                retrieved_context = "\n".join([doc.page_content for doc in relevant_docs])

                _rag_trace_log(
                    f"[process_image] retrieved_context 총 길이={len(retrieved_context)} "
                    f"| supplementary({supp_source}) 길이={len(supplementary_text)}"
                )

                if supp_source == "reasoning":
                    supp_label = "이미지 분류 근거 (reasoning)"
                elif supp_source == "page":
                    supp_label = "현재 페이지 텍스트 (reasoning 파일 없음)"
                else:
                    supp_label = "참고 텍스트 없음"

                ctx_only = (
                    f"검색된 관련 문서:\n{retrieved_context}\n\n{supp_label}:\n{supplementary_text}"
                )
                user_text = self.prompt.format(
                    image=_OLLAMA_CHAT_IMAGE_SLOT,
                    context=ctx_only,
                )
                _rag_trace_log(
                    f"[process_image] LLM에 넣는 context(검색+보조텍스트) 길이={len(ctx_only)}"
                )
                _rag_trace_log(
                    f"[process_image] 사용자 텍스트 프롬프트 길이(Ollama images 제외)={len(user_text)}"
                )

                llm_start_time = time.time()

                result = _ollama_chat_invoke(
                    ollama_model_name,
                    user_text,
                    [image_base64],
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
                        embedding_short = self.embedding_display.lower().replace(' ', '_').replace('(', '').replace(')', '')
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
                return "RAG 처리 중 오류가 발생했습니다."
        return "LLM 또는 검색기가 초기화되지 않았습니다."

def main():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    result_base_dir = os.path.join(repo_root, "3_RESULT", "batch_results", "huggingface_embedding")
    chroma_db_hf_path = os.path.join(repo_root, "5_DB", "chroma_db_hf")
    
    try:
        images_folder = input("이미지가 있는 폴더 경로를 입력하세요: ").strip()
        texts_folder = input("텍스트가 있는 폴더 경로를 입력하세요: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\n입력이 중단되었습니다.")
        return
    
    if not os.path.exists(images_folder) or not os.path.exists(texts_folder):
        print("폴더가 존재하지 않습니다.")
        return
    
    concept_folder = os.path.join(images_folder, "1_시스템개념도")
    if not os.path.exists(concept_folder):
        print(f"1_시스템개념도 폴더가 존재하지 않습니다: {concept_folder}")
        return
        
    available_images = [f for f in os.listdir(concept_folder) if f.endswith(('.png', '.jpg', '.jpeg'))]
    
    if not available_images:
        print("처리할 수 있는 이미지가 없습니다.")
        return
        
    print("\n사용 가능한 이미지 목록 (처리 후 종료하려면 0 입력):")
    for idx, filename in enumerate(available_images, 1):
        print(f"{idx}. {filename}")
    
    while True:
        try:
            choice_input = input("\n처리할 이미지 번호를 선택하세요: ").strip()
            
            if not choice_input:
                print("번호를 입력해주세요.")
                continue
                
            choice = int(choice_input)
            if choice == 0:
                print("프로그램을 종료합니다.")
                break
            
            if 1 <= choice <= len(available_images):
                selected_image = available_images[choice - 1]
                image_path = os.path.join(concept_folder, selected_image)
                
                print(f"\n이미지 {selected_image} 처리 중...")
                print("="*60)
                
                print(f"\n[HuggingFace {RAG_EMBEDDING_DISPLAY_NAME}] 임베딩 모델로 처리 중...")
                
                rag_system = RAGSystem(chroma_db_hf_path)
                
                rag_system.process_image(
                    image_path, 
                    texts_folder, 
                    llm_model="gemma",
                    llm_display="Gemma3:12B",
                    embedding_display=f"HuggingFace ({RAG_EMBEDDING_DISPLAY_NAME})",
                    result_dir=result_base_dir
                )
                
                print(f"[HuggingFace {RAG_EMBEDDING_DISPLAY_NAME}] 처리 완료!")
                print(f"\n분석 결과가 {result_base_dir} 폴더에 저장되었습니다.")
                
                break
            
            else:
                print("유효하지 않은 번호입니다. 다시 선택해주세요.")
        except ValueError:
            print("숫자를 입력해주세요.")
        except (EOFError, KeyboardInterrupt):
            print("\n입력이 중단되었습니다. 프로그램을 종료합니다.")
            break

if __name__ == "__main__":
    main()