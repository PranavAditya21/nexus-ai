"""Real DB-backed analytics endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.schemas.analytics import (
    EvaluationAnalyticsResponse,
    OverviewAnalyticsResponse,
    RetrievalAnalyticsResponse,
)
from app.database.connection import get_db
from app.database.models import User
from app.database.repositories.analytics_repo import AnalyticsRepository
from app.dependencies import get_current_user

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview", response_model=OverviewAnalyticsResponse)
def get_analytics_overview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OverviewAnalyticsResponse:
    """Return real workspace, document, chat, citation, and latency metrics."""
    data = AnalyticsRepository(db).get_overview(user_id=current_user.id)
    return OverviewAnalyticsResponse(**data)


@router.get("/retrieval", response_model=RetrievalAnalyticsResponse)
def get_retrieval_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RetrievalAnalyticsResponse:
    """Return real retrieval and reranking latency and success rate metrics."""
    data = AnalyticsRepository(db).get_retrieval_metrics(user_id=current_user.id)
    return RetrievalAnalyticsResponse(**data)


@router.get("/evaluation", response_model=EvaluationAnalyticsResponse)
def get_evaluation_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EvaluationAnalyticsResponse:
    """Return stored evaluation benchmark runs accessible to the user."""
    runs = AnalyticsRepository(db).get_evaluation_runs(user_id=current_user.id)
    return EvaluationAnalyticsResponse(runs=runs)
