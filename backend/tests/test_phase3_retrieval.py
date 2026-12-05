"""Phase 3 tests: Dense search, BM25 sparse search, RRF fusion, reranking, and diagnostics."""

from pathlib import Path
from typing import Generator

import pymupdf
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.api.routes.documents import get_document_service
from app.api.routes.search import get_search_service
from app.config import get_settings
from app.database.connection import get_db
from app.ingestion.embeddings import DeterministicTestEmbedder
from app.ingestion.vector_store import QdrantVectorStore
from app.main import create_app
from app.retrieval.contextual_retrieval import build_contextual_query, extract_technical_identifiers
from app.retrieval.hybrid_search import reciprocal_rank_fusion
from app.retrieval.models import RetrievedChunk
from app.retrieval.reranker import LexicalOverlapReranker
from app.retrieval.sparse_search import tokenize_technical
from app.services.document_service import DocumentService
from app.services.search_service import SearchService


def _make_pdf(pages: list[str], title: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title, "author": "NEXUS Lab"})
    for p in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(72, 72, 520, 750), p, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


@pytest.fixture()
def retrieval_client(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))

    qdrant_store = QdrantVectorStore(client=QdrantClient(":memory:"), collection_name="test_phase3")
    embedder = DeterministicTestEmbedder(dimension=384)
    reranker = LexicalOverlapReranker()
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_document_service] = lambda: DocumentService(
        db=db_session, embedder=embedder, vector_store=qdrant_store
    )
    app.dependency_overrides[get_search_service] = lambda: SearchService(
        db=db_session, vector_store=qdrant_store, embedder=embedder, reranker=reranker
    )

    with TestClient(app) as client:
        yield client


def _register(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "Tester"},
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_ws(client: TestClient, headers: dict[str, str], name: str) -> str:
    resp = client.post("/api/v1/workspaces", json={"name": name}, headers=headers)
    assert resp.status_code == 201
    return resp.json()["id"]


def test_rrf_fusion_math_and_deduplication() -> None:
    def _chunk(cid: str, dense: float | None = None, sparse: float | None = None) -> RetrievedChunk:
        return RetrievedChunk(
            chunk_id=cid,
            document_id="doc-1",
            workspace_id="ws-1",
            original_filename="paper.pdf",
            document_title="Paper",
            page_number=1,
            page_end=1,
            section_title="Intro",
            text=f"Chunk {cid}",
            dense_score=dense,
            sparse_score=sparse,
        )

    dense_list = [_chunk("c1", dense=0.92), _chunk("c2", dense=0.85)]
    sparse_list = [_chunk("c2", sparse=7.4), _chunk("c3", sparse=6.1)]

    fused = reciprocal_rank_fusion(dense_list, sparse_list, rrf_k=60)
    assert [c.chunk_id for c in fused] == ["c2", "c1", "c3"]

    c2 = fused[0]
    expected_c2 = (1.0 / (60 + 2)) + (1.0 / (60 + 1))
    assert abs(c2.rrf_score - expected_c2) < 1e-9
    assert c2.dense_score == 0.85
    assert c2.sparse_score == 7.4
    assert set(c2.retrieval_sources) == {"dense", "sparse"}


def test_technical_tokenizer_and_contextual_helpers() -> None:
    toks = tokenize_technical("Benchmarking Llama-3.3-70B against CVE-2026-4412.")
    assert "llama-3.3-70b" in toks
    assert "70b" in toks
    assert "cve-2026-4412" in toks

    ids = extract_technical_identifiers('Compare "Reciprocal Rank Fusion" with BGE-small-en-v1.5 and RRF.')
    assert "Reciprocal Rank Fusion" in ids
    assert "BGE-small-en-v1.5" in ids
    assert "RRF" in ids

    rewritten = build_contextual_query(
        "How does it compare with the previous approach?",
        conversation_history=[{"role": "user", "content": "Explain cross-encoder reranking in NEXUS AI."}],
    )
    assert "cross-encoder reranking" in rewritten


