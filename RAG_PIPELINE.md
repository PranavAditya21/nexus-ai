# NEXUS AI — RAG Pipeline Deep Dive

This document explains every stage of the **NEXUS AI** retrieval-augmented generation pipeline from raw PDF upload to verified page-level citations.

---

## 1. Document Ingestion (`backend/app/ingestion/`)

1. **Upload Validation (`pdf_loader.py`)**
   - Rejects non-`.pdf` extensions, empty payloads, oversized files (`MAX_UPLOAD_SIZE_MB`), unsupported MIME types, missing `%PDF-` signatures, password-protected PDFs, and unparseable streams.
   - Computes SHA-256 `file_hash` to block duplicate uploads within the same workspace (`409 Conflict`).
   - Stores files under UUID names (`{document_id}.pdf`) inside a `Path.resolve()`-guarded workspace directory.

2. **Page-Preserving Extraction & Optional OCR (`text_extractor.py`, `metadata_extractor.py`, `ocr.py`)**
   - Extracts text page-by-page using PyMuPDF (`pymupdf`), preserving 1-based page numbers and PDF metadata (`title`, `author`, `subject`).
   - Normalizes whitespace while preserving paragraph breaks (`\n\n`).
   - If `ENABLE_OCR=true` and a page has `< 25` native characters, renders the page to PNG and runs Tesseract OCR (`is_ocr=True`).
   - If a PDF yields zero extractable text across all pages, ingestion fails explicitly (`status="failed"`) instead of indexing empty content.

3. **Structure-Aware Chunking (`chunker.py`)**
   - Detects section headings (Markdown headings, numbered sections like `1.2 Architecture`, standard academic headers, short uppercase lines).
   - Splits at heading boundaries first so adjacent sections never bleed into one chunk.
   - Merges paragraphs up to `CHUNK_SIZE` (default `800` chars), splitting oversized paragraphs at sentence boundaries with `CHUNK_OVERLAP` (`120` chars).
   - Preserves `page_number`, `page_end`, `section_title`, `content_hash`, and per-page `page_segments` JSON.

4. **Optional Contextual Enrichment (`contextual_enrichment.py`)**
   - When `ENABLE_CONTEXTUAL_ENRICHMENT=true`, constructs `enriched_text` containing document title, filename, section, and page range for embedding **without modifying `chunk.text`**. Citations always quote raw source text.

5. **Batch Embedding & Idempotent Qdrant Indexing (`embeddings.py`, `vector_store.py`)**
   - Default embedder: `BAAI/bge-small-en-v1.5` (384-dim, CPU-compatible, LRU-cached by `(model, sha256(text))`, normalized vectors, BGE query instruction prefix).
   - Stores vectors in Qdrant under named vector `"dense"` with deterministic UUIDv5 point IDs (`uuid5(NAMESPACE_DNS, chunk_id)`), deleting prior document vectors before re-indexing.
   - Persists `DocumentPage` and `DocumentChunk` rows in PostgreSQL/SQLite for BM25 search and deterministic citation verification.

---

## 2. Hybrid Retrieval & Reranking (`backend/app/retrieval/`)

1. **Dense Search (`dense_search.py`)** — Queries Qdrant `query_points` with mandatory `workspace_id` and optional `document_id` filters.
2. **Sparse BM25 Search (`sparse_search.py`)** — Uses `tokenize_technical` (preserving hyphenated/alphanumeric codes such as `NX-RRF-2026-K60` and `CVE-2026-8841` alongside split sub-tokens) and `BM25Okapi` over authorized workspace chunks.
3. **Reciprocal Rank Fusion (`hybrid_search.py`)** — Combines dense and sparse candidate lists without uncalibrated score averaging:
   $$RRF\_score(d) = \sum_{i} \frac{1}{k + rank_i(d)} \quad (k = 60)$$
4. **Cross-Encoder Reranking (`reranker.py`)** — Scores `(query, chunk.text)` pairs with `cross-encoder/ms-marco-MiniLM-L-6-v2` (or `BAAI/bge-reranker-base`) and maps logits via sigmoid to `[0, 1]`.

---

## 3. LangGraph Agentic Workflow (`backend/app/agents/`)

```mermaid
flowchart TD
    Start([START]) --> QA[Query Analyzer]
    QA --> QR[Query Rewriter]
    QR --> HR[Hybrid Retrieval: Dense + BM25 + RRF]
    HR --> RR[Cross-Encoder Reranker]
    RR --> EG[Evidence Grader]
    EG -->|Weak & Retries Left| QR
    EG -->|Insufficient| Unsup[Unsupported Safe Response]
    EG -->|Sufficient / Conflicting| Gen[Grounded Answer Generator]
    Gen --> CV[Citation Verifier]
    CV --> Final([Final Response + Verified Citations])
    Unsup --> Final
```

- **Prompt Injection Defense**: Retrieved passages are wrapped in `<evidence_passage ...>` tags labeled as untrusted external data, and imperative override strings are flagged in `execution_metadata`.
- **Deterministic Citation Verifier (`citation_verifier.py`)**:
  1. Strips out-of-range `[N]` markers.
  2. Verifies `document_id` and `page_number` exist in the authorized workspace's `documents` and `document_pages` tables.
  3. Verifies normalized quoted text appears in the stored source page text and resolves `page_segments` to the exact page.

---

## 4. SSE Streaming + Post-Stream Verification (`backend/app/services/chat_service.py`)

When `stream=true`:
1. `build_evidence_gathering_graph` executes stages up to `relevance_grader` and emits `event: status`.
2. Tokens stream live via `event: token`.
3. Once generation finishes, `verify_answer_citations` validates every `[N]` against PostgreSQL/SQLite pages, persists `Message` and `MessageCitation` rows, and emits `event: done` with the verified answer, citations, and execution metadata.
