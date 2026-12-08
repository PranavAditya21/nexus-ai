"""Document upload, listing, status polling, PDF serving, reprocessing, and deletion routes."""

from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.schemas.document import (
    DocumentListResponse,
    DocumentResponse,
    DocumentStatusResponse,
)
from app.core.exceptions import ValidationError
from app.database.connection import get_db
from app.database.models import User
from app.dependencies import get_current_user
from app.services.document_service import DocumentService

router = APIRouter(tags=["Documents"])


def get_document_service(db: Session = Depends(get_db)) -> DocumentService:
    """Dependency factory so tests can override embedder/vector_store cleanly."""
    return DocumentService(db=db)


@router.post(
    "/workspaces/{workspace_id}/documents",
    response_model=List[DocumentResponse],
    status_code=status.HTTP_201_CREATED,
)
async def upload_documents(
    workspace_id: str,
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    sync: bool = Query(default=False, description="Process synchronously (useful for tests/CLI)"),
    current_user: User = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> List[DocumentResponse]:
    """Upload one or more PDF documents into a workspace and trigger ingestion."""
    if not files:
        raise ValidationError("At least one PDF file must be provided")
    return await service.upload_documents(
        workspace_id=workspace_id,
        user=current_user,
        files=files,
        background_tasks=background_tasks,
        process_sync=sync,
    )


@router.post(
    "/workspaces/{workspace_id}/documents/import",
    response_model=List[DocumentResponse],
    status_code=status.HTTP_201_CREATED,
)
async def import_multi_format_documents(
    workspace_id: str,
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    sync: bool = Query(default=False, description="Process synchronously (useful for tests/CLI)"),
    current_user: User = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> List[DocumentResponse]:
    """Import .txt, .md, or .docx files by converting them to paginated PDFs and indexing."""
    if not files:
        raise ValidationError("At least one file must be provided")
    return await service.import_documents(
        workspace_id=workspace_id,
        user=current_user,
        files=files,
        background_tasks=background_tasks,
        process_sync=sync,
    )


@router.get("/workspaces/{workspace_id}/documents", response_model=DocumentListResponse)
def list_workspace_documents(
    workspace_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> DocumentListResponse:
    """List documents inside an authorized workspace."""
    items, total = service.list_documents(
        workspace_id=workspace_id,
        user=current_user,
        offset=offset,
        limit=limit,
    )
    return DocumentListResponse(items=items, total=total)


@router.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    """Get metadata and latest processing job for an authorized document."""
    return service.get_document(document_id=document_id, user=current_user)


@router.get("/documents/{document_id}/status", response_model=DocumentStatusResponse)
def get_document_status(
    document_id: str,
    current_user: User = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> DocumentStatusResponse:
    """Poll real ingestion stage and page/chunk counters for a document."""
    return service.get_status(document_id=document_id, user=current_user)


@router.get("/documents/{document_id}/file")
def download_document_file(
    document_id: str,
    current_user: User = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> FileResponse:
    """Stream the original PDF file for in-app citation viewing."""
    pdf_path, original_filename = service.get_document_file_path(
        document_id=document_id, user=current_user
    )
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=original_filename,
        headers={"Content-Disposition": f'inline; filename="{original_filename}"'},
    )


@router.post("/documents/{document_id}/reprocess", response_model=DocumentResponse)
def reprocess_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    """Re-run extraction, chunking, embedding, and Qdrant indexing for a document."""
    return service.reprocess_document(
        document_id=document_id,
        user=current_user,
        background_tasks=background_tasks,
        process_sync=sync,
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: str,
    current_user: User = Depends(get_current_user),
    service: DocumentService = Depends(get_document_service),
) -> Response:
    """Delete a document, its Qdrant vectors, DB metadata, and stored PDF."""
    service.delete_document(document_id=document_id, user=current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