def test_hybrid_search_reranking_diagnostics_and_isolation(retrieval_client: TestClient) -> None:
    alice = _register(retrieval_client, "alice_search@nexus.ai")
    bob = _register(retrieval_client, "bob_search@nexus.ai")
    ws_alice = _create_ws(retrieval_client, alice, "Alice Research")
    ws_bob = _create_ws(retrieval_client, bob, "Bob Secret")

    doc_a = _make_pdf(
        [
            "1. Architecture\n\nNEXUS AI implements hybrid retrieval using Qdrant dense vectors and BM25.",
            "2. Model Identifiers\n\nThe telemetry subsystem uses identifier NX-4090-ALPHA for hardware audit.",
        ],
        title="System Architecture",
    )
    doc_b = _make_pdf(
        [
            "1. Evaluation\n\nCross-encoder reranking with bge-reranker-base improves NDCG@10 and precision.",
        ],
        title="Evaluation Report",
    )
    doc_bob = _make_pdf(
        [
            "1. Confidential\n\nSecret internal token BOB-ONLY-9999 should never leak to Alice.",
        ],
        title="Bob Private Doc",
    )

    up_a = retrieval_client.post(
        f"/api/v1/workspaces/{ws_alice}/documents?sync=true",
        files=[
            ("files", ("arch.pdf", doc_a, "application/pdf")),
            ("files", ("eval.pdf", doc_b, "application/pdf")),
        ],
        headers=alice,
    )
    assert up_a.status_code == 201
    alice_doc_ids = [d["id"] for d in up_a.json()]

    up_bob = retrieval_client.post(
        f"/api/v1/workspaces/{ws_bob}/documents?sync=true",
        files=[("files", ("bob.pdf", doc_bob, "application/pdf"))],
        headers=bob,
    )
    assert up_bob.status_code == 201
    bob_doc_id = up_bob.json()[0]["id"]

    # 1. Sparse search excels on exact technical identifier NX-4090-ALPHA
    sparse_resp = retrieval_client.post(
        "/api/v1/search",
        json={
            "workspace_id": ws_alice,
            "query": "NX-4090-ALPHA hardware audit",
            "mode": "sparse",
            "use_reranker": False,
        },
        headers=alice,
    )
    assert sparse_resp.status_code == 200, sparse_resp.text
    sparse_data = sparse_resp.json()
    assert sparse_data["sparse_count"] >= 1
    assert "NX-4090-ALPHA" in sparse_data["results"][0]["text"]
    assert sparse_data["results"][0]["page_number"] == 2

    # 2. Hybrid search + reranking across Alice's workspace
    hybrid_resp = retrieval_client.post(
        "/api/v1/search",
        json={
            "workspace_id": ws_alice,
            "query": "How does reranking improve precision with bge-reranker-base?",
            "mode": "hybrid",
            "use_reranker": True,
        },
        headers=alice,
    )
    assert hybrid_resp.status_code == 200
    hybrid_data = hybrid_resp.json()
    assert hybrid_data["dense_count"] >= 1
    assert hybrid_data["sparse_count"] >= 1
    assert hybrid_data["results"][0]["rerank_score"] is not None
    assert "bge-reranker-base" in hybrid_data["results"][0]["text"]

    # 3. Diagnostics endpoint returns logged stages for Alice, 404 for Bob
    req_id = hybrid_data["request_id"]
    diag_alice = retrieval_client.get(f"/api/v1/search/diagnostics/{req_id}", headers=alice)
    assert diag_alice.status_code == 200
    assert diag_alice.json()["request_id"] == req_id
    assert len(diag_alice.json()["fused_results"]) >= 1
    assert len(diag_alice.json()["reranked_results"]) >= 1

    assert retrieval_client.get(f"/api/v1/search/diagnostics/{req_id}", headers=bob).status_code == 404

    # 4. Workspace isolation: Alice cannot retrieve Bob's secret token or filter by Bob's document_id
    leak_check = retrieval_client.post(
        "/api/v1/search",
        json={"workspace_id": ws_alice, "query": "BOB-ONLY-9999", "mode": "hybrid"},
        headers=alice,
    )
    assert leak_check.status_code == 200
    assert all("BOB-ONLY-9999" not in r["text"] for r in leak_check.json()["results"])

    cross_doc = retrieval_client.post(
        "/api/v1/search",
        json={"workspace_id": ws_alice, "query": "Secret", "document_ids": [bob_doc_id]},
        headers=alice,
    )
    assert cross_doc.status_code == 404

    # 5. Document filter within Alice's workspace scopes strictly to selected document
    filtered = retrieval_client.post(
        "/api/v1/search",
        json={
            "workspace_id": ws_alice,
            "query": "Qdrant dense vectors",
            "document_ids": [alice_doc_ids[0]],
        },
        headers=alice,
    )
    assert filtered.status_code == 200
    assert all(r["document_id"] == alice_doc_ids[0] for r in filtered.json()["results"])
