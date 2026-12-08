"""Real DB-backed analytics and interactive evaluation benchmark endpoints."""

from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Body, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas.analytics import (
    EvaluateBenchmarkRequest,
    EvaluationAnalyticsResponse,
    OverviewAnalyticsResponse,
    RetrievalAnalyticsResponse,
)
from app.core.exceptions import ValidationError
from app.database.connection import get_db
from app.database.models import Document, DocumentChunk, User, WorkspaceMember
from app.database.repositories.analytics_repo import AnalyticsRepository
from app.dependencies import get_current_user, require_workspace_access
from app.evaluation.datasets import EvalQuestion, ExpectedSource, load_eval_dataset
from app.services.evaluation_service import EvaluationService

router = APIRouter(prefix="/analytics", tags=["Analytics"])


def get_evaluation_service(db: Session = Depends(get_db)) -> EvaluationService:
    """Dependency factory so tests can inject deterministic embedders/vector stores."""
    return EvaluationService(db=db)


def _select_benchmark_questions(
    db: Session,
    workspace_id: str,
    docs: List[Document],
) -> List[EvalQuestion]:
    """Use curated benchmark dataset if sample docs match, else build grounded queries from workspace chunks."""
    doc_names = {d.original_filename for d in docs}
    dataset_path = Path(__file__).resolve().parents[4] / "evaluation" / "test_questions.json"
    if dataset_path.exists():
        curated = load_eval_dataset(dataset_path)
        matching = [
            q
            for q in curated
            if not q.is_unsupported
            and q.expected_sources
            and any(src.filename in doc_names for src in q.expected_sources)
        ]
        if matching:
            return matching

    questions: List[EvalQuestion] = []
    doc_map = {d.id: d for d in docs}
    for doc in docs[:5]:
        chunk = db.scalar(
            select(DocumentChunk)
            .where(DocumentChunk.workspace_id == workspace_id, DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.chunk_index.asc())
            .limit(1)
        )
        if chunk is None or not chunk.text.strip():
            continue
        words = [w.strip(".,:;!?()[]{}\"'") for w in chunk.text.split() if len(w.strip()) >= 3]
        snippet = " ".join(words[:10])
        if not snippet:
            continue
        questions.append(
            EvalQuestion(
                id=f"auto_{doc.id[:8]}",
                category="workspace_benchmark",
                demo_type="Automated workspace evaluation",
                question=f"What does {doc.title or doc.original_filename} state about {snippet}?",
                expected_answer=chunk.text[:200],
                expected_sources=[
                    ExpectedSource(filename=doc_map[doc.id].original_filename, page_number=chunk.page_number)
                ],
            )
        )
    return questions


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


@router.post("/evaluate", response_model=EvaluationAnalyticsResponse)
def run_evaluation_benchmark(
    payload: Optional[EvaluateBenchmarkRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    eval_service: EvaluationService = Depends(get_evaluation_service),
) -> EvaluationAnalyticsResponse:
    """Run the 4-way retrieval ablation benchmark on an indexed workspace and persist results."""
    req = payload or EvaluateBenchmarkRequest()
    target_ws_id = req.workspace_id
    if target_ws_id:
        require_workspace_access(target_ws_id, current_user, db, min_role="viewer")
    else:
        user_ws_ids = list(
            db.scalars(
                select(WorkspaceMember.workspace_id).where(WorkspaceMember.user_id == current_user.id)
            ).all()
        )
        for ws_id in user_ws_ids:
            has_completed = db.scalar(
                select(Document.id)
                .where(Document.workspace_id == ws_id, Document.status == "completed")
                .limit(1)
            )
            if has_completed is not None:
                target_ws_id = ws_id
                break

    if not target_ws_id:
        raise ValidationError(
            "Upload and index at least one document in a workspace before running the benchmark."
        )

    docs = list(
        db.scalars(
            select(Document).where(Document.workspace_id == target_ws_id, Document.status == "completed")
        ).all()
    )
    if not docs:
        raise ValidationError("Selected workspace has no completed indexed documents.")

    questions = _select_benchmark_questions(db=db, workspace_id=target_ws_id, docs=docs)
    if not questions:
        raise ValidationError("No indexed text chunks found to benchmark in this workspace.")

    eval_service.run_retrieval_benchmark(
        workspace_id=target_ws_id,
        user_id=current_user.id,
        questions=questions,
        top_k=max(3, min(40, req.top_k)),
        eval_k=max(1, min(15, req.eval_k)),
        persist=True,
    )
    runs = AnalyticsRepository(db).get_evaluation_runs(user_id=current_user.id)
    return EvaluationAnalyticsResponse(runs=runs)
