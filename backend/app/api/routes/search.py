"""Hybrid search and retrieval diagnostics API routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.schemas.search import (
    RetrievalDiagnosticsResponse,
    SearchRequest,
    SearchResponse,
)
from app.database.connection import get_db
from app.database.models import User
from app.dependencies import get_current_user
from app.services.search_service import SearchService

router = APIRouter(prefix="/search", tags=["Search & Retrieval"])


def get_search_service(db: Session = Depends(get_db)) -> SearchService:
    """Dependency factory so tests can inject test embedders/rerankers/vector stores."""
    return SearchService(db=db)


@router.post("", response_model=SearchResponse)
def search_workspace(
    payload: SearchRequest,
    current_user: User = Depends(get_current_user),
    service: SearchService = Depends(get_search_service),
) -> SearchResponse:
    """Execute dense, sparse, or RRF hybrid retrieval with optional reranking."""
    return service.search(payload=payload, user=current_user)


@router.get("/diagnostics/{request_id}", response_model=RetrievalDiagnosticsResponse)
def get_search_diagnostics(
    request_id: str,
    current_user: User = Depends(get_current_user),
    service: SearchService = Depends(get_search_service),
) -> RetrievalDiagnosticsResponse:
    """Retrieve stage-by-stage retrieval and reranking diagnostics for a past request."""
    return service.get_diagnostics(request_id=request_id, user=current_user)
