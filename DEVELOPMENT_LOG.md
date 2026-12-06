# NEXUS AI — Development Log

## Phase 0 — Environment Audit & Project Initialization (2026-12-06)

### Environment Inspection Results
- **OS**: Windows
- **Python**: `3.11.16` installed via `uv` (`C:\Users\prana\AppData\Roaming\uv\python\cpython-3.11-windows-x86_64-none\python.exe`), system `python` is `3.10.0` (project `.venv` pinned to Python `3.11.16`).
- **Node.js / npm**: `v24.11.1` / `11.6.3`
- **Git**: `2.51.1.windows.1`
- **GPU**: NVIDIA GeForce RTX 4050 Laptop GPU (6141 MiB VRAM)
- **Docker / PostgreSQL**: `docker` and `psql` are not installed on the host machine.
  - **Compatibility Decision**: Target PostgreSQL 16 + Qdrant + Redis in `docker-compose.yml` and Alembic migrations, while supporting `DATABASE_URL=sqlite:///./data/nexus_ai.db` and `qdrant-client` local disk mode (`QDRANT_PATH=./data/qdrant`) for local execution and automated `pytest` runs without Docker.

### Files Created
- `.gitignore`, `.env.example`, `ARCHITECTURE.md`, `TASKS.md`, `DEVELOPMENT_LOG.md`
- Modular directory tree under `backend/`, `frontend/`, `evaluation/`, `scripts/`

---

## Phase 1 — Backend Foundation (2026-12-06)

### Implemented
- **Config & Logging**: `backend/app/config.py` (Pydantic Settings v2), `backend/app/core/logging.py` (JSON structured logs with secret key redaction), `backend/app/core/exceptions.py`.
- **Security**: `backend/app/core/security.py` (Argon2id via `argon2-cffi`, JWT access & refresh tokens via `pyjwt` with strict `token_type` validation).
- **Database & Migrations**: `backend/app/database/connection.py`, `backend/app/database/models.py` (all 11 entities: `users`, `workspaces`, `workspace_members`, `documents`, `document_processing_jobs`, `conversations`, `messages`, `message_citations`, `user_feedback`, `evaluation_runs`, `retrieval_logs`), repositories (`user_repo.py`, `workspace_repo.py`), and Alembic migration `0eece72ea3f9_initial_schema.py`.
- **Services & API Routes**: `backend/app/dependencies.py` (`get_current_user`, `require_workspace_access`), `backend/app/services/workspace_service.py`, `backend/app/api/routes/auth.py` (`/register`, `/login`, `/refresh`, `/me`), `backend/app/api/routes/workspaces.py` (CRUD), `backend/app/main.py` (`/health`, `/health/ready`).

### Commands Executed & Verified
- `uv venv --python 3.11 .venv` & `uv pip install -r requirements.txt` (46 packages)
- `alembic revision --autogenerate -m "initial_schema"` & `alembic upgrade head`
- `pytest -v` (`tests/test_phase1_foundation.py` — 4/4 tests passing)

### Known Notes / Pending Work
- Live local DB uses SQLite (`./data/nexus_ai.db`) while PostgreSQL is configured via `DATABASE_URL` in `.env.example` / Docker.
- **Next Task (Phase 2)**: Implement the Document Ingestion Engine (secure PDF upload & validation, PyMuPDF page-preserving extraction, structure-aware chunking, `BAAI/bge-small-en-v1.5` embedding pipeline, Qdrant collection indexing, document processing jobs & routes).

---

## Phase 2 — Document Ingestion Engine (2026-12-06)

