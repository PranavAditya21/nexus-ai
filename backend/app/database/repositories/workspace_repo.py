"""Workspace repository with strict user-membership isolation."""

from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import Document, Workspace, WorkspaceMember


class WorkspaceRepository:
    """Encapsulates workspace CRUD and membership authorization queries."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, owner_id: str, name: str, description: str = "") -> Workspace:
        workspace = Workspace(
            name=name.strip(),
            description=description.strip(),
            owner_id=owner_id,
        )
        self.db.add(workspace)
        self.db.flush()

        member = WorkspaceMember(
            workspace_id=workspace.id,
            user_id=owner_id,
            role="owner",
        )
        self.db.add(member)
        self.db.commit()
        self.db.refresh(workspace)
        return workspace

    def get_for_user(self, workspace_id: str, user_id: str) -> Optional[Workspace]:
        stmt = (
            select(Workspace)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(Workspace.id == workspace_id, WorkspaceMember.user_id == user_id)
        )
        return self.db.scalar(stmt)

    def get_membership(self, workspace_id: str, user_id: str) -> Optional[WorkspaceMember]:
        stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
        return self.db.scalar(stmt)

    def list_for_user(
        self, user_id: str, offset: int = 0, limit: int = 50
    ) -> Tuple[List[Workspace], int]:
        base = (
            select(Workspace)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user_id)
        )
        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        items = list(
            self.db.scalars(base.order_by(Workspace.created_at.desc()).offset(offset).limit(limit)).all()
        )
        return items, total

    def update(
        self,
        workspace: Workspace,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> Workspace:
        if name is not None:
            workspace.name = name.strip()
        if description is not None:
            workspace.description = description.strip()
        self.db.add(workspace)
        self.db.commit()
        self.db.refresh(workspace)
        return workspace

    def delete(self, workspace: Workspace) -> None:
        self.db.delete(workspace)
        self.db.commit()

    def count_documents(self, workspace_id: str) -> int:
        return (
            self.db.scalar(
                select(func.count()).select_from(Document).where(Document.workspace_id == workspace_id)
            )
            or 0
        )
