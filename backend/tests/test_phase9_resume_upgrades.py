"""Phase 9 tests: 1-Click Demo seeding, multi-format (.md/.txt/.docx) import, and interactive benchmark trigger."""

import io
import zipfile
from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.api.routes.analytics import get_evaluation_service
from app.api.routes.auth import get_demo_service
from app.api.routes.documents import get_document_service
from app.config import get_settings
from app.core.rate_limit import rate_limiter
from app.database.connection import get_db
from app.ingestion.embeddings import DeterministicTestEmbedder
from app.ingestion.vector_store import QdrantVectorStore
from app.main import create_app
from app.retrieval.reranker import LexicalOverlapReranker
from app.services.demo_service import DemoSeedService
from app.services.document_service import DocumentService
from app.services.evaluation_service import EvaluationService


def _make_sample_docx(paragraphs: list[str]) -> bytes:
    """Create a valid minimal .docx archive in memory for multi-format ingestion tests."""
    p_xml = "".join(
        f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{p_xml}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


@pytest.fixture()
def phase9_client(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    settings = get_settings()
    rate_limiter.reset()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))

    qdrant_store = QdrantVectorStore(client=QdrantClient(":memory:"), collection_name="test_phase9")
    embedder = DeterministicTestEmbedder(dimension=384)
    reranker = LexicalOverlapReranker()
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_document_service] = lambda: DocumentService(
        db=db_session, embedder=embedder, vector_store=qdrant_store
    )
    app.dependency_overrides[get_demo_service] = lambda: DemoSeedService(
        db=db_session, embedder=embedder, vector_store=qdrant_store, reranker=reranker
    )
    app.dependency_overrides[get_evaluation_service] = lambda: EvaluationService(
        db=db_session, embedder=embedder, vector_store=qdrant_store, reranker=reranker
    )

    with TestClient(app) as client:
        yield client


def test_demo_login_seeds_workspace_documents_and_benchmark_idempotently(
    phase9_client: TestClient,
) -> None:
    r1 = phase9_client.post("/api/v1/auth/demo")
    assert r1.status_code == 200, r1.text
    token = r1.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws_resp = phase9_client.get("/api/v1/workspaces", headers=headers)
    assert ws_resp.status_code == 200
    workspaces = ws_resp.json()["items"]
    assert len(workspaces) == 1
    ws_id = workspaces[0]["id"]
    assert workspaces[0]["document_count"] >= 3

    docs_resp = phase9_client.get(f"/api/v1/workspaces/{ws_id}/documents", headers=headers)
    assert docs_resp.status_code == 200
    assert all(d["status"] == "completed" for d in docs_resp.json()["items"])

    eval_resp = phase9_client.get("/api/v1/analytics/evaluation", headers=headers)
    assert eval_resp.status_code == 200
    assert len(eval_resp.json()["runs"]) == 4

    # Calling demo login again should reuse seeded workspace cleanly without duplicating docs
    r2 = phase9_client.post("/api/v1/auth/demo")
    assert r2.status_code == 200
    docs_after = phase9_client.get(f"/api/v1/workspaces/{ws_id}/documents", headers=headers)
    assert docs_after.json()["total"] == docs_resp.json()["total"]


def test_multi_format_import_and_interactive_evaluate_endpoint(
    phase9_client: TestClient,
) -> None:
    reg = phase9_client.post(
        "/api/v1/auth/register",
        json={"email": "import_user@nexus.ai", "password": "StrongPass123!", "full_name": "Importer"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    ws_id = phase9_client.post("/api/v1/workspaces", json={"name": "MultiFormat WS"}, headers=headers).json()["id"]

    # Import Markdown + DOCX files and verify PDF conversion + indexing + file streaming
    docx_bytes = _make_sample_docx(
        ["NEXUS Hybrid Architecture combines dense embeddings with BM25 lexical matching."]
    )
    imp = phase9_client.post(
        f"/api/v1/workspaces/{ws_id}/documents/import?sync=true",
        files=[
            ("files", ("research_notes.md", b"# Notes\n\nRRF constant k=60 fuses candidate rankings.", "text/markdown")),
            (
                "files",
                (
                    "architecture.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
        ],
        headers=headers,
    )
    assert imp.status_code == 201, imp.text
    docs = imp.json()
    assert len(docs) == 2
    assert all(d["status"] == "completed" for d in docs)
    assert {d["original_filename"] for d in docs} == {"research_notes.pdf", "architecture.pdf"}

    # Converted file should stream back as %PDF- for the in-app PDF.js viewer
    pdf_stream = phase9_client.get(f"/api/v1/documents/{docs[0]['id']}/file", headers=headers)
    assert pdf_stream.status_code == 200
    assert pdf_stream.content.startswith(b"%PDF-")

    # Unsupported extension rejected cleanly
    bad = phase9_client.post(
        f"/api/v1/workspaces/{ws_id}/documents/import?sync=true",
        files=[("files", ("script.exe", b"MZ...", "application/octet-stream"))],
        headers=headers,
    )
    assert bad.status_code == 422

    # Trigger interactive 4-way retrieval benchmark on this custom workspace
    bench = phase9_client.post(
        "/api/v1/analytics/evaluate",
        json={"workspace_id": ws_id, "top_k": 10, "eval_k": 5},
        headers=headers,
    )
    assert bench.status_code == 200, bench.text
    runs = bench.json()["runs"]
    assert len(runs) == 4
    assert {r["config_name"] for r in runs} == {
        "retrieval:dense_only",
        "retrieval:sparse_only",
        "retrieval:hybrid_rrf",
        "retrieval:hybrid_rrf_rerank",
    }
