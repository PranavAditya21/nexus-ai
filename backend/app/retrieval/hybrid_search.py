"""Hybrid retrieval combining dense and sparse search via Reciprocal Rank Fusion (RRF)."""

from copy import deepcopy
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingestion.embeddings import EmbeddingProvider
from app.ingestion.vector_store import QdrantVectorStore
from app.retrieval.dense_search import DenseSearcher
from app.retrieval.models import RetrievedChunk
from app.retrieval.sparse_search import SparseSearcher


def reciprocal_rank_fusion(
    dense_results: List[RetrievedChunk],
    sparse_results: List[RetrievedChunk],
    rrf_k: int = 60,
) -> List[RetrievedChunk]:
    """Fuse dense and sparse candidate lists using RRF_score(d) = sum(1 / (k + rank_i(d)))."""
    if rrf_k < 1:
        raise ValueError("rrf_k must be >= 1")

    merged: Dict[str, RetrievedChunk] = {}

    for rank, item in enumerate(dense_results, start=1):
        rrf_contrib = 1.0 / (rrf_k + rank)
        existing = merged.get(item.chunk_id)
        if existing is None:
            copy_item = deepcopy(item)
            copy_item.rrf_score = rrf_contrib
            copy_item.retrieval_sources = ["dense"]
            merged[item.chunk_id] = copy_item
        else:
            existing.rrf_score += rrf_contrib
            existing.dense_score = item.dense_score
            if "dense" not in existing.retrieval_sources:
                existing.retrieval_sources.append("dense")

    for rank, item in enumerate(sparse_results, start=1):
        rrf_contrib = 1.0 / (rrf_k + rank)
        existing = merged.get(item.chunk_id)
        if existing is None:
            copy_item = deepcopy(item)
            copy_item.rrf_score = rrf_contrib
            copy_item.retrieval_sources = ["sparse"]
            merged[item.chunk_id] = copy_item
        else:
            existing.rrf_score += rrf_contrib
            existing.sparse_score = item.sparse_score
            if "sparse" not in existing.retrieval_sources:
                existing.retrieval_sources.append("sparse")

    fused = list(merged.values())
    fused.sort(
        key=lambda c: (
            c.rrf_score,
            c.dense_score if c.dense_score is not None else -1.0,
            c.sparse_score if c.sparse_score is not None else -1.0,
        ),
        reverse=True,
    )
    return fused


class HybridRetriever:
    """Runs dense, sparse, or RRF hybrid retrieval scoped to an authorized workspace."""

    def __init__(
        self,
        db: Session,
        vector_store: Optional[QdrantVectorStore] = None,
        embedder: Optional[EmbeddingProvider] = None,
    ) -> None:
        self.settings = get_settings()
        self.dense_searcher = DenseSearcher(vector_store=vector_store, embedder=embedder)
        self.sparse_searcher = SparseSearcher(db=db)

    def retrieve(
        self,
        query: str,
        workspace_id: str,
        mode: str = "hybrid",
        dense_top_k: Optional[int] = None,
        sparse_top_k: Optional[int] = None,
        rrf_k: Optional[int] = None,
        document_ids: Optional[List[str]] = None,
    ) -> Tuple[List[RetrievedChunk], List[RetrievedChunk], List[RetrievedChunk]]:
        """Return (dense_results, sparse_results, fused_results)."""
        d_k = dense_top_k or self.settings.dense_top_k
        s_k = sparse_top_k or self.settings.sparse_top_k
        k_const = rrf_k or self.settings.rrf_k

        dense_results: List[RetrievedChunk] = []
        sparse_results: List[RetrievedChunk] = []

        if mode in ("hybrid", "dense"):
            dense_results = self.dense_searcher.search(
                query=query,
                workspace_id=workspace_id,
                top_k=d_k,
                document_ids=document_ids,
            )

        if mode in ("hybrid", "sparse"):
            sparse_results = self.sparse_searcher.search(
                query=query,
                workspace_id=workspace_id,
                top_k=s_k,
                document_ids=document_ids,
            )

        if mode == "dense":
            fused = reciprocal_rank_fusion(dense_results, [], rrf_k=k_const)
        elif mode == "sparse":
            fused = reciprocal_rank_fusion([], sparse_results, rrf_k=k_const)
        else:
            fused = reciprocal_rank_fusion(dense_results, sparse_results, rrf_k=k_const)

        return dense_results, sparse_results, fused
