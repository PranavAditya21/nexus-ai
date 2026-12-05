"""Pydantic schemas for conversations, chat, citations, and feedback."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    workspace_id: str
    question: str = Field(..., min_length=1, max_length=4000)
    conversation_id: Optional[str] = None
    document_ids: Optional[List[str]] = None
    research_mode: Literal["standard", "comparison", "deep"] = "standard"
    top_k: int = Field(default=15, ge=1, le=50)
    rerank_top_k: int = Field(default=6, ge=1, le=20)
    stream: bool = False


class CitationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: Optional[str] = None
    citation_index: int
    document_id: str
    original_filename: str
    document_title: str
    chunk_id: str
    page_number: int
    page_end: int
    quoted_text: str
    relevance_score: float
    verified: bool


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    role: str
    content: str
    confidence: Optional[float] = None
    is_unsupported: bool = False
    unsupported_reason: Optional[str] = None
    latency_ms: Optional[float] = None
    execution_metadata: Optional[Dict[str, Any]] = None
    citations: List[CitationResponse] = []
    created_at: datetime


class ChatResponse(BaseModel):
    conversation_id: str
    conversation_title: str
    user_message: MessageResponse
    assistant_message: MessageResponse
    supporting_documents: List[str]


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    user_id: str
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    items: List[ConversationResponse]
    total: int


class FeedbackRequest(BaseModel):
    rating: Literal[-1, 1]
    comment: Optional[str] = Field(default=None, max_length=1000)


class FeedbackResponse(BaseModel):
    id: str
    message_id: str
    rating: int
    comment: Optional[str] = None
    created_at: datetime


class SuggestedQuestionsResponse(BaseModel):
    workspace_id: str
    questions: List[str]
