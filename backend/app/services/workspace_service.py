"""Workspace business logic service."""

from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from app.api.schemas.workspace import WorkspaceResponse
from app.database.models import User, Workspace
from app.database.repositories.workspace_repo import WorkspaceRepository
from app.dependencies import require_workspace_access


class WorkspaceService:
    """Coordinates workspace creation, retrieval, updates, and deletion."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = WorkspaceRepository(db)

    def _to_response(self, workspace: Workspace) -> WorkspaceResponse:
        return WorkspaceResponse(
            id=workspace.id,
            name=workspace.name,
            description=workspace.description,
            owner_id=workspace.owner_id,
            document_count=self.repo.count_documents(workspace.id),
            created_at=workspace.created_at,
            updated_at=workspace.updated_at,
        )

    def create_workspace(self, owner: User, name: str, description: str = "") -> WorkspaceResponse:
        workspace = self.repo.create(owner_id=owner.id, name=name, description=description)
        return self._to_response(workspace)

    def list_workspaces(
        self, user: User, offset: int = 0, limit: int = 50
    ) -> Tuple[List[WorkspaceResponse], int]:
        workspaces, total = self.repo.list_for_user(user_id=user.id, offset=offset, limit=limit)
        return [self._to_response(ws) for ws in workspaces], total

    def get_workspace(self, workspace_id: str, user: User) -> WorkspaceResponse:
        workspace = require_workspace_access(workspace_id, user, self.db, min_role="viewer")
        return self._to_response(workspace)

    def update_workspace(
        self,
        workspace_id: str,
        user: User,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> WorkspaceResponse:
        workspace = require_workspace_access(workspace_id, user, self.db, min_role="editor")
        updated = self.repo.update(workspace, name=name, description=description)
        return self._to_response(updated)

    def delete_workspace(self, workspace_id: str, user: User) -> None:
        workspace = require_workspace_access(workspace_id, user, self.db, min_role="owner")
        self.repo.delete(workspace)
