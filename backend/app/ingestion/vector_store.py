"""Qdrant vector store integration with workspace isolation and idempotent indexing."""

import threading
import uuid
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels

from app.config import get_settings
from app.core.logging import get_logger
from app.ingestion.chunker import ChunkData

logger = get_logger(__name__)

DENSE_VECTOR_NAME = "dense"

_CLIENT_SINGLETON: Optional[QdrantClient] = None
_CLIENT_LOCK = threading.Lock()


def get_qdrant_client() -> QdrantClient:
    """Return a thread-safe singleton Qdrant client using remote URL or local disk path."""
    global _CLIENT_SINGLETON
    if _CLIENT_SINGLETON is None:
        with _CLIENT_LOCK:
            if _CLIENT_SINGLETON is None:
                settings = get_settings()
                if settings.qdrant_url:
                    _CLIENT_SINGLETON = QdrantClient(
                        url=settings.qdrant_url,
                        api_key=settings.qdrant_api_key or None,
                        timeout=30,
                    )
                else:
                    settings.ensure_local_dirs()
                    _CLIENT_SINGLETON = QdrantClient(path=settings.qdrant_path)
    return _CLIENT_SINGLETON


def close_qdrant_client() -> None:
    """Close the singleton Qdrant client cleanly on server shutdown/reload."""
    global _CLIENT_SINGLETON
    with _CLIENT_LOCK:
        if _CLIENT_SINGLETON is not None:
            try:
                _CLIENT_SINGLETON.close()
            except Exception:
                pass
            _CLIENT_SINGLETON = None


def chunk_point_id(chunk_id: str) -> str:
    """Deterministic UUIDv5 point ID for idempotent Qdrant upserts."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, chunk_id))


class QdrantVectorStore:
    """Manages Qdrant collection schema, idempotent upserts, and workspace-scoped deletions."""

    def __init__(
        self,
        client: Optional[QdrantClient] = None,
        collection_name: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.client = client or get_qdrant_client()
        self.collection_name = collection_name or settings.qdrant_collection_name

    def ensure_collection(self, vector_size: int) -> None:
        """Create the collection and payload indexes if they do not exist."""
        collections = {c.name for c in self.client.get_collections().collections}
        if self.collection_name not in collections:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config={
                    DENSE_VECTOR_NAME: qmodels.VectorParams(
                        size=vector_size,
                        distance=qmodels.Distance.COSINE,
                    )
                },
            )
            if get_settings().qdrant_url:
                for field_name in ("workspace_id", "document_id"):
                    try:
                        self.client.create_payload_index(
                            collection_name=self.collection_name,
                            field_name=field_name,
                            field_schema=qmodels.PayloadSchemaType.KEYWORD,
                        )
                    except Exception:
                        pass
            return

        info = self.client.get_collection(self.collection_name)
        vectors_cfg = info.config.params.vectors
        if isinstance(vectors_cfg, dict) and DENSE_VECTOR_NAME in vectors_cfg:
            existing_size = vectors_cfg[DENSE_VECTOR_NAME].size
            if existing_size != vector_size:
                raise ValueError(
                    f"Qdrant collection '{self.collection_name}' expects dimension {existing_size}, "
                    f"but current embedding model outputs {vector_size}. Re-index or recreate collection."
                )

    def upsert_chunks(
        self,
        chunks: List[ChunkData],
        vectors: List[List[float]],
        embedding_model: str,
        original_filename: str = "",
        doc_title: str = "",
        batch_size: int = 64,
    ) -> int:
        """Idempotently upsert embedded chunks into Qdrant."""
        if not chunks:
            return 0
        if len(chunks) != len(vectors):
            raise ValueError("Chunks and vectors lengths do not match")

        self.ensure_collection(vector_size=len(vectors[0]))

        points: List[qmodels.PointStruct] = []
        for chunk, vector in zip(chunks, vectors):
            payload: Dict[str, Any] = {
                "chunk_id": chunk.chunk_id,
                "document_id": chunk.document_id,
                "workspace_id": chunk.workspace_id,
                "page_number": chunk.page_number,
                "page_end": chunk.page_end,
                "section_title": chunk.section_title,
                "chunk_index": chunk.chunk_index,
                "text": chunk.text,
                "content_hash": chunk.content_hash,
                "is_ocr": chunk.is_ocr,
                "embedding_model": embedding_model,
                "original_filename": original_filename,
                "document_title": doc_title or original_filename,
                "page_segments": chunk.page_segments,
            }
            points.append(
                qmodels.PointStruct(
                    id=chunk_point_id(chunk.chunk_id),
                    vector={DENSE_VECTOR_NAME: vector},
                    payload=payload,
                )
            )

        for start in range(0, len(points), batch_size):
            self.client.upsert(
                collection_name=self.collection_name,
                points=points[start : start + batch_size],
                wait=True,
            )

        return len(points)

    def delete_document_chunks(self, workspace_id: str, document_id: str) -> None:
        """Delete all vectors belonging to a specific document within a workspace."""
        collections = {c.name for c in self.client.get_collections().collections}
        if self.collection_name not in collections:
            return

        doc_filter = qmodels.Filter(
            must=[
                qmodels.FieldCondition(
                    key="workspace_id", match=qmodels.MatchValue(value=workspace_id)
                ),
                qmodels.FieldCondition(
                    key="document_id", match=qmodels.MatchValue(value=document_id)
                ),
            ]
        )
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=qmodels.FilterSelector(filter=doc_filter),
            wait=True,
        )

    def count_document_chunks(self, workspace_id: str, document_id: str) -> int:
        collections = {c.name for c in self.client.get_collections().collections}
        if self.collection_name not in collections:
            return 0
        doc_filter = qmodels.Filter(
            must=[
                qmodels.FieldCondition(
                    key="workspace_id", match=qmodels.MatchValue(value=workspace_id)
                ),
                qmodels.FieldCondition(
                    key="document_id", match=qmodels.MatchValue(value=document_id)
                ),
            ]
        )
        return int(
            self.client.count(
                collection_name=self.collection_name, count_filter=doc_filter, exact=True
            ).count
        )
