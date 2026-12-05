"""Chat, conversation history, SSE streaming, feedback, and suggestions routes."""

from typing import List, Optional, Union

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationListResponse,
    ConversationResponse,
    FeedbackRequest,
    FeedbackResponse,
    MessageResponse,
    SuggestedQuestionsResponse,
)
from app.database.connection import get_db
from app.database.models import User
from app.dependencies import get_current_user
from app.services.chat_service import ChatService

router = APIRouter(tags=["Chat & Conversations"])


def get_chat_service(db: Session = Depends(get_db)) -> ChatService:
    """Dependency factory so tests can inject deterministic LLM/embedder/reranker."""
    return ChatService(db=db)


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> Union[ChatResponse, StreamingResponse]:
    """Execute the Agentic RAG workflow; returns JSON or SSE stream when payload.stream=True."""
    if payload.stream:
        stream_iter = service.stream_chat(payload=payload, user=current_user)
        return StreamingResponse(
            stream_iter,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    return service.chat(payload=payload, user=current_user)


@router.get("/conversations", response_model=ConversationListResponse)
def list_conversations(
    workspace_id: Optional[str] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> ConversationListResponse:
    """List conversations belonging to the current user (optionally filtered by workspace)."""
    return service.list_conversations(
        user=current_user,
        workspace_id=workspace_id,
        offset=offset,
        limit=limit,
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> ConversationResponse:
    """Fetch a conversation belonging to the authenticated user."""
    return service.get_conversation(conversation_id=conversation_id, user=current_user)


@router.get("/conversations/{conversation_id}/messages", response_model=List[MessageResponse])
def get_conversation_messages(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> List[MessageResponse]:
    """Fetch all messages and verified citations in a conversation."""
    return service.get_messages(conversation_id=conversation_id, user=current_user)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> Response:
    """Delete a conversation and cascade-remove its messages and citations."""
    service.delete_conversation(conversation_id=conversation_id, user=current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/messages/{message_id}/feedback", response_model=FeedbackResponse)
def submit_message_feedback(
    message_id: str,
    payload: FeedbackRequest,
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> FeedbackResponse:
    """Record thumbs-up (+1) or thumbs-down (-1) feedback on an assistant response."""
    return service.submit_feedback(message_id=message_id, payload=payload, user=current_user)


@router.get("/workspaces/{workspace_id}/suggestions", response_model=SuggestedQuestionsResponse)
def get_workspace_suggestions(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
) -> SuggestedQuestionsResponse:
    """Generate research question suggestions grounded in indexed workspace documents."""
    return service.get_suggested_questions(workspace_id=workspace_id, user=current_user)
