"""Idempotent 1-Click Recruiter Demo seeding service (account, sample PDFs, benchmark runs)."""

import secrets
from pathlib import Path
from typing import List, Optional, Tuple

import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.logging import get_logger
from app.core.security import hash_password
from app.database.models import EvaluationRun, User, Workspace
from app.database.repositories.document_repo import DocumentRepository
from app.database.repositories.user_repo import UserRepository
from app.database.repositories.workspace_repo import WorkspaceRepository
from app.evaluation.datasets import EvalQuestion, ExpectedSource, load_eval_dataset
from app.ingestion.embeddings import EmbeddingProvider
from app.ingestion.pdf_loader import save_validated_pdf
from app.ingestion.pipeline import IngestionPipeline
from app.ingestion.vector_store import QdrantVectorStore
from app.retrieval.reranker import RerankerProvider
from app.services.evaluation_service import EvaluationService

logger = get_logger(__name__)

DEMO_USER_EMAIL = "demo@nexus-ai.app"
DEMO_USER_NAME = "Recruiter Demo"
DEMO_WORKSPACE_NAME = "NEXUS AI Live Demo"


def _repo_evaluation_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "evaluation"


def _build_fallback_sample_pdfs() -> List[Tuple[str, bytes]]:
    """Generate real sample research PDFs via PyMuPDF if evaluation/sample_documents is unavailable."""
    samples = [
        (
            "nexus_architecture_guide.pdf",
            "NEXUS AI Architecture Guide",
            [
                (
                    "1. Document Ingestion & Structure Preservation\n\n"
                    "NEXUS AI uses PyMuPDF with structure-aware chunking preserving section headings, "
                    "paragraph boundaries, and 1-based page numbers. Every chunk records page_number, "
                    "page_end, and SHA-256 content hashes for deterministic citation verification."
                ),
                (
                    "2. Hybrid Retrieval & Reciprocal Rank Fusion\n\n"
                    "NEXUS AI combines Qdrant dense vector search with technical-aware BM25 lexical matching "
                    "and merges candidate sets using Reciprocal Rank Fusion (k = 60). This preserves exact "
                    "acronyms, model IDs, and semantic intent simultaneously."
                ),
                (
                    "3. LangGraph Agentic Reasoning Workflow\n\n"
                    "LangGraph coordinates Query Analyzer, Query Rewriter, Hybrid Retrieval, Cross-Encoder "
                    "Reranker, Evidence Grader, Grounded Answer Generator, and Citation Verifier nodes with "
                    "bounded retry loops and safe insufficient-evidence refusal."
                ),
            ],
        ),
        (
            "hybrid_rag_study_alpha.pdf",
            "Hybrid RAG Benchmark Study Alpha",
            [
                (
                    "Study Alpha: Bi-Encoder + BM25 on MS MARCO\n\n"
                    "Study Alpha evaluates bi-encoder semantic retrieval fused with BM25 lexical scoring on "
                    "MS MARCO using MRR@10. Hybrid RRF improves Recall@5 by 14.2% over dense-only retrieval."
                ),
                (
                    "Latency & System Findings\n\n"
                    "Study Alpha reports a measured retrieval latency of 42 ms per query on CPU while "
                    "maintaining strict tenant isolation across vector collections."
                ),
            ],
        ),
        (
            "cross_encoder_study_beta.pdf",
            "Cross-Encoder Reranking Study Beta",
            [
                (
                    "Study Beta: Cross-Encoder Reranking on BEIR\n\n"
                    "Study Beta evaluates cross-encoder reranking on the BEIR benchmark using NDCG@10. "
                    "Joint query-passage scoring resolves subtle multi-document contradictions."
                ),
                (
                    "Latency Comparison\n\n"
                    "Study Beta reports 118 ms per query on CPU due to full cross-attention reranking "
                    "over top-15 fused candidates."
                ),
            ],
        ),
    ]
    built: List[Tuple[str, bytes]] = []
    for filename, title, pages in samples:
        pdf = pymupdf.open()
        pdf.set_metadata({"title": title, "author": "NEXUS Research"})
        for text in pages:
            page = pdf.new_page()
            page.insert_textbox(pymupdf.Rect(64, 64, 530, 760), text, fontsize=11)
        built.append((filename, pdf.tobytes()))
        pdf.close()
    return built


def _load_demo_pdfs() -> List[Tuple[str, bytes]]:
    sample_dir = _repo_evaluation_dir() / "sample_documents"
    if sample_dir.exists():
        files = sorted(sample_dir.glob("*.pdf"))
        if files:
            return [(f.name, f.read_bytes()) for f in files]
    return _build_fallback_sample_pdfs()


