"""FastAPI dependencies for authentication and workspace authorization."""

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, AuthorizationError, NotFoundError
from app.core.security import decode_token
from app.database.connection import get_db
from app.database.models import User, Workspace
from app.database.repositories.user_repo import UserRepository
from app.database.repositories.workspace_repo import WorkspaceRepository

_bearer_scheme = HTTPBearer(auto_error=False)

ROLE_HIERARCHY = {"viewer": 1, "editor": 2, "owner": 3}


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve and validate the authenticated user from a Bearer JWT access token."""
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Authentication credentials were not provided")

    payload = decode_token(credentials.credentials, expected_type="access")
    user_id = payload["sub"]

    user = UserRepository(db).get_by_id(user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("User account is invalid or inactive")
    return user


def require_workspace_access(
    workspace_id: str,
    current_user: User,
    db: Session,
    min_role: str = "viewer",
) -> Workspace:
    """Enforce workspace membership and minimum role; hide existence from non-members."""
    repo = WorkspaceRepository(db)
    membership = repo.get_membership(workspace_id=workspace_id, user_id=current_user.id)
    if membership is None:
        raise NotFoundError("Workspace not found")

    if ROLE_HIERARCHY.get(membership.role, 0) < ROLE_HIERARCHY.get(min_role, 0):
        raise AuthorizationError("Insufficient permissions for this workspace action")

    workspace = repo.get_for_user(workspace_id=workspace_id, user_id=current_user.id)
    if workspace is None:
        raise NotFoundError("Workspace not found")
    return workspace
