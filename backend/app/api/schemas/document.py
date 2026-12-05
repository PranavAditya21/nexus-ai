"""Pydantic schemas for document upload, metadata, and processing status."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class DocumentJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    stage: str
    total_pages: int
    processed_pages: int
    total_chunks: int
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    original_filename: str
    file_hash: str
    file_size: int
    mime_type: str
    page_count: int
    status: str
    error_message: Optional[str] = None
    embedding_model: Optional[str] = None
    title: Optional[str] = None
    author: Optional[str] = None
    subject: Optional[str] = None
    uploaded_at: datetime
    processed_at: Optional[datetime] = None
    latest_job: Optional[DocumentJobResponse] = None


class DocumentListResponse(BaseModel):
    items: List[DocumentResponse]
    total: int


class DocumentStatusResponse(BaseModel):
    document_id: str
    status: str
    stage: str
    total_pages: int
    processed_pages: int
    total_chunks: int
    error_message: Optional[str] = None