### Implemented
- **Schema & Migration**: Added `document_pages`, `document_chunks`, and `documents.doc_metadata` via Alembic migration `f25cdeca99a9_add_document_pages_and_chunks.py`.
- **Upload Validation & Safe Storage**: `app/ingestion/pdf_loader.py` validates `.pdf` extension, MIME type, non-empty size, `%PDF-` signature, PyMuPDF structure, SHA-256 deduplication per workspace, and stores UUID-named files inside a traversal-guarded workspace path.
- **Extraction & Optional OCR**: `app/ingestion/text_extractor.py`, `app/ingestion/metadata_extractor.py`, `app/ingestion/ocr.py` preserve 1-based page numbers, PDF metadata, and fail explicitly when a PDF has no extractable text while OCR is disabled.
- **Structure-Aware Chunking & Enrichment**: `app/ingestion/chunker.py` splits along section headings, paragraph boundaries, and sentence boundaries while preserving `page_number`, `page_end`, `page_segments`, `section_title`, and `content_hash`. `app/ingestion/contextual_enrichment.py` keeps original text separate from optional enrichment.
- **Embeddings & Qdrant**: `app/ingestion/embeddings.py` (`SentenceTransformerEmbedder` with `BAAI/bge-small-en-v1.5` on CPU, LRU cache, retries) and `app/ingestion/vector_store.py` (idempotent deterministic UUIDv5 upserts, named `"dense"` vector, workspace/document deletion).
- **Pipeline, Service & Routes**: `app/ingestion/pipeline.py`, `app/services/document_service.py`, `app/api/routes/documents.py` (`/workspaces/{id}/documents`, `/documents/{id}`, `/documents/{id}/status`, `/documents/{id}/file`, `/documents/{id}/reprocess`, `DELETE /documents/{id}`).

### Commands Executed & Verified
- `alembic revision --autogenerate -m "add_document_pages_and_chunks"` & `alembic upgrade head`
- Verified `SentenceTransformerEmbedder('BAAI/bge-small-en-v1.5', device='cpu')` (384-dim output)
- `pytest -v` (8/8 tests passing across Phase 1 and Phase 2)

### Next Task
- **Phase 3**: Implement Advanced Hybrid Retrieval (Qdrant dense search, BM25 sparse retrieval, Reciprocal Rank Fusion, cross-encoder reranking with `BAAI/bge-reranker-base`, retrieval diagnostics, and `retrieval_logs` persistence).

---

## Phase 3 — Advanced Hybrid Retrieval (2026-12-06)

