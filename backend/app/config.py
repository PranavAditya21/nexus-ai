"""Application configuration loaded from environment variables."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly typed environment-driven application settings."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "NEXUS AI"
    app_env: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    static_frontend_dir: str = ""
    cors_origins: Annotated[List[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Security
    jwt_secret_key: str = "dev-insecure-secret-change-in-production-min-32-chars"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # Database
    database_url: str = "sqlite:///./data/nexus_ai.db"

    # Qdrant
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    qdrant_path: str = "./data/qdrant"
    qdrant_collection_name: str = "nexus_chunks"

    # Optional Redis
    redis_url: str = ""

    # Storage & Ingestion
    upload_dir: str = "./data/uploads"
    max_upload_size_mb: int = 50
    chunk_size: int = 800
    chunk_overlap: int = 120
    enable_ocr: bool = False
    enable_contextual_enrichment: bool = False

    # LLM Provider
    llm_provider: str = "groq"
    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    gemini_model: str = "gemini-3.5-flash-lite"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 1500
    llm_timeout_seconds: int = 45

    # Embeddings & Reranker
    embedding_provider: str = "local"  # local | gemini_api | huggingface_api
    gemini_api_key: str = ""
    hf_api_token: str = ""
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    embedding_device: str = "cpu"
    embedding_batch_size: int = 16
    reranker_provider: str = "local"  # local | lightweight
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    reranker_device: str = "cpu"

    # Retrieval & Anti-Hallucination
    dense_top_k: int = 15
    sparse_top_k: int = 15
    rrf_k: int = 60
    rerank_top_k: int = 6
    min_evidence_score: float = 0.05  # Calibrated on eval dataset (0.0 unsupported vs >=0.18 supported/multi-doc)
    max_agent_retries: int = 2

    # Rate Limiting
    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = 60
    rate_limit_chat_per_minute: int = 60

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> str:
        url = str(value).strip()
        if url.startswith("postgres://"):
            return "postgresql+psycopg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> List[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                return [str(v).strip() for v in parsed if str(v).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(v).strip() for v in value]
        return ["http://localhost:5173"]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def ensure_local_dirs(self) -> None:
        """Create local storage directories when using disk-backed paths."""
        Path(self.upload_dir).mkdir(parents=True, exist_ok=True)
        if self.is_sqlite:
            db_part = self.database_url.replace("sqlite:///", "", 1)
            if db_part and db_part != ":memory:":
                Path(db_part).parent.mkdir(parents=True, exist_ok=True)
        if not self.qdrant_url and self.qdrant_path:
            Path(self.qdrant_path).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
