"""Dense semantic retrieval via Qdrant with strict workspace and document filtering."""

from typing import List, Optional

from qdrant_client.http import models as qmodels

from app.ingestion.embeddings import EmbeddingProvider, get_embedding_provider
from app.ingestion.vector_store import DENSE_VECTOR_NAME, QdrantVectorStore
from app.retrieval.models import RetrievedChunk


class DenseSearcher:
    """Performs semantic vector similarity search scoped to an authorized workspace."""

    def __init__(
        self,
        vector_store: Optional[QdrantVectorStore] = None,
        embedder: Optional[EmbeddingProvider] = None,
    ) -> None:
        self.vector_store = vector_store or QdrantVectorStore()
        self._embedder = embedder

    @property
    def embedder(self) -> EmbeddingProvider:
        if self._embedder is None:
            self._embedder = get_embedding_provider()
        return self._embedder

    def search(
        self,
        query: str,
        workspace_id: str,
        top_k: int = 15,
        document_ids: Optional[List[str]] = None,
    ) -> List[RetrievedChunk]:
        if not query.strip() or top_k <= 0:
            return []

        collections = {c.name for c in self.vector_store.client.get_collections().collections}
        if self.vector_store.collection_name not in collections:
            return []

        must_conditions: List[qmodels.Condition] = [
            qmodels.FieldCondition(key="workspace_id", match=qmodels.MatchValue(value=workspace_id))
        ]
        if document_ids:
            must_conditions.append(
                qmodels.FieldCondition(key="document_id", match=qmodels.MatchAny(any=document_ids))
            )

        query_vector = self.embedder.embed_query(query)
        response = self.vector_store.client.query_points(
            collection_name=self.vector_store.collection_name,
            query=query_vector,
            using=DENSE_VECTOR_NAME,
            query_filter=qmodels.Filter(must=must_conditions),
            limit=top_k,
            with_payload=True,
        )

        results: List[RetrievedChunk] = []
        for point in response.points:
            payload = point.payload or {}
            # Defense-in-depth workspace isolation check
            if payload.get("workspace_id") != workspace_id:
                continue
            results.append(
                RetrievedChunk(
                    chunk_id=str(payload.get("chunk_id", "")),
                    document_id=str(payload.get("document_id", "")),
                    workspace_id=str(payload.get("workspace_id", "")),
                    original_filename=str(payload.get("original_filename", "")),
                    document_title=str(payload.get("document_title", "")),
                    page_number=int(payload.get("page_number", 1)),
                    page_end=int(payload.get("page_end", payload.get("page_number", 1))),
                    section_title=str(payload.get("section_title", "")),
                    text=str(payload.get("text", "")),
                    page_segments=list(payload.get("page_segments") or []),
                    dense_score=float(point.score),
                    retrieval_sources=["dense"],
                )
            )
        return results
