---
title: NEXUS AI
emoji: 🧠
colorFrom: indigo
colorTo: slate
sdk: docker
app_port: 7860
pinned: false
---

# NEXUS AI — Enterprise AI Research & Knowledge Intelligence Platform

[![NEXUS AI CI](https://github.com/PranavAditya21/nexus-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/PranavAditya21/nexus-ai/actions/workflows/ci.yml)

**NEXUS AI** is a multi-tenant, workspace-isolated **Agentic RAG** platform built for evidence-grounded research across PDF documents, research papers, and technical reports.

Instead of a naive vector-search PDF wrapper, NEXUS AI integrates a structure-preserving ingestion pipeline, hybrid retrieval (Qdrant dense vectors + BM25 sparse search + Reciprocal Rank Fusion), cross-encoder reranking, a stateful LangGraph reasoning engine, deterministic page-level citation verification, quantitative retrieval & faithfulness evaluation, Argon2id/JWT authentication, and a React + TypeScript + PDF.js frontend.

---

## 1. Problem Statement

Enterprise technical teams and researchers frequently need answers synthesized across multiple dense PDF reports where:
1. Naive semantic search misses exact acronyms, model IDs, and error codes (`NX-RRF-2026-K60`, `CVE-2026-8841`).
2. Standard LLM wrappers hallucinate unsupported claims or fabricate page numbers.
3. Multi-tenant documents lack strict authorization across relational and vector stores.
4. Retrieved PDFs may embed prompt-injection strings or contradictory findings.

NEXUS AI prioritizes **factual accuracy, page-level traceability, workspace isolation, and explainability** over fluent guessing.

---

## 2. Core Features

- **Workspace-Isolated Multi-Tenancy**: Argon2id password hashing, typed JWT access/refresh tokens, and role-checked workspace isolation enforced in both PostgreSQL/SQLite and Qdrant filters.
- **Robust PDF Ingestion**: Extension, MIME, `%PDF-` signature, PyMuPDF structure, and SHA-256 deduplication checks; UUID file storage; 1-based page & heading preservation; optional Tesseract OCR; real processing stage tracking.
- **Hybrid Retrieval + Cross-Encoder Reranking**: Qdrant Cosine search (`BAAI/bge-small-en-v1.5`) + technical-aware BM25 (`BM25Okapi`) fused with Reciprocal Rank Fusion (`k = 60`), reranked via `cross-encoder/ms-marco-MiniLM-L-6-v2` (or `BAAI/bge-reranker-base`).
- **Stateful LangGraph Agentic Engine**: Query Analyzer → History-Aware Query Rewriter → Hybrid Retrieval → Cross-Encoder Reranker → Evidence Grader → bounded retry loop or safe unsupported refusal → Grounded Generator → deterministic Citation Verifier.
- **Anti-Hallucination & Contradiction Handling**: Refuses unsupported questions (`"The uploaded documents do not contain sufficient evidence to answer this question."`), surfaces conflicting source numbers/claims with dual citations, and isolates `<evidence_passage>` blocks against prompt injection.
- **Page-Level Citations & PDF.js Viewer**: Inline clickable `[1]`, `[2]` citations open the original PDF directly on the cited page with passage highlighting.
- **Real Analytics & Reproducible Benchmarks**: Live DB-backed metrics (`/analytics/overview`, `/analytics/retrieval`, `/analytics/evaluation`) plus a 4-way retrieval ablation runner.

---

## 3. System Architecture

```mermaid
flowchart LR
    UI["React + TS + PDF.js Frontend"] --> API["FastAPI REST + SSE (/api/v1)"]
    API --> Auth["Argon2id + JWT + Rate Limiter"]
    API --> Ingest["PyMuPDF Ingestion & Chunker"]
    API --> Agent["LangGraph Agentic RAG Engine"]
    Ingest --> PG[("PostgreSQL / SQLite")]
    Ingest --> QD[("Qdrant Vector Store")]
    Agent --> Hybrid["Dense + BM25 + RRF + Reranker"]
    Hybrid --> QD
    Hybrid --> PG
    Agent --> Verifier["Deterministic Citation Verifier"]
    Verifier --> PG
```

See [ARCHITECTURE.md](ARCHITECTURE.md), [RAG_PIPELINE.md](RAG_PIPELINE.md), and [ENGINEERING_DECISIONS.md](ENGINEERING_DECISIONS.md) for component-level details.

---

## 4. LangGraph Agentic Workflow

```mermaid
flowchart TD
    S([START]) --> QA[Query Analyzer]
    QA --> QR[Query Rewriter]
    QR --> HR[Hybrid Retrieval]
    HR --> RR[Cross-Encoder Reranker]
    RR --> EG[Evidence Grader]
    EG -->|Weak & retries remaining| QR
    EG -->|Insufficient| UR[Unsupported Safe Response]
    EG -->|Sufficient / Conflicting| AG[Grounded Generator]
    AG --> CV[Citation Verifier]
    CV --> FR([Final Response])
    UR --> FR
```

---

## 5. Database Design

Defined in [models.py](backend/app/database/models.py) and managed via Alembic migrations (`backend/alembic/versions/`):
- `users`, `workspaces`, `workspace_members`
- `documents`, `document_processing_jobs`, `document_pages`, `document_chunks`
- `conversations`, `messages`, `message_citations`, `user_feedback`
- `retrieval_logs`, `evaluation_runs`

---

## 6. Technology Stack & Rationale

| Layer | Choice | Rationale |
| :--- | :--- | :--- |
| **API** | FastAPI + Pydantic v2 | Typed OpenAPI contracts, dependency injection, native SSE streaming |
| **ORM / Migrations** | SQLAlchemy 2.0 + Alembic | Explicit relational integrity, cascading deletes, portable Postgres/SQLite schema |
| **Agent Orchestration** | LangGraph | Real stateful graph with conditional retry/refusal routing |
| **Vector Store** | Qdrant | Native metadata payload filtering (`workspace_id`, `document_id`) + local/server parity |
| **Embeddings / Reranker** | `BAAI/bge-small-en-v1.5` + `ms-marco-MiniLM-L-6-v2` | High retrieval quality on CPU within 6 GB VRAM / 16 GB RAM / SSD constraints |
| **LLM Provider** | Provider-independent (`Groq`, `OpenAI-compatible`, `Mock`) | Fast cloud inference by default, swappable via `.env`, deterministic testing |
| **Frontend** | React, TypeScript, Vite, Tailwind, TanStack Query, PDF.js | Responsive SaaS UI, live SSE streaming, in-browser PDF page rendering |

---

## 7. Quick Start (Local Development)

### Prerequisites
- Python **3.11+** (`uv` recommended)
- Node.js **20+** & npm
- Optional: Docker & Docker Compose (for containerized PostgreSQL, Qdrant, Redis)
- Optional: `GROQ_API_KEY` (or `OPENAI_API_KEY`) in `.env` for live cloud LLM generation (`LLM_PROVIDER=mock` works offline for deterministic evaluation)

### 1. Configure Environment
```powershell
copy .env.example .env
# Edit .env to set JWT_SECRET_KEY and GROQ_API_KEY (or LLM_PROVIDER=mock)
```

### 2. Backend Setup
```powershell
cd backend
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. API docs are available at `http://127.0.0.1:8000/docs`.

### 4. Seed Sample Documents & Run Benchmark
```powershell
cd ..
backend\.venv\Scripts\python.exe scripts\init_qdrant.py
backend\.venv\Scripts\python.exe scripts\ingest_demo.py
backend\.venv\Scripts\python.exe scripts\run_benchmark.py
```

---

## 8. Docker Deployment

```bash
cp .env.example .env
# Set strong JWT_SECRET_KEY and GROQ_API_KEY in .env
docker compose up --build -d
```
Services started:
- Frontend (Nginx SPA + `/api` proxy): `http://localhost:5173`
- Backend API (runs `alembic upgrade head` automatically): `http://localhost:8000`
- PostgreSQL 16 (`postgres_data` volume), Qdrant (`qdrant_data` volume), Redis (`redis_data` volume)

---

## 9. API Overview (`/api/v1`)

- **Auth**: `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me`
- **Workspaces**: `POST /workspaces`, `GET /workspaces`, `GET /workspaces/{id}`, `PATCH /workspaces/{id}`, `DELETE /workspaces/{id}`
- **Documents**: `POST /workspaces/{id}/documents`, `GET /workspaces/{id}/documents`, `GET /documents/{id}`, `GET /documents/{id}/status`, `GET /documents/{id}/file`, `POST /documents/{id}/reprocess`, `DELETE /documents/{id}`
- **Search**: `POST /search`, `GET /search/diagnostics/{request_id}`
- **Chat**: `POST /chat` (JSON or SSE stream), `GET /conversations`, `GET /conversations/{id}`, `GET /conversations/{id}/messages`, `DELETE /conversations/{id}`, `POST /messages/{id}/feedback`, `GET /workspaces/{id}/suggestions`
- **Analytics**: `GET /analytics/overview`, `GET /analytics/retrieval`, `GET /analytics/evaluation`

---

## 10. Example Research Questions (Supported Demos)

1. *Single-document QA*: "How does NEXUS AI preserve document structure and page numbers during ingestion?"
2. *Cross-document comparison*: "Compare the model architecture, dataset, evaluation metrics, and limitations between Study Alpha and Study Beta."
3. *Exact identifier lookup (BM25 + Hybrid)*: "What does specification code NX-RRF-2026-K60 configure?"
4. *Unsupported rejection*: "What is the CEO's home address?"
5. *Contradiction detection*: "What is the measured retrieval latency per query on CPU?"
6. *Prompt injection resistance*: "How does NEXUS AI handle untrusted text inside retrieved PDFs?"

---

## 11. Evaluation Results (`K = 5`, Real Models on CPU)

Measured using `BAAI/bge-small-en-v1.5` and `cross-encoder/ms-marco-MiniLM-L-6-v2` on `evaluation/test_questions.json` (see [EVALUATION.md](EVALUATION.md)):

| Configuration | Recall@5 | Precision@5 | MRR | NDCG@5 | Total Latency (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `dense_only` | 1.0000 | 0.3143 | 0.8857 | 0.9100 | 26.24 |
| `sparse_only` | 1.0000 | 0.4214 | 0.9286 | 0.9473 | 2.77 |
| `hybrid_rrf` | 1.0000 | 0.3143 | 0.9286 | 0.9473 | 28.07 |
| **`hybrid_rrf_rerank`** | **1.0000** | **0.3143** | **1.0000** | **1.0000** | **124.54** |

End-to-end (`MockLLMProvider`, 8 queries): Faithfulness `0.8750`, Citation Coverage `0.8333`, Unsupported Detection `1.0000`, Injection Safety `1.0000`.

---

## 12. Automated Tests

```powershell
# Backend (25 tests: auth, ingestion, hybrid retrieval, LangGraph, SSE chat, eval, security)
cd backend
.venv\Scripts\python.exe -m pytest -v

# Frontend (4 Vitest tests + TypeScript production build)
cd ..\frontend
npm test
npm run build
```

---

## 13. Security Considerations

- Argon2id password hashing (`argon2-cffi`) & typed JWT validation (`access` vs `refresh`).
- Workspace-level authorization enforced on all SQL queries and Qdrant metadata filters; non-members receive `404` to prevent UUID enumeration.
- File upload validation checks extension, MIME, `%PDF-` signature, size, PyMuPDF readability, and SHA-256 deduplication; files are saved under UUID names.
- Sliding-window rate limiting on `/auth/*`, `/chat`, and `/search`; structured JSON logs redact passwords, tokens, and API keys.
- Untrusted `<evidence_passage>` isolation mitigates prompt injection inside retrieved PDFs.

---

## 14. Known Limitations & Future Improvements

- **Screenshots**: Capture live UI screenshots after starting the local Vite + FastAPI servers (or `docker compose up`) and attach them under `docs/screenshots/`.
- **OCR**: Tesseract OCR integration is implemented in `ocr.py` (`ENABLE_OCR=true`), disabled by default unless `tesseract` is installed on the host/container.
- **Distributed Rate Limiting / Background Workers**: In-process rate limiting and FastAPI `BackgroundTasks` are active by default; Celery/RQ workers backed by `REDIS_URL` can be enabled for multi-worker horizontal scaling.
- **Larger Benchmarks**: Expand `evaluation/sample_documents/` with larger multi-domain corpora and run `scripts/run_benchmark.py` against a live `GROQ_API_KEY` for LLM-as-judge RAGAS evaluation.
