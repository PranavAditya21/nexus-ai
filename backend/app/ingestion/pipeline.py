"""End-to-end document ingestion pipeline orchestrator."""

from pathlib import Path
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.logging import get_logger
from app.database.models import DocumentChunk, DocumentPage
from app.database.repositories.document_repo import DocumentRepository
from app.ingestion.chunker import chunk_extracted_pages
from app.ingestion.contextual_enrichment import build_contextual_enrichment
from app.ingestion.embeddings import EmbeddingProvider, get_embedding_provider
from app.ingestion.text_extractor import extract_pdf_pages
from app.ingestion.vector_store import QdrantVectorStore

logger = get_logger(__name__)


class IngestionPipeline:
    """Runs extraction, chunking, optional enrichment, embedding, and Qdrant indexing."""

    def __init__(
        self,
        db: Session,
        embedder: Optional[EmbeddingProvider] = None,
        vector_store: Optional[QdrantVectorStore] = None,
        llm_enricher: Optional[Callable[[str, str], str]] = None,
    ) -> None:
        self.db = db
        self.repo = DocumentRepository(db)
        self.settings = get_settings()
        self._embedder = embedder
        self.vector_store = vector_store or QdrantVectorStore()
        self.llm_enricher = llm_enricher

    @property
    def embedder(self) -> EmbeddingProvider:
        if self._embedder is None:
            self._embedder = get_embedding_provider()
        return self._embedder

    def process_document(self, document_id: str, job_id: Optional[str] = None) -> None:
        """Process a stored document and update real stage statuses in PostgreSQL/SQLite."""
        doc = self.repo.get_by_id(document_id)
        if doc is None:
            logger.warning("Document not found for ingestion", extra={"extra_data": {"document_id": document_id}})
            return

        job = self.repo.get_job_by_id(job_id) if job_id else self.repo.get_latest_job(document_id)
        if job is None:
            job = self.repo.create_job(document_id)

        pdf_path = Path(self.settings.upload_dir).resolve() / doc.workspace_id / doc.filename

        try:
            # Stage 1: Extracting
            self.repo.update_status(doc, job, status="extracting", stage="extracting")

            def _on_page(processed: int, total: int) -> None:
                if processed == total or processed % 5 == 0:
                    self.repo.update_status(
                        doc,
                        job,
                        status="extracting",
                        stage="extracting",
                        total_pages=total,
                        processed_pages=processed,
                    )

            metadata, pages = extract_pdf_pages(
                pdf_path=pdf_path,
                fallback_title=doc.original_filename,
                enable_ocr=self.settings.enable_ocr,
                on_page_processed=_on_page,
            )
            doc.title = metadata.title
            doc.author = metadata.author
            doc.subject = metadata.subject
            doc.doc_metadata = metadata.raw_metadata

            # Stage 2: Chunking
            self.repo.update_status(
                doc,
                job,
                status="chunking",
                stage="chunking",
                total_pages=metadata.page_count,
                processed_pages=metadata.page_count,
            )
            chunks = chunk_extracted_pages(
                pages=pages,
                document_id=doc.id,
                workspace_id=doc.workspace_id,
                chunk_size=self.settings.chunk_size,
                chunk_overlap=self.settings.chunk_overlap,
            )
            if not chunks:
                raise ValueError("Document chunking produced zero chunks")

            # Optional contextual enrichment (never mutates chunk.text)
            texts_to_embed: list[str] = []
            enriched_map: dict[str, Optional[str]] = {}
            for chunk in chunks:
                enriched = build_contextual_enrichment(
                    chunk=chunk,
                    doc_title=metadata.title,
                    original_filename=doc.original_filename,
                    enable_enrichment=self.settings.enable_contextual_enrichment,
                    llm_summarizer=self.llm_enricher,
                )
                enriched_map[chunk.chunk_id] = enriched
                texts_to_embed.append(enriched if enriched is not None else chunk.text)

            # Stage 3: Embedding
            self.repo.update_status(
                doc,
                job,
                status="embedding",
                stage="embedding",
                total_chunks=len(chunks),
            )
            vectors = self.embedder.embed_documents(texts_to_embed)
            doc.embedding_model = self.embedder.model_name

            # Stage 4: Indexing (idempotent: clear previous vectors before upserting)
            self.repo.update_status(doc, job, status="indexing", stage="indexing")
            self.vector_store.delete_document_chunks(workspace_id=doc.workspace_id, document_id=doc.id)
            self.vector_store.upsert_chunks(
                chunks=chunks,
                vectors=vectors,
                embedding_model=self.embedder.model_name,
                original_filename=doc.original_filename,
                doc_title=metadata.title,
            )

            # Persist pages & chunks in DB for BM25 sparse search & citation verification
            page_models = [
                DocumentPage(
                    document_id=doc.id,
                    page_number=p.page_number,
                    text=p.text,
                    is_ocr=p.is_ocr,
                    char_count=p.char_count,
                )
                for p in pages
            ]
            chunk_models = [
                DocumentChunk(
                    id=c.chunk_id,
                    document_id=doc.id,
                    workspace_id=doc.workspace_id,
                    page_number=c.page_number,
                    page_end=c.page_end,
                    section_title=c.section_title,
                    chunk_index=c.chunk_index,
                    text=c.text,
                    enriched_text=enriched_map[c.chunk_id],
                    content_hash=c.content_hash,
                    is_ocr=c.is_ocr,
                    char_count=len(c.text),
                    page_segments=c.page_segments,
                )
                for c in chunks
            ]
            self.repo.replace_pages_and_chunks(doc.id, page_models, chunk_models)

            # Stage 5: Completed
            self.repo.update_status(
                doc,
                job,
                status="completed",
                stage="completed",
                total_pages=metadata.page_count,
                processed_pages=metadata.page_count,
                total_chunks=len(chunks),
            )
            logger.info(
                "Document ingestion completed",
                extra={
                    "extra_data": {
                        "document_id": doc.id,
                        "workspace_id": doc.workspace_id,
                        "pages": metadata.page_count,
                        "chunks": len(chunks),
                    }
                },
            )
        except Exception as exc:
            logger.exception(
                "Document ingestion failed",
                extra={"extra_data": {"document_id": doc.id, "error": str(exc)}},
            )
            self.repo.update_status(
                doc,
                job,
                status="failed",
                stage="failed",
                error_message=str(exc),
            )
