"""Phase 5 integration tests: Chat, SSE streaming, citations, feedback, and real analytics."""

import json
from pathlib import Path
from typing import Generator

import pymupdf
import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.agents.llm import MockLLMProvider
from app.api.routes.chat import get_chat_service
from app.api.routes.documents import get_document_service
from app.config import get_settings
from app.database.connection import get_db
from app.ingestion.embeddings import DeterministicTestEmbedder
from app.ingestion.vector_store import QdrantVectorStore
from app.main import create_app
from app.retrieval.reranker import LexicalOverlapReranker
from app.services.chat_service import ChatService
from app.services.document_service import DocumentService


def _make_pdf(pages: list[str], title: str) -> bytes:
    doc = pymupdf.open()
    doc.set_metadata({"title": title, "author": "NEXUS Research"})
    for p in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(72, 72, 520, 750), p, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def _parse_sse(raw_text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_json = "{}"
        for line in block.split("\n"):
            if line.startswith("event: "):
                event_name = line[len("event: ") :].strip()
            elif line.startswith("data: "):
                data_json = line[len("data: ") :].strip()
        events.append((event_name, json.loads(data_json)))
    return events


@pytest.fixture()
def phase5_client(
    db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))

    qdrant_store = QdrantVectorStore(client=QdrantClient(":memory:"), collection_name="test_phase5")
    embedder = DeterministicTestEmbedder(dimension=384)
    reranker = LexicalOverlapReranker()
    llm = MockLLMProvider()
    app = create_app()

    def _override_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_document_service] = lambda: DocumentService(
        db=db_session, embedder=embedder, vector_store=qdrant_store
    )
    app.dependency_overrides[get_chat_service] = lambda: ChatService(
        db=db_session, llm=llm, embedder=embedder, vector_store=qdrant_store, reranker=reranker
    )

    with TestClient(app) as client:
        yield client


