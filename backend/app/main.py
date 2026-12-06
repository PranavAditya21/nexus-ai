"""NEXUS AI FastAPI application entrypoint."""

from contextlib import asynccontextmanager
from typing import AsyncIterator, Dict

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.routes import analytics, auth, chat, documents, search, workspaces
from app.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import get_logger, setup_logging
from app.core.rate_limit import RateLimitMiddleware
from app.database.connection import get_db
from app.ingestion.vector_store import close_qdrant_client

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize logging and local storage directories on startup."""
    settings = get_settings()
    setup_logging("DEBUG" if settings.debug else "INFO")
    settings.ensure_local_dirs()
    logger.info(
        "NEXUS AI backend starting",
        extra={"extra_data": {"env": settings.app_env, "llm_provider": settings.llm_provider}},
    )
    yield
    close_qdrant_client()
    logger.info("NEXUS AI backend shutting down")


def create_app() -> FastAPI:
    """Application factory for NEXUS AI."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        description="Enterprise AI Research and Knowledge Intelligence Platform",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RateLimitMiddleware)

    register_exception_handlers(app)

    @app.get("/health", tags=["Health"])
    def health_check() -> Dict[str, str]:
        """Liveness check endpoint."""
        return {"status": "ok", "service": settings.app_name}

    @app.get("/health/ready", tags=["Health"])
    def readiness_check(db: Session = Depends(get_db)) -> Dict[str, str]:
        """Readiness check verifying database connectivity."""
        db.execute(text("SELECT 1"))
        return {"status": "ready", "database": "connected"}

    app.include_router(auth.router, prefix=settings.api_v1_prefix)
    app.include_router(workspaces.router, prefix=settings.api_v1_prefix)
    app.include_router(documents.router, prefix=settings.api_v1_prefix)
    app.include_router(search.router, prefix=settings.api_v1_prefix)
    app.include_router(chat.router, prefix=settings.api_v1_prefix)
    app.include_router(analytics.router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
