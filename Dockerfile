# ==============================================================================
# Single-container production Dockerfile for Hugging Face Spaces (sdk: docker)
# Serves both the built React SPA and FastAPI /api/v1 backend on port 7860.
# ==============================================================================

FROM node:22-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_API_BASE_URL=/api/v1
RUN npm run build

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    DEBUG=false \
    STATIC_FRONTEND_DIR=/app/static_frontend \
    UPLOAD_DIR=/app/data/uploads \
    QDRANT_PATH=/app/data/qdrant \
    DATABASE_URL=sqlite:///./data/nexus_ai.db \
    HF_HOME=/home/user/.cache/huggingface \
    EMBEDDING_MODEL=BAAI/bge-small-en-v1.5 \
    RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2

RUN useradd -m -u 1000 user

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic
COPY backend/app ./app
COPY --from=frontend-builder /frontend/dist ./static_frontend

RUN mkdir -p /app/data/uploads /app/data/qdrant /home/user/.cache/huggingface && \
    chown -R user:user /app /home/user

USER user

# Pre-cache lightweight CPU embedding & reranker models during build for fast Space wakeups
RUN python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; SentenceTransformer('BAAI/bge-small-en-v1.5'); CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2')" || true

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -f http://localhost:7860/health || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 7860"]
