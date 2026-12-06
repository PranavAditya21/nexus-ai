"""Citation Verifier node: validates every inline citation against DB pages and chunk text."""

import re
from typing import Any, Dict, List, Set, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.state import AgentState, VerifiedCitation
from app.database.models import Document, DocumentPage
from app.retrieval.models import RetrievedChunk


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _select_supporting_quote(answer: str, citation_idx: int, chunk: RetrievedChunk) -> str:
    """Pick the sentence in chunk.text most aligned with the claim carrying [citation_idx]."""
    claim_match = re.search(rf"([^.!?\n]*\[{citation_idx}\][^.!?\n]*)", answer)
    claim_text = claim_match.group(1) if claim_match else ""
    claim_words = {
        w for w in re.findall(r"[a-z0-9\-]{3,}", claim_text.lower())
    }

    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+|\n+", chunk.text)
        if s.strip()
    ]
    if not sentences:
        return chunk.text[:280].strip()

    if not claim_words:
        return sentences[0][:320]

    best_sentence = max(
        sentences,
        key=lambda s: len(claim_words.intersection(re.findall(r"[a-z0-9\-]{3,}", s.lower()))),
    )
    return best_sentence[:320]


def verify_answer_citations(
    answer: str,
    evidence: List[RetrievedChunk],
    workspace_id: str,
    db: Session,
) -> Tuple[str, List[VerifiedCitation], float, Dict[str, Any]]:
    """Verify inline [N] citations against actual DB documents, pages, and source text."""
    raw_indices = [int(m) for m in re.findall(r"\[(\d+)\]", answer)]
    stripped_invalid: List[int] = []
    cleaned_answer = answer

    valid_unique_indices: List[int] = []
    seen_idx: Set[int] = set()
    for idx in raw_indices:
        if 1 <= idx <= len(evidence):
            if idx not in seen_idx:
                seen_idx.add(idx)
                valid_unique_indices.append(idx)
        else:
            if idx not in stripped_invalid:
                stripped_invalid.append(idx)
            cleaned_answer = re.sub(rf"\s*\[{idx}\]", "", cleaned_answer)

    # Pre-fetch authorized documents and page texts in one batch per referenced doc
    referenced_chunks = [(idx, evidence[idx - 1]) for idx in valid_unique_indices]
    doc_ids = list({c.document_id for _, c in referenced_chunks})

    valid_docs: Dict[str, Document] = {}
    page_text_map: Dict[Tuple[str, int], str] = {}
    if doc_ids:
        docs = db.scalars(
            select(Document).where(
                Document.id.in_(doc_ids),
                Document.workspace_id == workspace_id,
                Document.status == "completed",
            )
        ).all()
        valid_docs = {d.id: d for d in docs}

        pages = db.scalars(
            select(DocumentPage).where(DocumentPage.document_id.in_(list(valid_docs.keys())))
        ).all()
        for p in pages:
            page_text_map[(p.document_id, p.page_number)] = p.text

    verified_citations: List[VerifiedCitation] = []
    for idx, chunk in referenced_chunks:
        doc = valid_docs.get(chunk.document_id)
        if doc is None:
            # Strip citation pointing to a non-existent or unauthorized document
            cleaned_answer = re.sub(rf"\s*\[{idx}\]", "", cleaned_answer)
            stripped_invalid.append(idx)
            continue

        # Collect stored source text across the chunk's page range
        stored_pages_text = " ".join(
            page_text_map.get((chunk.document_id, pg), "")
            for pg in range(chunk.page_number, chunk.page_end + 1)
        )
        quote = _select_supporting_quote(cleaned_answer, idx, chunk)

        page_exists = any(
            (chunk.document_id, pg) in page_text_map
            for pg in range(chunk.page_number, chunk.page_end + 1)
        )
        quote_matches_source = bool(quote) and (
            _normalize_ws(quote) in _normalize_ws(stored_pages_text)
            or _normalize_ws(quote) in _normalize_ws(chunk.text)
        )
        is_verified = page_exists and quote_matches_source

        # Refine precise page_number if page_segments identify which page holds the quote
        precise_page = chunk.page_number
        if chunk.page_segments:
            norm_quote = _normalize_ws(quote)
            for seg in chunk.page_segments:
                seg_text = str(seg.get("text", ""))
                if norm_quote and norm_quote in _normalize_ws(seg_text):
                    precise_page = int(seg.get("page_number", chunk.page_number))
                    break

        verified_citations.append(
            VerifiedCitation(
                citation_index=idx,
                document_id=chunk.document_id,
                original_filename=doc.original_filename,
                document_title=doc.title or doc.original_filename,
                chunk_id=chunk.chunk_id,
                page_number=precise_page,
                page_end=chunk.page_end,
                section_title=chunk.section_title,
                quoted_text=quote,
                relevance_score=round(
                    chunk.rerank_score if chunk.rerank_score is not None else chunk.rrf_score,
                    4,
                ),
                verified=is_verified,
            )
        )

    # Compute citation coverage & confidence
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+(?!\[\d+\])|\n+", cleaned_answer)
        if len(s.strip()) > 20 and not s.strip().startswith("| ---")
    ]
    cited_sentences = sum(1 for s in sentences if re.search(r"\[\d+\]", s))
    coverage = round(cited_sentences / max(len(sentences), 1), 4) if sentences else 0.0

    verified_count = sum(1 for c in verified_citations if c.verified)
    avg_rel = (
        sum(c.relevance_score for c in verified_citations) / len(verified_citations)
        if verified_citations
        else 0.0
    )
    confidence = round(min(1.0, 0.5 * avg_rel + 0.5 * (verified_count / max(len(verified_citations), 1))), 4) if verified_citations else 0.0

    diag = {
        "citations_total": len(verified_citations),
        "citations_verified": verified_count,
        "stripped_invalid_indices": stripped_invalid,
        "citation_coverage": coverage,
    }
    return cleaned_answer.strip(), verified_citations, confidence, diag


def make_citation_verifier_node(db: Session):
    """Create the Citation Verifier LangGraph node."""

    def citation_verifier_node(state: AgentState) -> Dict[str, Any]:
        if state.get("is_unsupported"):
            return {}

        answer = state.get("answer", "")
        evidence = state.get("evidence") or []
        workspace_id = state["workspace_id"]
        meta = dict(state.get("execution_metadata") or {})

        cleaned_answer, citations, confidence, diag = verify_answer_citations(
            answer=answer,
            evidence=evidence,
            workspace_id=workspace_id,
            db=db,
        )
        meta.update(diag)

        return {
            "answer": cleaned_answer,
            "citations": citations,
            "confidence": confidence,
            "execution_metadata": meta,
        }

    return citation_verifier_node