def _register(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPass123!", "full_name": "Researcher"},
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_ws(client: TestClient, headers: dict[str, str], name: str) -> str:
    resp = client.post("/api/v1/workspaces", json={"name": name}, headers=headers)
    assert resp.status_code == 201
    return resp.json()["id"]


def test_chat_streaming_citations_feedback_and_analytics(phase5_client: TestClient) -> None:
    alice = _register(phase5_client, "alice_chat@nexus.ai")
    bob = _register(phase5_client, "bob_chat@nexus.ai")
    ws_alice = _create_ws(phase5_client, alice, "Alice RAG Workspace")

    # Suggestions before uploading documents should be empty (never fabricated)
    empty_sugg = phase5_client.get(f"/api/v1/workspaces/{ws_alice}/suggestions", headers=alice)
    assert empty_sugg.status_code == 200
    assert empty_sugg.json()["questions"] == []

    # Upload & ingest a 2-page PDF
    pdf_bytes = _make_pdf(
        [
            "1. Architecture\n\nNEXUS AI uses FastAPI and PostgreSQL for workspace-isolated research.",
            "2. Retrieval Engine\n\nHybrid retrieval combines Qdrant dense vectors and BM25 using Reciprocal Rank Fusion.",
        ],
        title="NEXUS Whitepaper",
    )
    up = phase5_client.post(
        f"/api/v1/workspaces/{ws_alice}/documents?sync=true",
        files=[("files", ("whitepaper.pdf", pdf_bytes, "application/pdf"))],
        headers=alice,
    )
    assert up.status_code == 201
    doc_id = up.json()[0]["id"]

    # Suggestions now reflect real uploaded document
    sugg = phase5_client.get(f"/api/v1/workspaces/{ws_alice}/suggestions", headers=alice)
    assert sugg.status_code == 200
    assert any("NEXUS Whitepaper" in q for q in sugg.json()["questions"])

    # 1. Non-streaming chat turn
    chat_resp = phase5_client.post(
        "/api/v1/chat",
        json={
            "workspace_id": ws_alice,
            "question": "How does hybrid retrieval work with Qdrant and BM25?",
            "stream": False,
        },
        headers=alice,
    )
    assert chat_resp.status_code == 200, chat_resp.text
    data = chat_resp.json()
    conv_id = data["conversation_id"]
    assistant_msg = data["assistant_message"]
    assert assistant_msg["is_unsupported"] is False
    assert "[1]" in assistant_msg["content"]
    assert len(assistant_msg["citations"]) >= 1
    assert assistant_msg["citations"][0]["document_id"] == doc_id
    assert assistant_msg["citations"][0]["page_number"] == 2
    assert assistant_msg["citations"][0]["verified"] is True

    # 2. Streaming SSE chat turn (unsupported question in same conversation)
    with phase5_client.stream(
        "POST",
        "/api/v1/chat",
        json={
            "workspace_id": ws_alice,
            "conversation_id": conv_id,
            "question": "What is the CEO's home address?",
            "stream": True,
        },
        headers=alice,
    ) as stream_resp:
        assert stream_resp.status_code == 200
        raw_sse = "".join(stream_resp.iter_text())

    events = _parse_sse(raw_sse)
    event_names = [e[0] for e in events]
    assert "status" in event_names
    assert "token" in event_names
    assert event_names[-1] == "done"
    done_payload = events[-1][1]
    assert done_payload["conversation_id"] == conv_id
    assert done_payload["assistant_message"]["is_unsupported"] is True
    assert done_payload["assistant_message"]["citations"] == []

    # 3. Streaming SSE chat turn (supported question with final verified citations)
    with phase5_client.stream(
        "POST",
        "/api/v1/chat",
        json={
            "workspace_id": ws_alice,
            "conversation_id": conv_id,
            "question": "What database does NEXUS AI use for workspace-isolated research?",
            "stream": True,
        },
        headers=alice,
    ) as stream_resp2:
        assert stream_resp2.status_code == 200
        raw_sse2 = "".join(stream_resp2.iter_text())

    events2 = _parse_sse(raw_sse2)
    assert events2[-1][0] == "done"
    done2 = events2[-1][1]
    assert done2["assistant_message"]["is_unsupported"] is False
    assert len(done2["assistant_message"]["citations"]) >= 1
    assert done2["assistant_message"]["citations"][0]["verified"] is True

    # 4. Conversation messages history (3 user + 3 assistant = 6 messages)
    msgs_resp = phase5_client.get(f"/api/v1/conversations/{conv_id}/messages", headers=alice)
    assert msgs_resp.status_code == 200
    assert len(msgs_resp.json()) == 6

    # Bob is isolated from Alice's conversation & messages
    assert phase5_client.get(f"/api/v1/conversations/{conv_id}", headers=bob).status_code == 404
    assert phase5_client.get(f"/api/v1/conversations/{conv_id}/messages", headers=bob).status_code == 404
    assert phase5_client.delete(f"/api/v1/conversations/{conv_id}", headers=bob).status_code == 404

    # 5. Feedback submission & isolation
    msg_id = assistant_msg["id"]
    fb_resp = phase5_client.post(
        f"/api/v1/messages/{msg_id}/feedback",
        json={"rating": 1, "comment": "Accurate page-level citation"},
        headers=alice,
    )
    assert fb_resp.status_code == 200
    assert fb_resp.json()["rating"] == 1
    assert (
        phase5_client.post(
            f"/api/v1/messages/{msg_id}/feedback", json={"rating": -1}, headers=bob
        ).status_code
        == 404
    )

    # 6. Real analytics reflect exact measured counts
    overview = phase5_client.get("/api/v1/analytics/overview", headers=alice).json()
    assert overview["total_workspaces"] == 1
    assert overview["total_documents"] == 1
    assert overview["indexed_documents"] == 1
    assert overview["total_conversations"] == 1
    assert overview["total_messages"] == 6
    assert overview["citation_coverage"] == 1.0  # Both supported assistant msgs had verified citations
    assert round(overview["unsupported_question_rate"], 2) == 0.33  # 1 of 3 assistant msgs

    retrieval_metrics = phase5_client.get("/api/v1/analytics/retrieval", headers=alice).json()
    assert retrieval_metrics["total_queries"] == 3

    # Bob's analytics show zero across the board
    bob_overview = phase5_client.get("/api/v1/analytics/overview", headers=bob).json()
    assert bob_overview["total_documents"] == 0
    assert bob_overview["total_conversations"] == 0

    # Delete conversation works for Alice
    assert phase5_client.delete(f"/api/v1/conversations/{conv_id}", headers=alice).status_code == 204
    assert phase5_client.get(f"/api/v1/conversations/{conv_id}", headers=alice).status_code == 404