def _load_demo_questions() -> List[EvalQuestion]:
    dataset_file = _repo_evaluation_dir() / "test_questions.json"
    if dataset_file.exists():
        return load_eval_dataset(dataset_file)
    return [
        EvalQuestion(
            id="demo_q1",
            category="factual",
            demo_type="Single-doc QA",
            question="How does NEXUS AI preserve document structure and page numbers during ingestion?",
            expected_answer="PyMuPDF structure-aware chunking preserves 1-based page numbers.",
            expected_sources=[ExpectedSource(filename="nexus_architecture_guide.pdf", page_number=1)],
        ),
        EvalQuestion(
            id="demo_q2",
            category="comparison",
            demo_type="Comparison",
            question="What retrieval latency per query on CPU do Study Alpha and Study Beta report?",
            expected_answer="Study Alpha reports 42 ms and Study Beta reports 118 ms.",
            expected_sources=[
                ExpectedSource(filename="hybrid_rag_study_alpha.pdf", page_number=2),
                ExpectedSource(filename="cross_encoder_study_beta.pdf", page_number=2),
            ],
        ),
    ]


class DemoSeedService:
    """Creates or reuses the sandboxed recruiter demo workspace with sample indexed PDFs."""

    def __init__(
        self,
        db: Session,
        embedder: Optional[EmbeddingProvider] = None,
        vector_store: Optional[QdrantVectorStore] = None,
        reranker: Optional[RerankerProvider] = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.embedder = embedder
        self.vector_store = vector_store or QdrantVectorStore()
        self.reranker = reranker

    def get_or_seed_demo_user(self) -> User:
        user_repo = UserRepository(self.db)
        user = user_repo.get_by_email(DEMO_USER_EMAIL)
        if user is None:
            user = user_repo.create(
                email=DEMO_USER_EMAIL,
                hashed_password=hash_password(secrets.token_urlsafe(32)),
                full_name=DEMO_USER_NAME,
            )

        ws_repo = WorkspaceRepository(self.db)
        workspaces, _ = ws_repo.list_for_user(user.id)
        demo_ws = next((w for w in workspaces if w.name == DEMO_WORKSPACE_NAME), None)
        if demo_ws is None:
            demo_ws = ws_repo.create(
                owner_id=user.id,
                name=DEMO_WORKSPACE_NAME,
                description="Pre-indexed research workspace for interactive demo exploration.",
            )

        self._ensure_demo_documents(user=user, workspace=demo_ws)
        self._ensure_demo_evaluation(user=user, workspace=demo_ws)
        return user

    def _ensure_demo_documents(self, user: User, workspace: Workspace) -> None:
        doc_repo = DocumentRepository(self.db)
        existing_docs, _ = doc_repo.list_for_workspace(workspace.id, limit=50)
        completed_names = {d.original_filename for d in existing_docs if d.status == "completed"}

        sample_pdfs = _load_demo_pdfs()
        if all(name in completed_names for name, _ in sample_pdfs):
            return

        pipeline = IngestionPipeline(
            db=self.db,
            embedder=self.embedder,
            vector_store=self.vector_store,
        )

        for filename, pdf_bytes in sample_pdfs:
            if filename in completed_names:
                continue
            validated = save_validated_pdf(
                file_bytes=pdf_bytes,
                original_filename=filename,
                content_type="application/pdf",
                workspace_id=workspace.id,
                upload_dir=self.settings.upload_dir,
                max_upload_size_mb=self.settings.max_upload_size_mb,
            )
            dup = doc_repo.get_by_hash_in_workspace(workspace.id, validated.file_hash)
            if dup is not None:
                validated.stored_path.unlink(missing_ok=True)
                doc = dup
            else:
                doc = doc_repo.create(
                    document_id=validated.document_id,
                    workspace_id=workspace.id,
                    uploaded_by=user.id,
                    filename=validated.stored_filename,
                    original_filename=validated.original_filename,
                    file_hash=validated.file_hash,
                    file_size=validated.file_size,
                    mime_type=validated.mime_type,
                    embedding_model=self.settings.embedding_model,
                )
                doc.page_count = validated.page_count
                self.db.add(doc)
                self.db.commit()
                self.db.refresh(doc)

            if doc.status != "completed":
                job = doc_repo.create_job(doc.id)
                try:
                    pipeline.process_document(document_id=doc.id, job_id=job.id)
                except Exception as exc:
                    logger.warning(
                        "Demo sample ingestion skipped/failed for %s: %s",
                        filename,
                        exc,
                    )

    def _ensure_demo_evaluation(self, user: User, workspace: Workspace) -> None:
        has_runs = self.db.scalar(
            select(EvaluationRun.id).where(EvaluationRun.workspace_id == workspace.id).limit(1)
        )
        if has_runs is not None:
            return

        doc_repo = DocumentRepository(self.db)
        docs, _ = doc_repo.list_for_workspace(workspace.id, limit=20)
        if not any(d.status == "completed" for d in docs):
            return

        try:
            eval_svc = EvaluationService(
                db=self.db,
                embedder=self.embedder,
                vector_store=self.vector_store,
                reranker=self.reranker,
            )
            eval_svc.run_retrieval_benchmark(
                workspace_id=workspace.id,
                user_id=user.id,
                questions=_load_demo_questions(),
                persist=True,
            )
        except Exception as exc:
            logger.warning("Demo evaluation seeding skipped: %s", exc)
