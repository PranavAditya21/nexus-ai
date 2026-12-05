"""Phase 2 tests: PDF validation, PyMuPDF extraction, chunking, Qdrant indexing, and isolation."""

from pathlib import Path
from typing import Generator

import pymupdf
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.api.routes.documents import get_document_service
from app.config import get_settings
from app.database.connection import get_db
from app.database.repositories.document_repo import DocumentRepository
from app.ingestion.chunker import chunk_extracted_pages
from app.ingestion.contextual_enrichment import build_contextual_enrichment
from app.ingestion.embeddings import DeterministicTestEmbedder
from app.ingestion.text_extractor import ExtractedPage
from app.ingestion.vector_store import QdrantVectorStore
from app.main import create_app
from app.services.document_service import DocumentService


def _make_sample_pdf(
    pages_content: list[str],
    title: str = "Enterprise Agentic RAG",
    author: str = "NEXUS Research",
    subject: str = "Hybrid Retrieval",
) -> bytes:
    """Create a real multi-page PDF in memory using PyMuPDF."""
    doc = pymupdf.open()
    doc.set_metadata({"title": title, "author": author, "subject": subject})
    for text in pages_content:
        page = doc.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(72, 72, 520, 750), text, fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture()
def qdrant_store() -> QdrantVectorStore:
    client = QdrantClient(":memory:")
    return QdrantVectorStore(client=client, collection_name="test_nexus_chunks")


