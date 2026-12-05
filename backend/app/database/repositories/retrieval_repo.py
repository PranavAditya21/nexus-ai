"""Repository for retrieval diagnostics and telemetry logs."""

from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import RetrievalLog


class RetrievalLogRepository:
    """Persists and queries retrieval pipeline diagnostics."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self,
        workspace_id: str,
        user_id: Optional[str],
        request_id: str,
        query: str,
        rewritten_query: Optional[str],
        dense_results: List[Dict[str, Any]],
        sparse_results: List[Dict[str, Any]],
        fused_results: List[Dict[str, Any]],
        reranked_results: List[Dict[str, Any]],
        final_evidence: List[Dict[str, Any]],
        retrieval_latency_ms: float,
        rerank_latency_ms: float,
    ) -> RetrievalLog:
        log = RetrievalLog(
            workspace_id=workspace_id,
            user_id=user_id,
            request_id=request_id,
            query=query,
            rewritten_query=rewritten_query,
            dense_results=dense_results,
            sparse_results=sparse_results,
            fused_results=fused_results,
            reranked_results=reranked_results,
            final_evidence=final_evidence,
            retrieval_latency_ms=retrieval_latency_ms,
            rerank_latency_ms=rerank_latency_ms,
        )
        self.db.add(log)
        self.db.commit()
        self.db.refresh(log)
        return log

    def get_by_request_id(self, request_id: str) -> Optional[RetrievalLog]:
        return self.db.scalar(select(RetrievalLog).where(RetrievalLog.request_id == request_id))
