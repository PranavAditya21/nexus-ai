"""Chat orchestration service: LangGraph execution, SSE streaming, and citation persistence."""

import json
import time
import uuid
from typing import Any, Dict, Iterator, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graph import build_evidence_gathering_graph, build_research_graph
from app.agents.llm import LLMProvider, get_llm_provider
from app.agents.nodes.citation_verifier import verify_answer_citations
from app.agents.nodes.generation_node import (
    UNSUPPORTED_DEFAULT_MESSAGE,
    build_generation_prompts,
)
from app.agents.state import AgentState, VerifiedCitation
from app.api.schemas.chat import (
    ChatRequest,
    ChatResponse,
    CitationResponse,
    ConversationListResponse,
    ConversationResponse,
    FeedbackRequest,
    FeedbackResponse,
    MessageResponse,
    SuggestedQuestionsResponse,
)
from app.config import get_settings
from app.core.exceptions import NotFoundError
from app.database.models import Conversation, Document, Message, User
from app.database.repositories.chat_repo import ChatRepository
from app.database.repositories.retrieval_repo import RetrievalLogRepository
from app.dependencies import require_workspace_access
from app.ingestion.embeddings import EmbeddingProvider
from app.ingestion.vector_store import QdrantVectorStore
from app.retrieval.reranker import RerankerProvider, get_reranker_provider


