"""BM25 sparse keyword retrieval preserving technical terms, acronyms, and identifiers."""

import re
from typing import List, Optional, Tuple

from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Document, DocumentChunk
from app.retrieval.models import RetrievedChunk

_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "is", "are", "was", "were", "be", "been", "being",
    "this", "that", "these", "those", "it", "its", "as", "into", "about",
}


def tokenize_technical(text: str) -> List[str]:
    """Tokenize text while retaining exact technical codes, model names, and sub-tokens.

    Examples:
        'Llama-3.3-70B' -> ['llama-3.3-70b', 'llama', '3', '3', '70b']
        'CVE-2025-1042' -> ['cve-2025-1042', 'cve', '2025', '1042']
    """
    lowered = text.lower()
    raw_terms = re.findall(r"[a-z0-9]+(?:[._\-/][a-z0-9]+)*", lowered)
    tokens: List[str] = []
    for term in raw_terms:
        if term in _STOPWORDS:
            continue
        tokens.append(term)
        # Also emit split sub-parts for compound identifiers (hyphen/underscore/slash/dot)
        if any(sep in term for sep in ("-", "_", "/", ".")):
            for part in re.split(r"[._\-/]+", term):
                if part and part not in _STOPWORDS:
                    tokens.append(part)
    return tokens


class SparseSearcher:
    """Performs BM25 keyword retrieval scoped to authorized workspace chunks."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _load_workspace_chunks(
        self, workspace_id: str, document_ids: Optional[List[str]] = None
    ) -> List[Tuple[DocumentChunk, Document]]:
        stmt = (
            select(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.workspace_id == workspace_id,
                Document.workspace_id == workspace_id,
                Document.status == "completed",
            )
        )
        if document_ids:
            stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))
        stmt = stmt.order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        return list(self.db.execute(stmt).all())

    def search(
        self,
        query: str,
        workspace_id: str,
        top_k: int = 15,
        document_ids: Optional[List[str]] = None,
    ) -> List[RetrievedChunk]:
        if not query.strip() or top_k <= 0:
            return []

        query_tokens = tokenize_technical(query)
        if not query_tokens:
            return []

        rows = self._load_workspace_chunks(workspace_id=workspace_id, document_ids=document_ids)
        if not rows:
            return []

        corpus_tokens: List[List[str]] = []
        for chunk, doc in rows:
            # Include section title & original filename lightly so title/code matches boost cleanly
            searchable = f"{doc.original_filename} {chunk.section_title} {chunk.text}"
            toks = tokenize_technical(searchable)
            corpus_tokens.append(toks if toks else ["empty"])

        bm25 = BM25Okapi(corpus_tokens)
        scores = bm25.get_scores(query_tokens)

        # Rank positive scores; Note: on tiny 1-2 doc corpora BM25 IDF can be <=0 for common terms,
        # so fallback to exact token overlap scoring if all BM25 scores are <= 0.
        scored_indices = [(idx, float(score)) for idx, score in enumerate(scores) if score > 0.0]
        if not scored_indices:
            q_set = set(query_tokens)
            for idx, doc_toks in enumerate(corpus_tokens):
                overlap = len(q_set.intersection(doc_toks))
                if overlap > 0:
                    scored_indices.append((idx, float(overlap) / max(len(q_set), 1)))

        scored_indices.sort(key=lambda item: item[1], reverse=True)

        results: List[RetrievedChunk] = []
        for idx, score in scored_indices[:top_k]:
            chunk, doc = rows[idx]
            results.append(
                RetrievedChunk(
                    chunk_id=chunk.id,
                    document_id=chunk.document_id,
                    workspace_id=chunk.workspace_id,
                    original_filename=doc.original_filename,
                    document_title=doc.title or doc.original_filename,
                    page_number=chunk.page_number,
                    page_end=chunk.page_end,
                    section_title=chunk.section_title,
                    text=chunk.text,
                    page_segments=list(chunk.page_segments or []),
                    sparse_score=score,
                    retrieval_sources=["sparse"],
                )
            )
        return results
