# NEXUS AI — System Architecture

## 1. Overview

**NEXUS AI** (Enterprise AI Research and Knowledge Intelligence Platform) is a multi-tenant, workspace-isolated, evidence-grounded Agentic RAG system built for high-precision document intelligence across PDFs, research papers, and technical reports.

Unlike naive vector-search chatbots, NEXUS AI enforces:
- **Strict workspace & document authorization** across both relational metadata (PostgreSQL) and vector storage (Qdrant).
- **Structure- & page-preserving ingestion** with optional OCR and optional contextual enrichment that never overwrites original source text.
- **Hybrid Retrieval (Dense + BM25 Sparse + Reciprocal Rank Fusion)** followed by **Cross-Encoder Reranking**.
- **Stateful LangGraph Agentic Workflow** with query analysis, history-aware query rewriting, evidence sufficiency grading, bounded retry loops, and deterministic **post-generation citation verification**.
- **Anti-hallucination guarantees** including unsupported question rejection, contradiction surfacing, and prompt-injection isolation (retrieved PDF text is always treated as untrusted data).

---

## 2. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Frontend (React + TypeScript + Vite + Tailwind + PDF.js)"]
        UI["Workspace, Library, Research Chat, Analytics"]
        PDFViewer["Page-Level Citation & PDF Viewer"]
    end

    subgraph API["FastAPI Backend (/api/v1)"]
        Auth["Auth & RBAC (Argon2 + JWT)"]
        WS["Workspace & Document APIs"]
        Chat["Streaming Chat (SSE) & Search APIs"]
        Analytics["Analytics & Evaluation APIs"]
    end

    subgraph Ingestion["Document Ingestion Pipeline"]
        Val["MIME / Magic-Byte / Hash Validation"]
        Extract["PyMuPDF Page Extractor (+ Optional Tesseract OCR)"]
        Chunk["Structure-Aware Chunker (Page Ranges + Headings)"]
        Embed["Batch Embedder (BAAI/bge-small-en-v1.5)"]
    end

    subgraph AgenticRAG["LangGraph Agentic RAG Engine"]
        QA["1. Query Analyzer"]
        QR["2. Query Rewriter"]
        HR["3. Hybrid Retrieval (Dense + Sparse + RRF)"]
        RR["4. Cross-Encoder Reranker"]
        EG["5. Evidence Grader"]
        Route{"Sufficient?"}
        Gen["6. Grounded Answer Generator"]
        CV["7. Citation Verifier"]
        Safe["Safe Unsupported Response"]
    end

    subgraph Storage["Data & Vector Stores"]
        PG[("PostgreSQL (Users, Workspaces, Docs, Jobs, Chats, Citations, Logs)")]
        QD[("Qdrant (Vectors + Workspace/Doc Payloads)")]
        FS[("Safe Local File Store (UUID-keyed PDFs)")]
        RD[("Redis (Optional Job Coordination)")]
    end

    UI --> Auth & WS & Chat & Analytics
    Chat --> AgenticRAG
    WS --> Ingestion
    Ingestion --> PG & QD & FS
    HR --> QD
    QA --> QR --> HR --> RR --> EG --> Route
    Route -->|Weak & Retries Left| QR
    Route -->|Insufficient| Safe
    Route -->|Sufficient| Gen --> CV --> Chat
    Chat --> PG
    UI --> PDFViewer
```

---

## 3. Component Responsibilities

| Layer | Responsibility | Key Modules |
| :--- | :--- | :--- |
| **Core & Security** | Env config, Argon2 password hashing, JWT issue/verify, structured logging, typed exceptions | `app/core/`, `app/config.py` |
| **Database** | SQLAlchemy 2.0 ORM models, Alembic migrations, repository pattern, workspace isolation | `app/database/` |
| **Ingestion** | Magic-byte/hash validation, PyMuPDF extraction, optional OCR, paragraph/section chunking, batch embeddings | `app/ingestion/` |
| **Retrieval** | Qdrant dense search, BM25 sparse search, RRF fusion, cross-encoder reranking, retrieval logs | `app/retrieval/` |
| **Agentic Engine** | LangGraph typed state machine, query analysis/rewriting, evidence grading, citation verification | `app/agents/` |
| **Evaluation** | Recall@K, Precision@K, MRR, NDCG@K, faithfulness, citation correctness, retrieval ablation benchmarks | `app/evaluation/` |
| **Frontend** | SaaS research workspace, real-time ingestion status, SSE chat, inline citations, PDF.js page viewer, analytics | `frontend/src/` |

---

## 4. Development Roadmap (Incremental Phases)

- **Phase 0**: Environment audit, directory scaffolding, architecture, compatibility plan, `.env.example`, Git init.
- **Phase 1**: Backend foundation (FastAPI, config, SQLAlchemy 2.0, Alembic, Argon2 + JWT auth, workspace CRUD + isolation, health checks, unit/API tests).
- **Phase 2**: Document ingestion engine (secure upload, PDF validation, PyMuPDF page extraction, structure-aware chunking, embeddings, Qdrant indexing, processing status tracking).
- **Phase 3**: Advanced hybrid retrieval (dense Qdrant search, BM25 sparse search, RRF fusion, cross-encoder reranker, retrieval diagnostics & logs).
- **Phase 4**: LangGraph agentic RAG engine (typed state, analyzer, rewriter, grader, conditional retry/refusal routing, grounded generator, citation verifier).
- **Phase 5**: Chat, SSE streaming & page-level citations (conversation persistence, message/citation storage, verification, PDF page endpoint).
- **Phase 6**: React + TypeScript frontend (Auth, Dashboard, Workspaces, Document Library, Chat with SSE & inline citations, PDF.js viewer, Analytics).
- **Phase 7**: Evaluation & benchmarking suite (curated dataset, 4-way retrieval ablation, faithfulness & citation metrics, `EVALUATION.md`).
- **Phase 8**: Security & reliability hardening (isolation audit, prompt-injection tests, failure/retry tests, rate limiting).
- **Phase 9**: Final polish, Docker Compose deployment verification, `README.md`, `RAG_PIPELINE.md`, `ENGINEERING_DECISIONS.md`.
