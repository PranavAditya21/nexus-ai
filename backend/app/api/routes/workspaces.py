"""Workspace CRUD routes with strict user isolation."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.schemas.workspace import (
    WorkspaceCreate,
    WorkspaceListResponse,
    WorkspaceResponse,
    WorkspaceUpdate,
)
from app.database.connection import get_db
from app.database.models import User
from app.dependencies import get_current_user
from app.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_workspace(
    payload: WorkspaceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceResponse:
    """Create a new isolated research workspace owned by the current user."""
    return WorkspaceService(db).create_workspace(
        owner=current_user,
        name=payload.name,
        description=payload.description,
    )


@router.get("", response_model=WorkspaceListResponse)
def list_workspaces(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceListResponse:
    """List workspaces accessible to the authenticated user."""
    items, total = WorkspaceService(db).list_workspaces(user=current_user, offset=offset, limit=limit)
    return WorkspaceListResponse(items=items, total=total)


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
def get_workspace(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceResponse:
    """Fetch a single workspace if the current user is a member."""
    return WorkspaceService(db).get_workspace(workspace_id=workspace_id, user=current_user)


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
def update_workspace(
    workspace_id: str,
    payload: WorkspaceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceResponse:
    """Update workspace metadata (requires editor or owner role)."""
    return WorkspaceService(db).update_workspace(
        workspace_id=workspace_id,
        user=current_user,
        name=payload.name,
        description=payload.description,
    )


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a workspace and cascade-remove its data (owner only)."""
    WorkspaceService(db).delete_workspace(workspace_id=workspace_id, user=current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
