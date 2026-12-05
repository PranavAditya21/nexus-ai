"""Search orchestration service with workspace isolation and retrieval logging."""

import time
import uuid
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas.search import (
    RetrievalDiagnosticsResponse,
    RetrievedChunkResponse,
    SearchRequest,
    SearchResponse,
)
from app.config import get_settings
from app.core.exceptions import NotFoundError
from app.database.models import Document, User
from app.database.repositories.retrieval_repo import RetrievalLogRepository
from app.dependencies import require_workspace_access
from app.ingestion.embeddings import EmbeddingProvider
from app.ingestion.vector_store import QdrantVectorStore
from app.retrieval.evidence_filter import filter_evidence
from app.retrieval.hybrid_search import HybridRetriever
from app.retrieval.models import HybridSearchResult
from app.retrieval.reranker import RerankerProvider, get_reranker_provider


class SearchService:
    """Executes workspace-isolated hybrid search + reranking and persists diagnostics."""

    def __init__(
        self,
        db: Session,
        vector_store: Optional[QdrantVectorStore] = None,
        embedder: Optional[EmbeddingProvider] = None,
        reranker: Optional[RerankerProvider] = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.retriever = HybridRetriever(db=db, vector_store=vector_store, embedder=embedder)
        self._reranker = reranker
        self.log_repo = RetrievalLogRepository(db)

    @property
    def reranker(self) -> RerankerProvider:
        if self._reranker is None:
            self._reranker = get_reranker_provider()
        return self._reranker

    def _validate_document_ids(self, workspace_id: str, document_ids: Optional[List[str]]) -> Optional[List[str]]:
        if not document_ids:
            return None
        unique_ids = list(dict.fromkeys(document_ids))
        owned_ids = set(
            self.db.scalars(
                select(Document.id).where(
                    Document.workspace_id == workspace_id,
                    Document.id.in_(unique_ids),
                )
            ).all()
        )
        if len(owned_ids) != len(unique_ids):
            raise NotFoundError("One or more requested documents were not found in this workspace")
        return unique_ids

    def run_retrieval(
        self,
        workspace_id: str,
        user_id: Optional[str],
        query: str,
        rewritten_query: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        mode: str = "hybrid",
        top_k: int = 15,
        rerank_top_k: int = 6,
        use_reranker: bool = True,
        min_score: float = 0.0,
    ) -> HybridSearchResult:
        """Execute hybrid retrieval, optional reranking, filtering, and log telemetry."""
        valid_doc_ids = self._validate_document_ids(workspace_id, document_ids)
        effective_query = (rewritten_query or query).strip()

        t0 = time.perf_counter()
        dense_results, sparse_results, fused_results = self.retriever.retrieve(
            query=effective_query,
            workspace_id=workspace_id,
            mode=mode,
            dense_top_k=top_k,
            sparse_top_k=top_k,
            rrf_k=self.settings.rrf_k,
            document_ids=valid_doc_ids,
        )
        retrieval_ms = (time.perf_counter() - t0) * 1000.0

        reranked_results = []
        rerank_ms = 0.0
        if use_reranker and fused_results:
            t1 = time.perf_counter()
            reranked_results = self.reranker.rerank(
                query=query,
                candidates=fused_results,
                top_k=rerank_top_k,
            )
            rerank_ms = (time.perf_counter() - t1) * 1000.0
            final_evidence = filter_evidence(
                reranked_results,
                min_rerank_score=min_score,
                max_chunks=rerank_top_k,
            )
        else:
            final_evidence = filter_evidence(
                fused_results,
                min_rerank_score=0.0,
                max_chunks=rerank_top_k,
            )

        request_id = str(uuid.uuid4())
        self.log_repo.create(
            workspace_id=workspace_id,
            user_id=user_id,
            request_id=request_id,
            query=query,
            rewritten_query=rewritten_query,
            dense_results=[c.to_diagnostic_dict() for c in dense_results],
            sparse_results=[c.to_diagnostic_dict() for c in sparse_results],
            fused_results=[c.to_diagnostic_dict() for c in fused_results],
            reranked_results=[c.to_diagnostic_dict() for c in reranked_results],
            final_evidence=[c.to_diagnostic_dict() for c in final_evidence],
            retrieval_latency_ms=round(retrieval_ms, 3),
            rerank_latency_ms=round(rerank_ms, 3),
        )

        return HybridSearchResult(
            request_id=request_id,
            query=query,
            rewritten_query=rewritten_query,
            mode=mode,
            dense_results=dense_results,
            sparse_results=sparse_results,
            fused_results=fused_results,
            reranked_results=reranked_results,
            final_evidence=final_evidence,
            retrieval_latency_ms=round(retrieval_ms, 3),
            rerank_latency_ms=round(rerank_ms, 3),
        )

    def search(self, payload: SearchRequest, user: User) -> SearchResponse:
        require_workspace_access(payload.workspace_id, user, self.db, min_role="viewer")
        result = self.run_retrieval(
            workspace_id=payload.workspace_id,
            user_id=user.id,
            query=payload.query,
            document_ids=payload.document_ids,
            mode=payload.mode,
            top_k=payload.top_k,
            rerank_top_k=payload.rerank_top_k,
            use_reranker=payload.use_reranker,
            min_score=payload.min_score,
        )
        return SearchResponse(
            request_id=result.request_id,
            workspace_id=payload.workspace_id,
            query=result.query,
            mode=result.mode,
            results=[
                RetrievedChunkResponse(
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    workspace_id=c.workspace_id,
                    original_filename=c.original_filename,
                    document_title=c.document_title,
                    page_number=c.page_number,
                    page_end=c.page_end,
                    section_title=c.section_title,
                    text=c.text,
                    dense_score=c.dense_score,
                    sparse_score=c.sparse_score,
                    rrf_score=c.rrf_score,
                    rerank_score=c.rerank_score,
                    retrieval_sources=c.retrieval_sources,
                )
                for c in result.final_evidence
            ],
            dense_count=len(result.dense_results),
            sparse_count=len(result.sparse_results),
            fused_count=len(result.fused_results),
            retrieval_latency_ms=result.retrieval_latency_ms,
            rerank_latency_ms=result.rerank_latency_ms,
        )

    def get_diagnostics(self, request_id: str, user: User) -> RetrievalDiagnosticsResponse:
        log = self.log_repo.get_by_request_id(request_id)
        if log is None:
            raise NotFoundError("Retrieval diagnostics not found")
        require_workspace_access(log.workspace_id, user, self.db, min_role="viewer")
        return RetrievalDiagnosticsResponse(
            request_id=log.request_id,
            workspace_id=log.workspace_id,
            query=log.query,
            rewritten_query=log.rewritten_query,
            dense_results=list(log.dense_results or []),
            sparse_results=list(log.sparse_results or []),
            fused_results=list(log.fused_results or []),
            reranked_results=list(log.reranked_results or []),
            final_evidence=list(log.final_evidence or []),
            retrieval_latency_ms=log.retrieval_latency_ms,
            rerank_latency_ms=log.rerank_latency_ms,
            created_at=log.created_at,
        )
