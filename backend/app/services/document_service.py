"""Document management and ingestion orchestration service."""

from pathlib import Path
from typing import List, Optional, Tuple

from fastapi import BackgroundTasks, UploadFile
from sqlalchemy.orm import Session

from app.api.schemas.document import DocumentJobResponse, DocumentResponse, DocumentStatusResponse
from app.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.database.connection import SessionLocal
from app.database.models import Document, User
from app.database.repositories.document_repo import DocumentRepository
from app.dependencies import require_workspace_access
from app.ingestion.doc_converter import convert_document_to_pdf
from app.ingestion.embeddings import EmbeddingProvider
from app.ingestion.pdf_loader import save_validated_pdf
from app.ingestion.pipeline import IngestionPipeline
from app.ingestion.vector_store import QdrantVectorStore


def run_ingestion_task(
    document_id: str,
    job_id: str,
    embedder: Optional[EmbeddingProvider] = None,
    vector_store: Optional[QdrantVectorStore] = None,
) -> None:
    """Background task runner using an isolated DB session."""
    db = SessionLocal()
    try:
        pipeline = IngestionPipeline(db=db, embedder=embedder, vector_store=vector_store)
        pipeline.process_document(document_id=document_id, job_id=job_id)
    finally:
        db.close()


class DocumentService:
    """Coordinates document upload, workspace authorization, status polling, and deletion."""

    def __init__(
        self,
        db: Session,
        embedder: Optional[EmbeddingProvider] = None,
        vector_store: Optional[QdrantVectorStore] = None,
    ) -> None:
        self.db = db
        self.repo = DocumentRepository(db)
        self.settings = get_settings()
        self.embedder = embedder
        self.vector_store = vector_store or QdrantVectorStore()

    def _to_response(self, doc: Document) -> DocumentResponse:
        job = self.repo.get_latest_job(doc.id)
        return DocumentResponse(
            id=doc.id,
            workspace_id=doc.workspace_id,
            original_filename=doc.original_filename,
            file_hash=doc.file_hash,
            file_size=doc.file_size,
            mime_type=doc.mime_type,
            page_count=doc.page_count,
            status=doc.status,
            error_message=doc.error_message,
            embedding_model=doc.embedding_model,
            title=doc.title,
            author=doc.author,
            subject=doc.subject,
            uploaded_at=doc.uploaded_at,
            processed_at=doc.processed_at,
            latest_job=DocumentJobResponse.model_validate(job) if job else None,
        )

    def _get_authorized_document(self, document_id: str, user: User, min_role: str = "viewer") -> Document:
        doc = self.repo.get_by_id(document_id)
        if doc is None:
            raise NotFoundError("Document not found")
        # Enforce workspace membership; non-members receive 404 from require_workspace_access
        require_workspace_access(doc.workspace_id, user, self.db, min_role=min_role)
        return doc

    def _persist_and_dispatch_pdf(
        self,
        workspace_id: str,
        user: User,
        file_bytes: bytes,
        original_filename: str,
        content_type: Optional[str],
        background_tasks: BackgroundTasks,
        process_sync: bool,
    ) -> DocumentResponse:
        validated = save_validated_pdf(
            file_bytes=file_bytes,
            original_filename=original_filename,
            content_type=content_type,
            workspace_id=workspace_id,
            upload_dir=self.settings.upload_dir,
            max_upload_size_mb=self.settings.max_upload_size_mb,
        )

        existing = self.repo.get_by_hash_in_workspace(workspace_id, validated.file_hash)
        if existing is not None:
            validated.stored_path.unlink(missing_ok=True)
            raise ConflictError(
                f"Duplicate document '{validated.original_filename}' already exists in this workspace"
            )

        doc = self.repo.create(
            document_id=validated.document_id,
            workspace_id=workspace_id,
            uploaded_by=user.id,
            filename=validated.stored_filename,
            original_filename=validated.original_filename,
            file_hash=validated.file_hash,
            file_size=validated.file_size,
            mime_type=validated.mime_type,
            embedding_model=self.settings.embedding_model,
        )
        doc.page_count = validated.page_count
        self.db.add(doc)
        self.db.commit()
        self.db.refresh(doc)

        job = self.repo.create_job(doc.id)

        if process_sync:
            pipeline = IngestionPipeline(
                db=self.db, embedder=self.embedder, vector_store=self.vector_store
            )
            pipeline.process_document(document_id=doc.id, job_id=job.id)
            self.db.refresh(doc)
        else:
            background_tasks.add_task(
                run_ingestion_task,
                doc.id,
                job.id,
                self.embedder,
                self.vector_store,
            )

        return self._to_response(doc)

    async def upload_documents(
        self,
        workspace_id: str,
        user: User,
        files: List[UploadFile],
        background_tasks: BackgroundTasks,
        process_sync: bool = False,
    ) -> List[DocumentResponse]:
        require_workspace_access(workspace_id, user, self.db, min_role="editor")
        responses: List[DocumentResponse] = []

        for upload in files:
            file_bytes = await upload.read()
            responses.append(
                self._persist_and_dispatch_pdf(
                    workspace_id=workspace_id,
                    user=user,
                    file_bytes=file_bytes,
                    original_filename=upload.filename or "document.pdf",
                    content_type=upload.content_type,
                    background_tasks=background_tasks,
                    process_sync=process_sync,
                )
            )

        return responses

    async def import_documents(
        self,
        workspace_id: str,
        user: User,
        files: List[UploadFile],
        background_tasks: BackgroundTasks,
        process_sync: bool = False,
    ) -> List[DocumentResponse]:
        """Convert .txt, .md, or .docx files to paginated PDFs and run standard ingestion."""
        require_workspace_access(workspace_id, user, self.db, min_role="editor")
        responses: List[DocumentResponse] = []

        for upload in files:
            raw_bytes = await upload.read()
            pdf_name, pdf_bytes = convert_document_to_pdf(
                file_bytes=raw_bytes,
                original_filename=upload.filename or "notes.txt",
                max_upload_size_mb=self.settings.max_upload_size_mb,
            )
            responses.append(
                self._persist_and_dispatch_pdf(
                    workspace_id=workspace_id,
                    user=user,
                    file_bytes=pdf_bytes,
                    original_filename=pdf_name,
                    content_type="application/pdf",
                    background_tasks=background_tasks,
                    process_sync=process_sync,
                )
            )

        return responses

    def list_documents(
        self, workspace_id: str, user: User, offset: int = 0, limit: int = 50
    ) -> Tuple[List[DocumentResponse], int]:
        require_workspace_access(workspace_id, user, self.db, min_role="viewer")
        docs, total = self.repo.list_for_workspace(workspace_id=workspace_id, offset=offset, limit=limit)
        return [self._to_response(d) for d in docs], total

    def get_document(self, document_id: str, user: User) -> DocumentResponse:
        doc = self._get_authorized_document(document_id, user, min_role="viewer")
        return self._to_response(doc)

    def get_status(self, document_id: str, user: User) -> DocumentStatusResponse:
        doc = self._get_authorized_document(document_id, user, min_role="viewer")
        job = self.repo.get_latest_job(doc.id)
        return DocumentStatusResponse(
            document_id=doc.id,
            status=doc.status,
            stage=job.stage if job else doc.status,
            total_pages=job.total_pages if job else doc.page_count,
            processed_pages=job.processed_pages if job else 0,
            total_chunks=job.total_chunks if job else 0,
            error_message=doc.error_message or (job.error_message if job else None),
        )

    def get_document_file_path(self, document_id: str, user: User) -> tuple[Path, str]:
        doc = self._get_authorized_document(document_id, user, min_role="viewer")
        base_dir = Path(self.settings.upload_dir).resolve()
        pdf_path = (base_dir / doc.workspace_id / doc.filename).resolve()
        if not pdf_path.exists():
            raise NotFoundError("Document file not found on storage")
        return pdf_path, doc.original_filename

    def reprocess_document(
        self,
        document_id: str,
        user: User,
        background_tasks: BackgroundTasks,
        process_sync: bool = False,
    ) -> DocumentResponse:
        doc = self._get_authorized_document(document_id, user, min_role="editor")
        job = self.repo.create_job(doc.id)
        if process_sync:
            pipeline = IngestionPipeline(
                db=self.db, embedder=self.embedder, vector_store=self.vector_store
            )
            pipeline.process_document(document_id=doc.id, job_id=job.id)
            self.db.refresh(doc)
        else:
            background_tasks.add_task(
                run_ingestion_task,
                doc.id,
                job.id,
                self.embedder,
                self.vector_store,
            )
        return self._to_response(doc)

    def delete_document(self, document_id: str, user: User) -> None:
        doc = self._get_authorized_document(document_id, user, min_role="editor")
        self.vector_store.delete_document_chunks(workspace_id=doc.workspace_id, document_id=doc.id)
        pdf_path = Path(self.settings.upload_dir).resolve() / doc.workspace_id / doc.filename
        pdf_path.unlink(missing_ok=True)
        self.repo.delete(doc)
