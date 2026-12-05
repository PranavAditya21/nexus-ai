"""Pydantic schemas for hybrid search and retrieval diagnostics."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    workspace_id: str
    query: str = Field(..., min_length=1, max_length=2000)
    document_ids: Optional[List[str]] = None
    mode: Literal["hybrid", "dense", "sparse"] = "hybrid"
    top_k: int = Field(default=15, ge=1, le=50)
    rerank_top_k: int = Field(default=6, ge=1, le=20)
    use_reranker: bool = True
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)


class RetrievedChunkResponse(BaseModel):
    chunk_id: str
    document_id: str
    workspace_id: str
    original_filename: str
    document_title: str
    page_number: int
    page_end: int
    section_title: str
    text: str
    dense_score: Optional[float] = None
    sparse_score: Optional[float] = None
    rrf_score: float = 0.0
    rerank_score: Optional[float] = None
    retrieval_sources: List[str]


class SearchResponse(BaseModel):
    request_id: str
    workspace_id: str
    query: str
    mode: str
    results: List[RetrievedChunkResponse]
    dense_count: int
    sparse_count: int
    fused_count: int
    retrieval_latency_ms: float
    rerank_latency_ms: float


class RetrievalDiagnosticsResponse(BaseModel):
    request_id: str
    workspace_id: str
    query: str
    rewritten_query: Optional[str] = None
    dense_results: List[Dict[str, Any]]
    sparse_results: List[Dict[str, Any]]
    fused_results: List[Dict[str, Any]]
    reranked_results: List[Dict[str, Any]]
    final_evidence: List[Dict[str, Any]]
    retrieval_latency_ms: float
    rerank_latency_ms: float
    created_at: datetime
