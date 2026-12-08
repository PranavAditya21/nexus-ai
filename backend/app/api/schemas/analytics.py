"""Pydantic schemas for real system, retrieval, and evaluation analytics."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class RecentDocumentItem(BaseModel):
    id: str
    workspace_id: str
    original_filename: str
    status: str
    page_count: int
    uploaded_at: datetime


class RecentConversationItem(BaseModel):
    id: str
    workspace_id: str
    title: str
    updated_at: datetime


class OverviewAnalyticsResponse(BaseModel):
    total_workspaces: int
    total_documents: int
    indexed_documents: int
    failed_documents: int
    total_chunks: int
    total_conversations: int
    total_messages: int
    avg_response_latency_ms: float
    citation_coverage: float
    unsupported_question_rate: float
    recent_documents: List[RecentDocumentItem]
    recent_conversations: List[RecentConversationItem]


class RecentQueryItem(BaseModel):
    request_id: str
    query: str
    evidence_count: int
    retrieval_latency_ms: float
    rerank_latency_ms: float
    created_at: datetime


class RetrievalAnalyticsResponse(BaseModel):
    total_queries: int
    avg_retrieval_latency_ms: float
    avg_rerank_latency_ms: float
    retrieval_success_rate: float
    recent_queries: List[RecentQueryItem]


class EvaluationRunItem(BaseModel):
    id: str
    workspace_id: Optional[str] = None
    config_name: str
    config_details: Dict[str, Any]
    metrics: Dict[str, Any]
    dataset_size: int
    created_at: datetime


class EvaluationAnalyticsResponse(BaseModel):
    runs: List[EvaluationRunItem]


class EvaluateBenchmarkRequest(BaseModel):
    workspace_id: Optional[str] = None
    top_k: int = 15
    eval_k: int = 5
