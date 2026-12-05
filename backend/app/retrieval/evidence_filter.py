"""Post-rerank evidence filtering and deduplication."""

from typing import List, Set

from app.retrieval.models import RetrievedChunk


def filter_evidence(
    candidates: List[RetrievedChunk],
    min_rerank_score: float = 0.0,
    max_chunks: int = 6,
) -> List[RetrievedChunk]:
    """Filter weak candidates by threshold and deduplicate identical chunk IDs."""
    selected: List[RetrievedChunk] = []
    seen_ids: Set[str] = set()

    for chunk in candidates:
        if chunk.chunk_id in seen_ids:
            continue
        if chunk.rerank_score is not None and chunk.rerank_score < min_rerank_score:
            continue
        seen_ids.add(chunk.chunk_id)
        selected.append(chunk)
        if len(selected) >= max_chunks:
            break

    return selected
