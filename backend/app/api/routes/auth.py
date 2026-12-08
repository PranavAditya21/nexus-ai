"""Authentication routes: register, login, refresh, current user."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.schemas.auth import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.config import get_settings
from app.core.exceptions import AuthenticationError, ConflictError
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.database.connection import get_db
from app.database.models import User
from app.database.repositories.user_repo import UserRepository
from app.dependencies import get_current_user
from app.services.demo_service import DemoSeedService

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = get_logger(__name__)


def get_demo_service(db: Session = Depends(get_db)) -> DemoSeedService:
    """Dependency factory so tests can override embedder/vector_store cleanly."""
    return DemoSeedService(db=db)


def _issue_tokens(user: User) -> TokenResponse:
    settings = get_settings()
    return TokenResponse(
        access_token=create_access_token(user_id=user.id, email=user.email),
        refresh_token=create_refresh_token(user_id=user.id, email=user.email),
        token_type="bearer",
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """Register a new user account with Argon2id password hashing."""
    repo = UserRepository(db)
    if repo.get_by_email(payload.email) is not None:
        raise ConflictError("An account with this email already exists")

    user = repo.create(
        email=payload.email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
    )
    tokens = _issue_tokens(user)
    logger.info("User registered", extra={"extra_data": {"user_id": user.id}})
    return AuthResponse(
        user=UserResponse.model_validate(user),
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        expires_in=tokens.expires_in,
    )


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """Authenticate user credentials and issue access/refresh JWTs."""
    repo = UserRepository(db)
    user = repo.get_by_email(payload.email)
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise AuthenticationError("Invalid email or password")
    if not user.is_active:
        raise AuthenticationError("User account is inactive")

    tokens = _issue_tokens(user)
    logger.info("User logged in", extra={"extra_data": {"user_id": user.id}})
    return AuthResponse(
        user=UserResponse.model_validate(user),
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        expires_in=tokens.expires_in,
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Issue a new token pair from a valid refresh token."""
    decoded = decode_token(payload.refresh_token, expected_type="refresh")
    user = UserRepository(db).get_by_id(decoded["sub"])
    if user is None or not user.is_active:
        raise AuthenticationError("User account is invalid or inactive")
    return _issue_tokens(user)


@router.post("/demo", response_model=AuthResponse)
def demo_login(service: DemoSeedService = Depends(get_demo_service)) -> AuthResponse:
    """1-Click Recruiter Demo login: provisions/reuses sandboxed demo account & sample PDFs."""
    user = service.get_or_seed_demo_user()
    tokens = _issue_tokens(user)
    logger.info("Demo login issued", extra={"extra_data": {"user_id": user.id}})
    return AuthResponse(
        user=UserResponse.model_validate(user),
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type=tokens.token_type,
        expires_in=tokens.expires_in,
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return the currently authenticated user profile."""
    return UserResponse.model_validate(current_user)
