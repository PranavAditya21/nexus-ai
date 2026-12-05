"""Repository for conversations, messages, citations, and user feedback."""

from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.agents.state import VerifiedCitation
from app.database.models import Conversation, Document, Message, MessageCitation, UserFeedback


class ChatRepository:
    """Encapsulates workspace- and user-scoped conversation & message persistence."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_conversation(self, workspace_id: str, user_id: str, title: str) -> Conversation:
        conv = Conversation(
            workspace_id=workspace_id,
            user_id=user_id,
            title=title.strip()[:255] or "New Research Conversation",
        )
        self.db.add(conv)
        self.db.commit()
        self.db.refresh(conv)
        return conv

    def get_conversation(self, conversation_id: str, user_id: str) -> Optional[Conversation]:
        return self.db.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        )

    def list_conversations(
        self,
        user_id: str,
        workspace_id: Optional[str] = None,
        offset: int = 0,
        limit: int = 50,
    ) -> Tuple[List[Conversation], int]:
        base = select(Conversation).where(Conversation.user_id == user_id)
        if workspace_id:
            base = base.where(Conversation.workspace_id == workspace_id)
        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        items = list(
            self.db.scalars(
                base.order_by(Conversation.updated_at.desc()).offset(offset).limit(limit)
            ).all()
        )
        return items, total

    def delete_conversation(self, conversation: Conversation) -> None:
        self.db.delete(conversation)
        self.db.commit()

    def list_messages(self, conversation_id: str) -> List[Message]:
        stmt = (
            select(Message)
            .options(selectinload(Message.citations).selectinload(MessageCitation.document))
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_message_for_user(self, message_id: str, user_id: str) -> Optional[Message]:
        stmt = (
            select(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Message.id == message_id, Conversation.user_id == user_id)
        )
        return self.db.scalar(stmt)

    def add_user_message(self, conversation: Conversation, content: str) -> Message:
        msg = Message(
            conversation_id=conversation.id,
            role="user",
            content=content,
        )
        self.db.add(msg)
        self.db.commit()
        self.db.refresh(msg)
        return msg

    def add_assistant_message(
        self,
        conversation: Conversation,
        content: str,
        citations: List[VerifiedCitation],
        confidence: float,
        is_unsupported: bool,
        unsupported_reason: Optional[str],
        latency_ms: float,
        execution_metadata: dict,
    ) -> Message:
        msg = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=content,
            confidence=confidence,
            is_unsupported=is_unsupported,
            unsupported_reason=unsupported_reason,
            latency_ms=latency_ms,
            execution_metadata=execution_metadata,
        )
        self.db.add(msg)
        self.db.flush()

        for c in citations:
            cit = MessageCitation(
                message_id=msg.id,
                document_id=c.document_id,
                chunk_id=c.chunk_id,
                citation_index=c.citation_index,
                page_number=c.page_number,
                page_end=c.page_end,
                quoted_text=c.quoted_text,
                relevance_score=c.relevance_score,
                verified=c.verified,
            )
            self.db.add(cit)

        self.db.commit()
        return self.db.scalar(
            select(Message)
            .options(selectinload(Message.citations).selectinload(MessageCitation.document))
            .where(Message.id == msg.id)
        )  # type: ignore[return-value]

    def upsert_feedback(
        self, message_id: str, user_id: str, rating: int, comment: Optional[str] = None
    ) -> UserFeedback:
        existing = self.db.scalar(
            select(UserFeedback).where(
                UserFeedback.message_id == message_id,
                UserFeedback.user_id == user_id,
            )
        )
        if existing is not None:
            existing.rating = rating
            existing.comment = comment
            self.db.add(existing)
            self.db.commit()
            self.db.refresh(existing)
            return existing

        fb = UserFeedback(
            message_id=message_id,
            user_id=user_id,
            rating=rating,
            comment=comment,
        )
        self.db.add(fb)
        self.db.commit()
        self.db.refresh(fb)
        return fb

    def get_document_titles_for_workspace(self, workspace_id: str, limit: int = 5) -> List[Document]:
        return list(
            self.db.scalars(
                select(Document)
                .where(Document.workspace_id == workspace_id, Document.status == "completed")
                .order_by(Document.uploaded_at.desc())
                .limit(limit)
            ).all()
        )
