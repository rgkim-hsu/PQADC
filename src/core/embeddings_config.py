"""RAG·Chroma 인덱싱에서 동일한 HuggingFace 임베딩 설정 (rag_module과 동일)."""
from __future__ import annotations

from langchain_huggingface import HuggingFaceEmbeddings

# dragonkue: Snowflake Arctic Embed L v2 한국어 튜닝 가중치
RAG_EMBEDDING_MODEL = "dragonkue/snowflake-arctic-embed-l-v2.0-ko"

# UI·로그용 짧은 표기
RAG_EMBEDDING_DISPLAY_NAME = "Arctic Embed KO v2"


def get_rag_embeddings(device: str = "cpu") -> HuggingFaceEmbeddings:
    return HuggingFaceEmbeddings(
        model_name=RAG_EMBEDDING_MODEL,
        model_kwargs={"device": device, "trust_remote_code": True},
    )