def _sse_event(event: str, data: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


class ChatService:
    """Coordinates stateful research conversations, agent execution, streaming, and feedback."""

    def __init__(
        self,
        db: Session,
        llm: Optional[LLMProvider] = None,
        embedder: Optional[EmbeddingProvider] = None,
        vector_store: Optional[QdrantVectorStore] = None,
        reranker: Optional[RerankerProvider] = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.repo = ChatRepository(db)
        self.log_repo = RetrievalLogRepository(db)
        self._llm = llm
        self.embedder = embedder
        self.vector_store = vector_store
        self._reranker = reranker

    @property
    def llm(self) -> LLMProvider:
        if self._llm is None:
            self._llm = get_llm_provider()
        return self._llm

    @property
    def reranker(self) -> RerankerProvider:
        if self._reranker is None:
            self._reranker = get_reranker_provider()
        return self._reranker

    def _validate_document_ids(
        self, workspace_id: str, document_ids: Optional[List[str]]
    ) -> Optional[List[str]]:
        if not document_ids:
            return None
        unique_ids = list(dict.fromkeys(document_ids))
        owned_ids = set(
            self.db.scalars(
                select(Document.id).where(
                    Document.workspace_id == workspace_id,
                    Document.id.in_(unique_ids),
                )
            ).all()
        )
        if len(owned_ids) != len(unique_ids):
            raise NotFoundError("One or more requested documents were not found in this workspace")
        return unique_ids

    @staticmethod
    def _to_message_response(msg: Message) -> MessageResponse:
        citations = [
            CitationResponse(
                id=c.id,
                citation_index=c.citation_index,
                document_id=c.document_id,
                original_filename=c.document.original_filename if c.document else "",
                document_title=(c.document.title or c.document.original_filename) if c.document else "",
                chunk_id=c.chunk_id,
                page_number=c.page_number,
                page_end=c.page_end,
                quoted_text=c.quoted_text,
                relevance_score=c.relevance_score,
                verified=c.verified,
            )
            for c in sorted(msg.citations, key=lambda x: x.citation_index)
        ]
        return MessageResponse(
            id=msg.id,
            conversation_id=msg.conversation_id,
            role=msg.role,
            content=msg.content,
            confidence=msg.confidence,
            is_unsupported=msg.is_unsupported,
            unsupported_reason=msg.unsupported_reason,
            latency_ms=msg.latency_ms,
            execution_metadata=msg.execution_metadata,
            citations=citations,
            created_at=msg.created_at,
        )

    def _prepare_turn(
        self, payload: ChatRequest, user: User
    ) -> Tuple[Conversation, Message, List[Dict[str, str]], Optional[List[str]]]:
        require_workspace_access(payload.workspace_id, user, self.db, min_role="viewer")
        valid_doc_ids = self._validate_document_ids(payload.workspace_id, payload.document_ids)

        if payload.conversation_id:
            conv = self.repo.get_conversation(payload.conversation_id, user_id=user.id)
            if conv is None or conv.workspace_id != payload.workspace_id:
                raise NotFoundError("Conversation not found")
        else:
            title = payload.question.strip()[:77] + ("..." if len(payload.question.strip()) > 77 else "")
            conv = self.repo.create_conversation(
                workspace_id=payload.workspace_id,
                user_id=user.id,
                title=title,
            )

        prior_messages = self.repo.list_messages(conv.id)
        history = [
            {"role": m.role, "content": m.content}
            for m in prior_messages[-6:]
        ]
        user_msg = self.repo.add_user_message(conv, payload.question.strip())
        return conv, user_msg, history, valid_doc_ids

    def _log_retrieval(self, state: AgentState, workspace_id: str, user_id: str) -> None:
        meta = state.get("execution_metadata") or {}
        retrieved = state.get("retrieved_chunks") or []
        reranked = state.get("reranked_chunks") or []
        evidence = state.get("evidence") or []
        self.log_repo.create(
            workspace_id=workspace_id,
            user_id=user_id,
            request_id=str(uuid.uuid4()),
            query=state["original_question"],
            rewritten_query=state.get("rewritten_question"),
            dense_results=[],
            sparse_results=[],
            fused_results=[c.to_diagnostic_dict() for c in retrieved],
            reranked_results=[c.to_diagnostic_dict() for c in reranked],
            final_evidence=[c.to_diagnostic_dict() for c in evidence],
            retrieval_latency_ms=float(meta.get("retrieval_latency_ms", 0.0)),
            rerank_latency_ms=float(meta.get("rerank_latency_ms", 0.0)),
        )

    def chat(self, payload: ChatRequest, user: User) -> ChatResponse:
        """Execute synchronous LangGraph research workflow and persist messages & citations."""
        # Validate LLM provider configuration early
        llm_client = self.llm
        conv, user_msg, history, valid_doc_ids = self._prepare_turn(payload, user)

        t0 = time.perf_counter()
        graph = build_research_graph(
            db=self.db,
            llm=llm_client,
            embedder=self.embedder,
            vector_store=self.vector_store,
            reranker=self.reranker,
        )
        result = graph.invoke(
            {
                "user_id": user.id,
                "workspace_id": payload.workspace_id,
                "conversation_id": conv.id,
                "document_ids": valid_doc_ids,
                "research_mode": payload.research_mode,
                "top_k": payload.top_k,
                "rerank_top_k": payload.rerank_top_k,
                "original_question": payload.question.strip(),
                "conversation_context": history,
                "retry_count": 0,
                "max_retries": self.settings.max_agent_retries,
                "execution_metadata": {},
            }
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self._log_retrieval(result, payload.workspace_id, user.id)

        meta = dict(result.get("execution_metadata") or {})
        supporting_docs = list(meta.get("supporting_documents") or [])
        citations: List[VerifiedCitation] = list(result.get("citations") or [])

        assistant_msg = self.repo.add_assistant_message(
            conversation=conv,
            content=result["answer"],
            citations=citations,
            confidence=float(result.get("confidence", 0.0)),
            is_unsupported=bool(result.get("is_unsupported", False)),
            unsupported_reason=result.get("unsupported_reason"),
            latency_ms=latency_ms,
            execution_metadata=meta,
        )

        return ChatResponse(
            conversation_id=conv.id,
            conversation_title=conv.title,
            user_message=self._to_message_response(user_msg),
            assistant_message=self._to_message_response(assistant_msg),
            supporting_documents=supporting_docs,
        )

    def stream_chat(self, payload: ChatRequest, user: User) -> Iterator[str]:
        """Execute evidence gathering, stream tokens via SSE, and emit verified citations on 'done'."""
        llm_client = self.llm
        conv, user_msg, history, valid_doc_ids = self._prepare_turn(payload, user)

        def _generator() -> Iterator[str]:
            t0 = time.perf_counter()
            try:
                yield _sse_event(
                    "status",
                    {
                        "stage": "retrieving_and_grading",
                        "conversation_id": conv.id,
                        "user_message_id": user_msg.id,
                    },
                )

                evidence_graph = build_evidence_gathering_graph(
                    db=self.db,
                    llm=llm_client,
                    embedder=self.embedder,
                    vector_store=self.vector_store,
                    reranker=self.reranker,
                )
                state = evidence_graph.invoke(
                    {
                        "user_id": user.id,
                        "workspace_id": payload.workspace_id,
                        "conversation_id": conv.id,
                        "document_ids": valid_doc_ids,
                        "research_mode": payload.research_mode,
                        "top_k": payload.top_k,
                        "rerank_top_k": payload.rerank_top_k,
                        "original_question": payload.question.strip(),
                        "conversation_context": history,
                        "retry_count": 0,
                        "max_retries": self.settings.max_agent_retries,
                        "execution_metadata": {},
                    }
                )
                self._log_retrieval(state, payload.workspace_id, user.id)

                meta = dict(state.get("execution_metadata") or {})
                evidence = state.get("evidence") or []
                supporting_docs = list(
                    dict.fromkeys(c.original_filename for c in evidence if c.original_filename)
                )
                meta["supporting_documents"] = supporting_docs
                meta["retry_count"] = int(state.get("retry_count", 0))

                if state.get("evidence_status") == "insufficient":
                    answer = UNSUPPORTED_DEFAULT_MESSAGE
                    yield _sse_event("token", {"token": answer})
                    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    assistant_msg = self.repo.add_assistant_message(
                        conversation=conv,
                        content=answer,
                        citations=[],
                        confidence=0.0,
                        is_unsupported=True,
                        unsupported_reason=state.get("unsupported_reason")
                        or "Insufficient evidence in uploaded documents.",
                        latency_ms=latency_ms,
                        execution_metadata=meta,
                    )
                    resp_obj = ChatResponse(
                        conversation_id=conv.id,
                        conversation_title=conv.title,
                        user_message=self._to_message_response(user_msg),
                        assistant_message=self._to_message_response(assistant_msg),
                        supporting_documents=[],
                    )
                    yield _sse_event("done", resp_obj.model_dump(mode="json"))
                    return

                yield _sse_event("status", {"stage": "generating"})
                system_prompt, user_prompt, injection_detected = build_generation_prompts(state)
                if injection_detected:
                    meta["prompt_injection_detected"] = True
                meta["llm_provider"] = llm_client.provider_name
                meta["llm_model"] = llm_client.model_name

                chunks_buf: List[str] = []
                for token in llm_client.stream(system_prompt=system_prompt, user_prompt=user_prompt):
                    chunks_buf.append(token)
                    yield _sse_event("token", {"token": token})

                raw_answer = "".join(chunks_buf).strip() or UNSUPPORTED_DEFAULT_MESSAGE
                yield _sse_event("status", {"stage": "verifying_citations"})

                cleaned_answer, citations, confidence, cit_diag = verify_answer_citations(
                    answer=raw_answer,
                    evidence=evidence,
                    workspace_id=payload.workspace_id,
                    db=self.db,
                )
                meta.update(cit_diag)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

                assistant_msg = self.repo.add_assistant_message(
                    conversation=conv,
                    content=cleaned_answer,
                    citations=citations,
                    confidence=confidence,
                    is_unsupported=False,
                    unsupported_reason=None,
                    latency_ms=latency_ms,
                    execution_metadata=meta,
                )
                resp_obj = ChatResponse(
                    conversation_id=conv.id,
                    conversation_title=conv.title,
                    user_message=self._to_message_response(user_msg),
                    assistant_message=self._to_message_response(assistant_msg),
                    supporting_documents=supporting_docs,
                )
                yield _sse_event("done", resp_obj.model_dump(mode="json"))
            except Exception as exc:
                yield _sse_event("error", {"detail": str(exc)})

        return _generator()

    def list_conversations(
        self,
        user: User,
        workspace_id: Optional[str] = None,
        offset: int = 0,
        limit: int = 50,
    ) -> ConversationListResponse:
        if workspace_id:
            require_workspace_access(workspace_id, user, self.db, min_role="viewer")
        items, total = self.repo.list_conversations(
            user_id=user.id, workspace_id=workspace_id, offset=offset, limit=limit
        )
        return ConversationListResponse(
            items=[ConversationResponse.model_validate(c) for c in items],
            total=total,
        )

    def get_conversation(self, conversation_id: str, user: User) -> ConversationResponse:
        conv = self.repo.get_conversation(conversation_id, user_id=user.id)
        if conv is None:
            raise NotFoundError("Conversation not found")
        require_workspace_access(conv.workspace_id, user, self.db, min_role="viewer")
        return ConversationResponse.model_validate(conv)

    def get_messages(self, conversation_id: str, user: User) -> List[MessageResponse]:
        conv = self.repo.get_conversation(conversation_id, user_id=user.id)
        if conv is None:
            raise NotFoundError("Conversation not found")
        require_workspace_access(conv.workspace_id, user, self.db, min_role="viewer")
        msgs = self.repo.list_messages(conv.id)
        return [self._to_message_response(m) for m in msgs]

    def delete_conversation(self, conversation_id: str, user: User) -> None:
        conv = self.repo.get_conversation(conversation_id, user_id=user.id)
        if conv is None:
            raise NotFoundError("Conversation not found")
        require_workspace_access(conv.workspace_id, user, self.db, min_role="viewer")
        self.repo.delete_conversation(conv)

    def submit_feedback(
        self, message_id: str, payload: FeedbackRequest, user: User
    ) -> FeedbackResponse:
        msg = self.repo.get_message_for_user(message_id=message_id, user_id=user.id)
        if msg is None:
            raise NotFoundError("Message not found")
        fb = self.repo.upsert_feedback(
            message_id=msg.id, user_id=user.id, rating=payload.rating, comment=payload.comment
        )
        return FeedbackResponse(
            id=fb.id,
            message_id=fb.message_id,
            rating=fb.rating,
            comment=fb.comment,
            created_at=fb.created_at,
        )

    def get_suggested_questions(self, workspace_id: str, user: User) -> SuggestedQuestionsResponse:
        require_workspace_access(workspace_id, user, self.db, min_role="viewer")
        docs = self.repo.get_document_titles_for_workspace(workspace_id, limit=4)
        if not docs:
            return SuggestedQuestionsResponse(workspace_id=workspace_id, questions=[])

        questions: List[str] = []
        first_name = docs[0].title or docs[0].original_filename
        questions.append(f"Summarize the key findings and methodology in {first_name}.")
        questions.append(f"What limitations or assumptions are noted in {first_name}?")
        if len(docs) >= 2:
            second_name = docs[1].title or docs[1].original_filename
            questions.append(
                f"Compare the methodology and evaluation metrics between {first_name} and {second_name}."
            )
        return SuggestedQuestionsResponse(workspace_id=workspace_id, questions=questions)
