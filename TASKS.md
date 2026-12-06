# NEXUS AI — Master Task Tracker

## Phase 0 — Inspect & Plan
- [x] Inspect development environment (Python 3.11.16 via `uv`, Node 24.11.1, npm 11.6.3, Git 2.51.1, RTX 4050 6GB; note Docker not installed locally)
- [x] Create modular project directory structure
- [x] Create `ARCHITECTURE.md`, `.env.example`, `.gitignore`
- [x] Initialize Git repository
- [x] Create `DEVELOPMENT_LOG.md` and `TASKS.md`

## Phase 1 — Backend Foundation
- [x] Set up Python 3.11 virtual environment & `backend/requirements.txt`
- [x] Implement Pydantic Settings (`app/config.py`) & structured logging (`app/core/logging.py`)
- [x] Implement Argon2 password hashing & JWT access/refresh tokens (`app/core/security.py`)
- [x] Design SQLAlchemy 2.0 ORM models (`app/database/models.py`) for all 11 core entities
- [x] Configure Alembic migrations (`backend/alembic/`) & generate initial migration
- [x] Implement Auth routes (`/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/me`)
- [x] Implement Workspace routes (`/workspaces` CRUD with owner/member isolation)
- [x] Implement Health check endpoints (`/health`, `/health/ready`)
- [x] Write & pass Phase 1 pytest suite

## Phase 2 — Document Ingestion Engine
- [x] Secure upload validation (extension, `%PDF-` signature, MIME, size limit, SHA-256 deduplication, UUID filename)
- [x] PyMuPDF extractor preserving page numbers and metadata (+ optional Tesseract OCR flag)
- [x] Structure-aware chunker preserving headings, paragraph boundaries, and page ranges
- [x] Optional contextual chunk enrichment (preserving original text separately)
- [x] Embedding pipeline (`BAAI/bge-small-en-v1.5`, CPU-compatible, batching, caching)
- [x] Qdrant collection initialization & idempotent indexing with workspace/document payloads
- [x] Document CRUD, status polling, reprocessing, and PDF file serving endpoints
- [x] Phase 2 tests

## Phase 3 — Advanced Hybrid Retrieval
- [x] Dense retrieval via Qdrant with workspace/document filters
- [x] Sparse retrieval (BM25) scoped to authorized workspace/documents
- [x] Reciprocal Rank Fusion (RRF) with diagnostics
- [x] Cross-encoder reranker (`cross-encoder/ms-marco-MiniLM-L-6-v2` / configurable `BAAI/bge-reranker-base`)
- [x] Search & diagnostics API (`/search`, `/search/diagnostics/{request_id}`)
- [x] Retrieval logging to DB
- [x] Phase 3 tests

## Phase 4 — LangGraph Agentic RAG Engine
- [x] Provider-independent LLM client (Groq, OpenAI-compatible, deterministic Mock for tests)
- [x] Typed LangGraph state (`AgentState`)
- [x] Query Analyzer & History-Aware Query Rewriter nodes
- [x] Hybrid Retrieval & Reranking nodes
- [x] Evidence Grader & Conditional Routing (retry / unsupported / generate)
- [x] Anti-hallucination Grounded Generator (prompt-injection hardened)
- [x] Post-generation Citation Verifier node
- [x] Phase 4 node & graph tests

## Phase 5 — Chat, Streaming & Citations
- [x] Conversation & Message APIs
- [x] SSE streaming endpoint emitting tokens + final verified citation/metadata event
- [x] Citation storage & verification against source pages
- [x] Analytics APIs (`/analytics/overview`, `/analytics/retrieval`, `/analytics/evaluation`) & feedback
- [x] Phase 5 integration tests

## Phase 6 — Frontend (React + TypeScript + Vite)
- [x] Initialize Vite + React + TS + Tailwind + UI primitives
- [x] Auth flow (Login / Register / Token refresh)
- [x] Dashboard (live backend stats)
- [x] Workspace Management & Document Library (drag-and-drop upload, real status polling)
- [x] Research Chat UI (SSE streaming, markdown, tables, inline clickable citations, controls)
- [x] PDF.js Citation Viewer (page navigation + passage highlight)
- [x] Analytics Dashboard (real DB metrics)
- [x] Frontend tests (Vitest + Testing Library) & production build

## Phase 7 — Evaluation & Benchmarking
- [x] Curated sample documents & evaluation question dataset
- [x] Retrieval metrics (Recall@K, Precision@K, MRR, NDCG@K)
- [x] Generation & citation metrics (Faithfulness, Citation Correctness/Coverage, Unsupported Accuracy)
- [x] 4-way benchmark (Dense vs Sparse vs Hybrid vs Hybrid+Rerank)
- [x] `EVALUATION.md` with actual measured results

## Phase 8 — Security & Reliability Hardening
- [x] Cross-tenant / workspace isolation tests
- [x] Prompt injection resistance tests
- [x] Malformed upload, missing API key, and failure/retry tests
- [x] Rate limiting verification

## Phase 9 — Deployment & Final Documentation
- [ ] Backend & Frontend `Dockerfile`s and `docker-compose.yml` (Postgres, Qdrant, Redis, Backend, Frontend)
- [ ] Complete `README.md`, `RAG_PIPELINE.md`, `ENGINEERING_DECISIONS.md`
- [ ] Full end-to-end verification & Definition of Done audit
