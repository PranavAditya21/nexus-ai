"""Typed data structures for hybrid retrieval, reranking, and diagnostics."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    workspace_id: str
    original_filename: str
    document_title: str
    page_number: int
    page_end: int
    section_title: str
    text: str
    page_segments: List[Dict[str, Any]] = field(default_factory=list)
    dense_score: Optional[float] = None
    sparse_score: Optional[float] = None
    rrf_score: float = 0.0
    rerank_score: Optional[float] = None
    retrieval_sources: List[str] = field(default_factory=list)

    def to_diagnostic_dict(self) -> Dict[str, Any]:
        """Compact summary for retrieval logs and API diagnostics."""
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "original_filename": self.original_filename,
            "page_number": self.page_number,
            "page_end": self.page_end,
            "section_title": self.section_title,
            "dense_score": round(self.dense_score, 6) if self.dense_score is not None else None,
            "sparse_score": round(self.sparse_score, 6) if self.sparse_score is not None else None,
            "rrf_score": round(self.rrf_score, 6),
            "rerank_score": round(self.rerank_score, 6) if self.rerank_score is not None else None,
            "retrieval_sources": list(self.retrieval_sources),
            "text_preview": self.text[:200],
        }


@dataclass
class HybridSearchResult:
    request_id: str
    query: str
    rewritten_query: Optional[str]
    mode: str
    dense_results: List[RetrievedChunk]
    sparse_results: List[RetrievedChunk]
    fused_results: List[RetrievedChunk]
    reranked_results: List[RetrievedChunk]
    final_evidence: List[RetrievedChunk]
    retrieval_latency_ms: float
    rerank_latency_ms: float