### Implemented
- **Dense Search**: `app/retrieval/dense_search.py` queries Qdrant using `query_points` over the `"dense"` Cosine vector space with mandatory `workspace_id` filtering and optional `document_id` filtering.
- **Sparse BM25 Search**: `app/retrieval/sparse_search.py` implements `tokenize_technical` (preserving hyphenated/alphanumeric codes like `Llama-3.3-70B`, `CVE-2026-4412`, `NX-4090-ALPHA` alongside sub-tokens) and `BM25Okapi` over workspace-isolated chunks.
- **RRF Fusion**: `app/retrieval/hybrid_search.py` implements `RRF_score(d) = sum(1 / (k + rank_i(d)))` with deduplication and source attribution (`dense`, `sparse`, or both).
- **Cross-Encoder Reranker & Evidence Filter**: `app/retrieval/reranker.py` implements `CrossEncoderReranker` with sigmoid-calibrated `[0, 1]` scoring (defaulting to `cross-encoder/ms-marco-MiniLM-L-6-v2` ~85 MB to fit the host's 10.8 GB free SSD space, with `BAAI/bge-reranker-base` configurable via `RERANKER_MODEL`), plus `LexicalOverlapReranker` for deterministic offline unit tests. `app/retrieval/evidence_filter.py` & `app/retrieval/contextual_retrieval.py` handle score thresholding and technical identifier extraction.
- **Search Service, Telemetry & Routes**: `app/database/repositories/retrieval_repo.py`, `app/services/search_service.py`, `app/api/routes/search.py` (`POST /api/v1/search`, `GET /api/v1/search/diagnostics/{request_id}`).

### Commands Executed & Verified
- Installed `rank-bm25==0.2.2`
- Verified `CrossEncoderReranker('cross-encoder/ms-marco-MiniLM-L-6-v2', device='cpu')` (`0.9986` relevant vs `0.0` irrelevant)
- `pytest -v` (11/11 tests passing across Phases 1, 2, and 3)

### Next Task
- **Phase 4**: Implement the LangGraph Agentic RAG Engine (provider-independent Groq/OpenAI-compatible/Mock LLM client, typed graph state, Query Analyzer, Query Rewriter, Retrieval & Reranking nodes, Evidence Grader, Conditional Retry/Unsupported routing, Grounded Generator, and Citation Verifier).

---

## Phase 4 — LangGraph Agentic RAG Engine (2026-12-06)

### Implemented
- **Provider-Independent LLM Interface**: `app/agents/llm.py` (`GroqLLMProvider`, `OpenAICompatibleLLMProvider`, `MockLLMProvider`, JSON extraction, streaming support).
- **Hardened Prompts & State**: `app/agents/prompts/templates.py` (anti-hallucination system prompt, `<evidence_passage>` untrusted-data isolation, comparison/conflict formatting) and `app/agents/state.py` (`AgentState`, `VerifiedCitation`).
- **LangGraph Nodes**:
  - `app/agents/nodes/query_analyzer.py`: classifies query intent, multi-doc requirement, entities, and history dependency.
  - `app/agents/nodes/query_rewriter.py`: resolves history coreferences conservatively, preserves technical terms, generates subqueries, and widens on retries.
  - `app/agents/nodes/retrieval_node.py`: runs workspace-isolated hybrid search across subqueries and fuses via RRF.
  - `app/agents/nodes/reranking_node.py`: runs cross-encoder reranking and evidence filtering.
  - `app/agents/nodes/relevance_grader.py`: combines reranker score threshold with LLM sufficiency & contradiction grading.
  - `app/agents/nodes/generation_node.py`: detects prompt-injection patterns in retrieved chunks, builds grounded answers or safe unsupported refusal.
  - `app/agents/nodes/citation_verifier.py`: strips out-of-range/invalid citations, verifies document ownership, page existence, and normalized quote match against `DocumentPage` text.
- **Compiled Workflow**: `app/agents/graph.py` (`StateGraph` with conditional retry/unsupported/generate edges).

### Commands Executed & Verified
- Installed `langgraph==1.2.25`, `langchain-core==1.9.1`, `groq==1.7.0`, `openai==3.65.0`
- `pytest -v` (17/17 tests passing across Phases 1–4)

### Next Task
- **Phase 5**: Build Conversations, Messages, Citation persistence, SSE streaming chat endpoint (`POST /api/v1/chat`), user feedback endpoint, and Phase 5 tests.

---

## Phase 5 — Chat, Streaming, Citations & Analytics (2026-12-06)

### Implemented
- **Repositories**: `app/database/repositories/chat_repo.py` (conversations, messages, verified `MessageCitation` records, feedback upsert) and `app/database/repositories/analytics_repo.py` (workspace-scoped real metrics for overview, retrieval, and evaluation runs).
- **Schemas & Services**: `app/api/schemas/chat.py`, `app/api/schemas/analytics.py`, and `app/services/chat_service.py` supporting both synchronous LangGraph execution and SSE streaming (`event: status`, `event: token`, `event: done` with post-stream citation verification).
- **API Routes**: `app/api/routes/chat.py` (`POST /api/v1/chat`, `GET/DELETE /api/v1/conversations/*`, `POST /api/v1/messages/{id}/feedback`, `GET /api/v1/workspaces/{id}/suggestions`) and `app/api/routes/analytics.py` (`GET /api/v1/analytics/overview`, `/retrieval`, `/evaluation`).

### Commands Executed & Verified
- `pytest -v` (18/18 tests passing across Phases 1–5)

### Next Task
- **Phase 6**: Build the React + TypeScript + Vite + Tailwind + PDF.js frontend and connect every screen (Login/Register, Dashboard, Workspaces, Document Library, Research Chat with SSE & clickable citations, PDF Citation Viewer, Analytics) to live backend APIs.

---

## Phase 6 — React + TypeScript Frontend (2026-12-06)

### Implemented
- **Tooling & Styling**: Vite 6, React 18, TypeScript 5.7, Tailwind CSS v4 (dark/light mode toggle), TanStack Query, React Router v7, Lucide icons, `react-markdown` + `remark-gfm`, `pdfjs-dist`, Vitest + Testing Library.
- **API Client & Contexts**: `src/services/apiClient.ts` (Bearer JWT, auto refresh on 401, FormData upload, binary PDF fetch, SSE `ReadableStream` parser), `AuthContext`, `ThemeContext`, `WorkspaceContext`.
- **Pages & Components**:
  - `LoginPage` & `RegisterPage`
  - `AppLayout` (responsive sidebar, workspace switcher, dark/light toggle)
  - `DashboardPage` (real overview KPIs, recent document processing & conversations)
  - `LibraryPage` (workspace create/rename/delete, drag-and-drop multi-PDF upload, real stage polling, metadata modal, reprocess, delete, PDF open)
  - `ChatPage` + `CitationMarkdown` (SSE streaming, stop/retry/copy/feedback, research mode & document-scope controls, inline `[N]` citation buttons, Source Panel)
  - `PdfCitationModal` (PDF.js canvas rendering, page navigation, zoom, text-layer highlight overlays)
  - `AnalyticsPage` (real retrieval, citation, and evaluation metrics)

### Commands Executed & Verified
- `npm test` (`src/test/App.test.tsx` — 4/4 tests passing)
- `npm run build` (`tsc -b && vite build` — 0 TypeScript errors, production bundle built)

### Next Task
- **Phase 7**: Build the Evaluation & Benchmarking suite (curated sample documents, question dataset, retrieval metrics Recall@K/Precision@K/MRR/NDCG@K, faithfulness & citation metrics, 4-way retrieval ablation benchmark, and `EVALUATION.md`).

---

## Phase 7 — Evaluation & Benchmarking (2026-12-06)

### Implemented
- **Evaluation Metrics**: `app/evaluation/datasets.py`, `app/evaluation/retrieval_metrics.py` (`Recall@K`, `Precision@K`, `MRR`, `NDCG@K`), `app/evaluation/faithfulness.py` (faithfulness, answer relevance, citation correctness & coverage), `app/evaluation/ragas_evaluation.py` (optional LLM-judge adapter).
- **Sample Dataset & Scripts**: `scripts/generate_sample_docs.py` (4 original multi-page PDFs covering all 8 demos), `evaluation/test_questions.json` (8 curated questions), `scripts/ingest_demo.py`, `scripts/run_benchmark.py`, and `app/services/evaluation_service.py`.
- **Empirical Calibration**: Calibrated `MIN_EVIDENCE_SCORE=0.05` from measured `cross-encoder/ms-marco-MiniLM-L-6-v2` scores (`0.0000` unsupported vs `0.1818`–`0.9999` supported/multi-doc).
- **Real Benchmark Report**: Recorded measured metrics in `evaluation/benchmark_results/latest_benchmark.json` and `EVALUATION.md` (`hybrid_rrf_rerank` achieved `MRR=1.0000`, `NDCG@5=1.0000` vs `dense_only` `MRR=0.8857`, `NDCG@5=0.9100`).

### Commands Executed & Verified
- `python scripts/generate_sample_docs.py`
- `python scripts/run_benchmark.py` (with real `BAAI/bge-small-en-v1.5` & `cross-encoder/ms-marco-MiniLM-L-6-v2`)
- `pytest -v` (21/21 tests passing across Phases 1–7)

### Next Task
- **Phase 8**: Security & Reliability Hardening (rate limiting middleware, cross-tenant isolation audit, prompt injection & malformed upload hardening, missing API key & failure/retry tests).

---

## Phase 8 — Security & Reliability Hardening (2026-12-06)

### Implemented
- **Rate Limiting Middleware**: `app/core/rate_limit.py` implements thread-safe sliding-window rate limiting on `/auth/*`, `/chat`, and `/search` returning HTTP `429` with `Retry-After` headers.
- **Log Redaction Hardening**: Updated `app/core/logging.py` to redact any extra field containing `password`, `token`, `api_key`, `secret`, or `authorization`.
- **Security & Reliability Verification**: `backend/tests/test_phase8_security_reliability.py` verifies secret redaction in structured logs, clean HTTP `422` errors when `GROQ_API_KEY` / `OPENAI_API_KEY` are missing, rate limit enforcement (`429`), oversized/spoofed upload rejection, and SSE prompt-injection isolation.

### Commands Executed & Verified
- `pytest -v` (25/25 tests passing across Phases 1–8)

### Next Task
- **Phase 9**: Final deployment packaging (`backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` with persistent volumes and health checks), complete `README.md`, `RAG_PIPELINE.md`, `ENGINEERING_DECISIONS.md`, and final Definition of Done audit.

---

## Phase 9 — Deployment Packaging & Final Documentation (2026-12-06)

### Implemented
- **Containerization & Initialization**: `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`, `docker-compose.yml` (PostgreSQL 16, Qdrant, Redis, Backend, Frontend with health checks and persistent volumes), and `scripts/init_qdrant.py`.
- **Documentation**: `README.md`, `RAG_PIPELINE.md`, and `ENGINEERING_DECISIONS.md`.

### Final Verification Results
- `yaml.safe_load(docker-compose.yml)` validated 5 services and 5 persistent volumes.
- `scripts/init_qdrant.py` initialized Qdrant collection `nexus_chunks` (384-dim).
- Backend `pytest -v`: 25/25 passing.
- Frontend `npm test`: 4/4 passing; `npm run build` (`tsc -b && vite build`) succeeded with 0 errors.
