"""Typed LangGraph state and citation schema for the Agentic RAG workflow."""

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, TypedDict

from app.retrieval.models import RetrievedChunk


@dataclass
class VerifiedCitation:
    citation_index: int
    document_id: str
    original_filename: str
    document_title: str
    chunk_id: str
    page_number: int
    page_end: int
    section_title: str
    quoted_text: str
    relevance_score: float
    verified: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class AgentState(TypedDict, total=False):
    user_id: str
    workspace_id: str
    conversation_id: Optional[str]
    document_ids: Optional[List[str]]
    research_mode: str
    top_k: int
    rerank_top_k: int

    original_question: str
    conversation_context: List[Dict[str, str]]
    rewritten_question: str
    subqueries: List[str]
    query_intent: str
    requires_multi_doc: bool
    technical_entities: List[str]
    depends_on_history: bool

    retrieved_chunks: List[RetrievedChunk]
    reranked_chunks: List[RetrievedChunk]
    evidence: List[RetrievedChunk]
    evidence_score: float
    evidence_status: str  # sufficient | weak | insufficient | conflicting
    conflict_summary: Optional[str]

    answer: str
    citations: List[VerifiedCitation]
    confidence: float
    retry_count: int
    max_retries: int
    is_unsupported: bool
    unsupported_reason: Optional[str]
    execution_metadata: Dict[str, Any]