@pytest.fixture()
def phase2_client(
    db_session: Session, qdrant_store: QdrantVectorStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))

    app = create_app()
    embedder = DeterministicTestEmbedder(dimension=384)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    def _override_doc_service() -> DocumentService:
        return DocumentService(db=db_session, embedder=embedder, vector_store=qdrant_store)

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_document_service] = _override_doc_service

    with TestClient(app) as test_client:
        yield test_client


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": email.split("@")[0]},
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_workspace(client: TestClient, headers: dict[str, str], name: str = "Test WS") -> str:
    resp = client.post("/api/v1/workspaces", json={"name": name}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_structure_aware_chunker_and_contextual_enrichment() -> None:
    pages = [
        ExtractedPage(
            page_number=1,
            text=(
                "1. Introduction\n\n"
                "Hybrid retrieval combines dense semantic vectors with sparse BM25 lexical matching. "
                "This dual approach improves recall on technical acronyms and conceptual queries.\n\n"
                "2. Reranking\n\n"
                "Cross-encoder rerankers jointly score the query and candidate chunk together."
            ),
            is_ocr=False,
            char_count=260,
        ),
        ExtractedPage(
            page_number=2,
            text=(
                "Reciprocal Rank Fusion merges candidate rankings without requiring score calibration. "
                "Page-level citations ensure every claim can be audited against the primary source."
            ),
            is_ocr=False,
            char_count=170,
        ),
    ]
    chunks = chunk_extracted_pages(
        pages=pages,
        document_id="doc-123",
        workspace_id="ws-123",
        chunk_size=220,
        chunk_overlap=40,
    )
    assert len(chunks) >= 2
    assert chunks[0].page_number == 1
    assert chunks[0].section_title == "1. Introduction"
    assert chunks[-1].page_end == 2
    assert all(c.content_hash for c in chunks)
    assert all(c.page_segments for c in chunks)

    raw_before = chunks[0].text
    enriched = build_contextual_enrichment(
        chunk=chunks[0],
        doc_title="RAG Architecture",
        original_filename="rag.pdf",
        enable_enrichment=True,
    )
    assert enriched is not None
    assert "RAG Architecture" in enriched
    assert raw_before in enriched
    assert chunks[0].text == raw_before  # Original text must never be overwritten


def test_upload_validation_rejects_bad_files(phase2_client: TestClient) -> None:
    headers = _auth_headers(phase2_client, "validator@nexus.ai")
    ws_id = _create_workspace(phase2_client, headers)

    # 1. Wrong extension
    r1 = phase2_client.post(
        f"/api/v1/workspaces/{ws_id}/documents?sync=true",
        files=[("files", ("notes.txt", b"hello world", "text/plain"))],
        headers=headers,
    )
    assert r1.status_code == 422

    # 2. Empty file
    r2 = phase2_client.post(
        f"/api/v1/workspaces/{ws_id}/documents?sync=true",
        files=[("files", ("empty.pdf", b"", "application/pdf"))],
        headers=headers,
    )
    assert r2.status_code == 422

    # 3. Invalid PDF signature / corrupted bytes
    r3 = phase2_client.post(
        f"/api/v1/workspaces/{ws_id}/documents?sync=true",
        files=[("files", ("fake.pdf", b"NOT A REAL PDF", "application/pdf"))],
        headers=headers,
    )
    assert r3.status_code == 422

    # 4. Valid %PDF- header but corrupted body
    r4 = phase2_client.post(
        f"/api/v1/workspaces/{ws_id}/documents?sync=true",
        files=[("files", ("corrupt.pdf", b"%PDF-1.7\n%corrupt_garbage", "application/pdf"))],
        headers=headers,
    )
    assert r4.status_code == 422


def test_blank_pdf_fails_explicitly_without_ocr(phase2_client: TestClient) -> None:
    headers = _auth_headers(phase2_client, "ocrcheck@nexus.ai")
    ws_id = _create_workspace(phase2_client, headers)
    blank_pdf = _make_sample_pdf([""])

    resp = phase2_client.post(
        f"/api/v1/workspaces/{ws_id}/documents?sync=true",
        files=[("files", ("scanned_blank.pdf", blank_pdf, "application/pdf"))],
        headers=headers,
    )
    assert resp.status_code == 201
    doc = resp.json()[0]
    assert doc["status"] == "failed"
    assert "No extractable text" in (doc["error_message"] or "")

    status_resp = phase2_client.get(f"/api/v1/documents/{doc['id']}/status", headers=headers)
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "failed"


def test_full_ingestion_reprocess_delete_and_isolation(
    phase2_client: TestClient, db_session: Session, qdrant_store: QdrantVectorStore
) -> None:
    alice_headers = _auth_headers(phase2_client, "alice_ingest@nexus.ai")
    bob_headers = _auth_headers(phase2_client, "bob_ingest@nexus.ai")
    ws_alice = _create_workspace(phase2_client, alice_headers, name="Alice WS")
    ws_bob = _create_workspace(phase2_client, bob_headers, name="Bob WS")

    pdf_bytes = _make_sample_pdf(
        [
            "1. Introduction\n\nNEXUS AI uses LangGraph for stateful agentic workflows.",
            "2. Hybrid Search\n\nDense Qdrant vectors and BM25 sparse scores are fused with RRF.",
            "3. Citations\n\nEvery generated factual claim is verified against source page text.",
        ]
    )

    # Upload with path-traversal filename; verify filename sanitization & full ingestion
    upload_resp = phase2_client.post(
        f"/api/v1/workspaces/{ws_alice}/documents?sync=true",
        files=[("files", ("../../secret_folder/paper_a.pdf", pdf_bytes, "application/pdf"))],
        headers=alice_headers,
    )
    assert upload_resp.status_code == 201, upload_resp.text
    doc = upload_resp.json()[0]
    doc_id = doc["id"]
    assert doc["original_filename"] == "paper_a.pdf"
    assert doc["status"] == "completed"
    assert doc["page_count"] == 3
    assert doc["title"] == "Enterprise Agentic RAG"
    assert doc["author"] == "NEXUS Research"

    # Duplicate upload in same workspace must fail with 409
    dup_resp = phase2_client.post(
        f"/api/v1/workspaces/{ws_alice}/documents?sync=true",
        files=[("files", ("paper_a_copy.pdf", pdf_bytes, "application/pdf"))],
        headers=alice_headers,
    )
    assert dup_resp.status_code == 409

    # Same file in Bob's workspace is allowed
    bob_upload = phase2_client.post(
        f"/api/v1/workspaces/{ws_bob}/documents?sync=true",
        files=[("files", ("paper_a.pdf", pdf_bytes, "application/pdf"))],
        headers=bob_headers,
    )
    assert bob_upload.status_code == 201

    # Verify DB pages & chunks
    repo = DocumentRepository(db_session)
    pages = repo.get_pages_for_document(doc_id)
    chunks = repo.get_chunks_for_document(doc_id)
    assert [p.page_number for p in pages] == [1, 2, 3]
    assert len(chunks) >= 3
    assert qdrant_store.count_document_chunks(ws_alice, doc_id) == len(chunks)

    # Idempotent reprocess must not duplicate Qdrant chunks
    reproc = phase2_client.post(f"/api/v1/documents/{doc_id}/reprocess?sync=true", headers=alice_headers)
    assert reproc.status_code == 200
    assert reproc.json()["status"] == "completed"
    assert qdrant_store.count_document_chunks(ws_alice, doc_id) == len(chunks)

    # Download PDF file works for Alice
    file_resp = phase2_client.get(f"/api/v1/documents/{doc_id}/file", headers=alice_headers)
    assert file_resp.status_code == 200
    assert file_resp.headers["content-type"] == "application/pdf"
    assert file_resp.content.startswith(b"%PDF-")

    # Bob is isolated from Alice's document
    assert phase2_client.get(f"/api/v1/documents/{doc_id}", headers=bob_headers).status_code == 404
    assert phase2_client.get(f"/api/v1/documents/{doc_id}/status", headers=bob_headers).status_code == 404
    assert phase2_client.get(f"/api/v1/documents/{doc_id}/file", headers=bob_headers).status_code == 404
    assert phase2_client.post(f"/api/v1/documents/{doc_id}/reprocess", headers=bob_headers).status_code == 404
    assert phase2_client.delete(f"/api/v1/documents/{doc_id}", headers=bob_headers).status_code == 404

    # Delete removes DB record and Qdrant vectors
    del_resp = phase2_client.delete(f"/api/v1/documents/{doc_id}", headers=alice_headers)
    assert del_resp.status_code == 204
    assert qdrant_store.count_document_chunks(ws_alice, doc_id) == 0
    assert phase2_client.get(f"/api/v1/documents/{doc_id}", headers=alice_headers).status_code == 404
