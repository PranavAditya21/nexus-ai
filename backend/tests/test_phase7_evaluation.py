"""Phase 7 tests: Evaluation metrics, dataset loading, 4-way retrieval benchmark, and DB persistence."""

from pathlib import Path
from typing import Generator

import pymupdf
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.agents.llm import MockLLMProvider
from app.api.routes.documents import get_document_service
from app.config import get_settings
from app.database.connection import get_db
from app.evaluation.datasets import ExpectedSource, load_eval_dataset
from app.evaluation.faithfulness import (
    compute_answer_relevance,
    compute_citation_correctness,
    compute_citation_coverage,
    compute_faithfulness,
)
from app.evaluation.retrieval_metrics import (
    evaluate_retrieval_hits,
    mean_reciprocal_rank,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)
from app.agents.state import VerifiedCitation
from app.ingestion.embeddings import DeterministicTestEmbedder
from app.ingestion.vector_store import QdrantVectorStore
from app.main import create_app
from app.retrieval.models import RetrievedChunk
from app.retrieval.reranker import LexicalOverlapReranker
from app.services.document_service import DocumentService
from app.services.evaluation_service import EvaluationService


def _make_pdf(text: str, title: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title})
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(72, 72, 520, 750), text, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.fixture()
def eval_client(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[tuple[TestClient, QdrantVectorStore, DeterministicTestEmbedder], None, None]:
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))

    store = QdrantVectorStore(client=QdrantClient(":memory:"), collection_name="test_phase7")
    embedder = DeterministicTestEmbedder(dimension=384)
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_document_service] = lambda: DocumentService(
        db=db_session, embedder=embedder, vector_store=store
    )

    with TestClient(app) as client:
        yield client, store, embedder


def test_retrieval_and_faithfulness_metrics() -> None:
    expected = [ExpectedSource(filename="doc_a.pdf", page_number=2)]
    c_miss = RetrievedChunk("c0", "d0", "ws", "doc_b.pdf", "B", 1, 1, "S", "unrelated")
    c_hit = RetrievedChunk("c1", "d1", "ws", "doc_a.pdf", "A", 2, 2, "S", "relevant")

    hits = evaluate_retrieval_hits([c_miss, c_hit], expected, k=5)
    assert hits == [0, 1]
    assert recall_at_k(hits, 1) == 1.0
    assert precision_at_k(hits, 2) == 0.5
    assert mean_reciprocal_rank(hits) == 0.5
    assert 0.6 < ndcg_at_k(hits, 1, 5) < 0.7

    cit = VerifiedCitation(
        citation_index=1,
        document_id="d1",
        original_filename="doc_a.pdf",
        document_title="A",
        chunk_id="c1",
        page_number=2,
        page_end=2,
        section_title="S",
        quoted_text="Hybrid retrieval merges dense and sparse rankings.",
        relevance_score=0.9,
        verified=True,
    )
    ans = "Hybrid retrieval merges dense and sparse rankings [1]."
    assert compute_faithfulness(ans, [cit.quoted_text]) == 1.0
    assert compute_citation_correctness([cit], expected) == 1.0
    assert compute_citation_coverage(ans, [cit]) == 1.0
    assert compute_answer_relevance(ans, "Hybrid retrieval combines dense and sparse rankings.") > 0.6


def test_dataset_loader_reads_sample_questions() -> None:
    dataset_path = Path(__file__).resolve().parents[2] / "evaluation" / "test_questions.json"
    questions = load_eval_dataset(dataset_path)
    assert len(questions) == 8
    assert any(q.is_unsupported for q in questions)
    assert any(q.expects_conflict for q in questions)


def test_evaluation_service_runs_4way_ablation_and_persists_analytics(
    eval_client: tuple[TestClient, QdrantVectorStore, DeterministicTestEmbedder],
    db_session: Session,
) -> None:
    client, store, embedder = eval_client

    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "eval@nexus.ai", "password": "StrongPass123!", "full_name": "Evaluator"},
    )
    assert reg.status_code == 201
    user_id = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    ws_id = client.post("/api/v1/workspaces", json={"name": "Eval WS"}, headers=headers).json()["id"]

    pdf_a = _make_pdf("1. Retrieval\n\nNEXUS AI uses RRF with NX-RRF-2026-K60 and BM25.", "Guide")
    up = client.post(
        f"/api/v1/workspaces/{ws_id}/documents?sync=true",
        files=[("files", ("guide.pdf", pdf_a, "application/pdf"))],
        headers=headers,
    )
    assert up.status_code == 201

    questions = [
        load_eval_dataset(Path(__file__).resolve().parents[2] / "evaluation" / "test_questions.json")[3],  # unsupported
    ]
    from app.evaluation.datasets import EvalQuestion

    questions.append(
        EvalQuestion(
            id="q_guide",
            category="factual",
            demo_type="exact",
            question="What does NX-RRF-2026-K60 use?",
            expected_answer="RRF and BM25",
            expected_sources=[ExpectedSource(filename="guide.pdf", page_number=1)],
            is_unsupported=False,
        )
    )

    svc = EvaluationService(
        db=db_session,
        embedder=embedder,
        vector_store=store,
        reranker=LexicalOverlapReranker(),
        llm=MockLLMProvider(),
    )
    ret_report = svc.run_retrieval_benchmark(workspace_id=ws_id, user_id=user_id, questions=questions, persist=True)
    assert set(ret_report.keys()) == {"dense_only", "sparse_only", "hybrid_rrf", "hybrid_rrf_rerank"}
    assert ret_report["hybrid_rrf_rerank"]["summary"]["recall_at_k"] == 1.0

    agent_report = svc.run_agentic_evaluation(workspace_id=ws_id, user_id=user_id, questions=questions, persist=True)
    assert agent_report["summary"]["unsupported_detection_accuracy"] == 1.0

    # Persisted runs must surface through /analytics/evaluation
    runs_resp = client.get("/api/v1/analytics/evaluation", headers=headers)
    assert runs_resp.status_code == 200
    assert len(runs_resp.json()["runs"]) == 5  # 4 retrieval + 1 e2e
