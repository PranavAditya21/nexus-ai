"""Document, page, chunk, and processing-job repository."""

from datetime import datetime, timezone
from typing import List, Optional, Tuple

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database.models import (
    Document,
    DocumentChunk,
    DocumentPage,
    DocumentProcessingJob,
)


class DocumentRepository:
    """Encapsulates workspace-scoped queries for documents, pages, chunks, and jobs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, document_id: str) -> Optional[Document]:
        return self.db.scalar(select(Document).where(Document.id == document_id))

    def get_by_hash_in_workspace(self, workspace_id: str, file_hash: str) -> Optional[Document]:
        return self.db.scalar(
            select(Document).where(
                Document.workspace_id == workspace_id,
                Document.file_hash == file_hash,
            )
        )

    def create(
        self,
        document_id: str,
        workspace_id: str,
        uploaded_by: Optional[str],
        filename: str,
        original_filename: str,
        file_hash: str,
        file_size: int,
        mime_type: str,
        embedding_model: str,
    ) -> Document:
        doc = Document(
            id=document_id,
            workspace_id=workspace_id,
            uploaded_by=uploaded_by,
            filename=filename,
            original_filename=original_filename,
            file_hash=file_hash,
            file_size=file_size,
            mime_type=mime_type,
            status="uploaded",
            embedding_model=embedding_model,
        )
        self.db.add(doc)
        self.db.commit()
        self.db.refresh(doc)
        return doc

    def list_for_workspace(
        self, workspace_id: str, offset: int = 0, limit: int = 50
    ) -> Tuple[List[Document], int]:
        base = select(Document).where(Document.workspace_id == workspace_id)
        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        items = list(
            self.db.scalars(base.order_by(Document.uploaded_at.desc()).offset(offset).limit(limit)).all()
        )
        return items, total

    def create_job(self, document_id: str) -> DocumentProcessingJob:
        job = DocumentProcessingJob(
            document_id=document_id,
            status="pending",
            stage="uploaded",
            started_at=datetime.now(timezone.utc),
        )
        self.db.add(job)
        self.db.commit()
        self.db.refresh(job)
        return job

    def get_job_by_id(self, job_id: str) -> Optional[DocumentProcessingJob]:
        return self.db.scalar(
            select(DocumentProcessingJob).where(DocumentProcessingJob.id == job_id)
        )

    def get_latest_job(self, document_id: str) -> Optional[DocumentProcessingJob]:
        return self.db.scalar(
            select(DocumentProcessingJob)
            .where(DocumentProcessingJob.document_id == document_id)
            .order_by(DocumentProcessingJob.created_at.desc())
            .limit(1)
        )

    def update_status(
        self,
        document: Document,
        job: DocumentProcessingJob,
        status: str,
        stage: str,
        total_pages: Optional[int] = None,
        processed_pages: Optional[int] = None,
        total_chunks: Optional[int] = None,
        error_message: Optional[str] = None,
    ) -> None:
        document.status = status
        if error_message is not None:
            document.error_message = error_message
        elif status != "failed":
            document.error_message = None

        job.stage = stage
        job.status = "completed" if status == "completed" else ("failed" if status == "failed" else "running")
        if total_pages is not None:
            document.page_count = total_pages
            job.total_pages = total_pages
        if processed_pages is not None:
            job.processed_pages = processed_pages
        if total_chunks is not None:
            job.total_chunks = total_chunks
        if error_message is not None:
            job.error_message = error_message
        if status in ("completed", "failed"):
            now = datetime.now(timezone.utc)
            job.completed_at = now
            if status == "completed":
                document.processed_at = now

        self.db.add(document)
        self.db.add(job)
        self.db.commit()

    def replace_pages_and_chunks(
        self,
        document_id: str,
        pages: List[DocumentPage],
        chunks: List[DocumentChunk],
    ) -> None:
        self.db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        self.db.execute(delete(DocumentPage).where(DocumentPage.document_id == document_id))
        self.db.add_all(pages)
        self.db.add_all(chunks)
        self.db.commit()

    def get_chunks_for_document(self, document_id: str) -> List[DocumentChunk]:
        return list(
            self.db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == document_id)
                .order_by(DocumentChunk.chunk_index)
            ).all()
        )

    def get_pages_for_document(self, document_id: str) -> List[DocumentPage]:
        return list(
            self.db.scalars(
                select(DocumentPage)
                .where(DocumentPage.document_id == document_id)
                .order_by(DocumentPage.page_number)
            ).all()
        )

    def delete(self, document: Document) -> None:
        self.db.delete(document)
        self.db.commit()
