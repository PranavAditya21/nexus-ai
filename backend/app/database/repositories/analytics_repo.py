"""Repository computing real DB-backed system, retrieval, and evaluation metrics."""

from typing import Any, Dict, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    Conversation,
    Document,
    DocumentChunk,
    EvaluationRun,
    Message,
    MessageCitation,
    RetrievalLog,
    WorkspaceMember,
)


class AnalyticsRepository:
    """Computes real metrics strictly scoped to the authenticated user's workspaces."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _user_workspace_ids(self, user_id: str) -> List[str]:
        return list(
            self.db.scalars(
                select(WorkspaceMember.workspace_id).where(WorkspaceMember.user_id == user_id)
            ).all()
        )

    def get_overview(self, user_id: str) -> Dict[str, Any]:
        ws_ids = self._user_workspace_ids(user_id)
        if not ws_ids:
            return {
                "total_workspaces": 0,
                "total_documents": 0,
                "indexed_documents": 0,
                "failed_documents": 0,
                "total_chunks": 0,
                "total_conversations": 0,
                "total_messages": 0,
                "avg_response_latency_ms": 0.0,
                "citation_coverage": 0.0,
                "unsupported_question_rate": 0.0,
                "recent_documents": [],
                "recent_conversations": [],
            }

        total_docs = (
            self.db.scalar(
                select(func.count()).select_from(Document).where(Document.workspace_id.in_(ws_ids))
            )
            or 0
        )
        indexed_docs = (
            self.db.scalar(
                select(func.count())
                .select_from(Document)
                .where(Document.workspace_id.in_(ws_ids), Document.status == "completed")
            )
            or 0
        )
        failed_docs = (
            self.db.scalar(
                select(func.count())
                .select_from(Document)
                .where(Document.workspace_id.in_(ws_ids), Document.status == "failed")
            )
            or 0
        )
        total_chunks = (
            self.db.scalar(
                select(func.count())
                .select_from(DocumentChunk)
                .where(DocumentChunk.workspace_id.in_(ws_ids))
            )
            or 0
        )
        total_convs = (
            self.db.scalar(
                select(func.count())
                .select_from(Conversation)
                .where(Conversation.workspace_id.in_(ws_ids), Conversation.user_id == user_id)
            )
            or 0
        )

        assistant_msgs = list(
            self.db.scalars(
                select(Message)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.workspace_id.in_(ws_ids),
                    Conversation.user_id == user_id,
                    Message.role == "assistant",
                )
            ).all()
        )
        total_messages = (
            self.db.scalar(
                select(func.count())
                .select_from(Message)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(Conversation.workspace_id.in_(ws_ids), Conversation.user_id == user_id)
            )
            or 0
        )

        latencies = [m.latency_ms for m in assistant_msgs if m.latency_ms is not None]
        avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else 0.0

        unsupported_count = sum(1 for m in assistant_msgs if m.is_unsupported)
        unsupported_rate = (
            round(unsupported_count / len(assistant_msgs), 4) if assistant_msgs else 0.0
        )

        supported_msgs = [m for m in assistant_msgs if not m.is_unsupported]
        if supported_msgs:
            msg_ids = [m.id for m in supported_msgs]
            cited_msg_ids = set(
                self.db.scalars(
                    select(MessageCitation.message_id)
                    .where(MessageCitation.message_id.in_(msg_ids), MessageCitation.verified.is_(True))
                    .distinct()
                ).all()
            )
            citation_coverage = round(len(cited_msg_ids) / len(supported_msgs), 4)
        else:
            citation_coverage = 0.0

        recent_docs = list(
            self.db.scalars(
                select(Document)
                .where(Document.workspace_id.in_(ws_ids))
                .order_by(Document.uploaded_at.desc())
                .limit(5)
            ).all()
        )
        recent_convs = list(
            self.db.scalars(
                select(Conversation)
                .where(Conversation.workspace_id.in_(ws_ids), Conversation.user_id == user_id)
                .order_by(Conversation.updated_at.desc())
                .limit(5)
            ).all()
        )

        return {
            "total_workspaces": len(ws_ids),
            "total_documents": total_docs,
            "indexed_documents": indexed_docs,
            "failed_documents": failed_docs,
            "total_chunks": total_chunks,
            "total_conversations": total_convs,
            "total_messages": total_messages,
            "avg_response_latency_ms": avg_latency,
            "citation_coverage": citation_coverage,
            "unsupported_question_rate": unsupported_rate,
            "recent_documents": [
                {
                    "id": d.id,
                    "workspace_id": d.workspace_id,
                    "original_filename": d.original_filename,
                    "status": d.status,
                    "page_count": d.page_count,
                    "uploaded_at": d.uploaded_at,
                }
                for d in recent_docs
            ],
            "recent_conversations": [
                {
                    "id": c.id,
                    "workspace_id": c.workspace_id,
                    "title": c.title,
                    "updated_at": c.updated_at,
                }
                for c in recent_convs
            ],
        }

    def get_retrieval_metrics(self, user_id: str) -> Dict[str, Any]:
        ws_ids = self._user_workspace_ids(user_id)
        if not ws_ids:
            return {
                "total_queries": 0,
                "avg_retrieval_latency_ms": 0.0,
                "avg_rerank_latency_ms": 0.0,
                "retrieval_success_rate": 0.0,
                "recent_queries": [],
            }

        logs = list(
            self.db.scalars(
                select(RetrievalLog)
                .where(RetrievalLog.workspace_id.in_(ws_ids))
                .order_by(RetrievalLog.created_at.desc())
                .limit(200)
            ).all()
        )
        if not logs:
            return {
                "total_queries": 0,
                "avg_retrieval_latency_ms": 0.0,
                "avg_rerank_latency_ms": 0.0,
                "retrieval_success_rate": 0.0,
                "recent_queries": [],
            }

        avg_ret = round(sum(l.retrieval_latency_ms for l in logs) / len(logs), 2)
        avg_rerank = round(sum(l.rerank_latency_ms for l in logs) / len(logs), 2)
        success_count = sum(1 for l in logs if l.final_evidence and len(l.final_evidence) > 0)
        success_rate = round(success_count / len(logs), 4)

        return {
            "total_queries": len(logs),
            "avg_retrieval_latency_ms": avg_ret,
            "avg_rerank_latency_ms": avg_rerank,
            "retrieval_success_rate": success_rate,
            "recent_queries": [
                {
                    "request_id": l.request_id,
                    "query": l.query,
                    "evidence_count": len(l.final_evidence or []),
                    "retrieval_latency_ms": l.retrieval_latency_ms,
                    "rerank_latency_ms": l.rerank_latency_ms,
                    "created_at": l.created_at,
                }
                for l in logs[:10]
            ],
        }

    def get_evaluation_runs(self, user_id: str) -> List[Dict[str, Any]]:
        ws_ids = self._user_workspace_ids(user_id)
        stmt = select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(50)
        if ws_ids:
            stmt = (
                select(EvaluationRun)
                .where(
                    (EvaluationRun.workspace_id.in_(ws_ids)) | (EvaluationRun.workspace_id.is_(None))
                )
                .order_by(EvaluationRun.created_at.desc())
                .limit(50)
            )
        else:
            stmt = (
                select(EvaluationRun)
                .where(EvaluationRun.workspace_id.is_(None))
                .order_by(EvaluationRun.created_at.desc())
                .limit(50)
            )
        runs = list(self.db.scalars(stmt).all())
        return [
            {
                "id": r.id,
                "workspace_id": r.workspace_id,
                "config_name": r.config_name,
                "config_details": r.config_details or {},
                "metrics": r.metrics,
                "dataset_size": r.dataset_size,
                "created_at": r.created_at,
            }
            for r in runs
        ]
