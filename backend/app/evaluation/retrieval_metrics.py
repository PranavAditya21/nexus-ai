"""Standard information retrieval metrics: Recall@K, Precision@K, MRR, and NDCG@K."""

import math
from typing import Iterable, List, Sequence, Set, Tuple

from app.evaluation.datasets import ExpectedSource
from app.retrieval.models import RetrievedChunk

SourceKey = Tuple[str, int]


def chunk_matches_expected(chunk: RetrievedChunk, expected: ExpectedSource) -> bool:
    """Return True if the chunk comes from the expected document and covers expected page."""
    if chunk.original_filename != expected.filename:
        return False
    return chunk.page_number <= expected.page_number <= chunk.page_end


def evaluate_retrieval_hits(
    retrieved: Sequence[RetrievedChunk],
    expected_sources: Sequence[ExpectedSource],
    k: int = 5,
) -> List[int]:
    """Produce binary relevance vector of length <= k (deduplicating repeated source hits)."""
    hits: List[int] = []
    matched_expected: Set[SourceKey] = set()

    for chunk in retrieved[:k]:
        is_rel = 0
        for exp in expected_sources:
            key = (exp.filename, exp.page_number)
            if chunk_matches_expected(chunk, exp) and key not in matched_expected:
                is_rel = 1
                matched_expected.add(key)
                break
        hits.append(is_rel)
    return hits


def recall_at_k(hits: Sequence[int], total_relevant: int) -> float:
    if total_relevant <= 0:
        return 1.0 if sum(hits) == 0 else 0.0
    return min(1.0, sum(hits) / total_relevant)


def precision_at_k(hits: Sequence[int], k: int) -> float:
    if k <= 0:
        return 0.0
    return sum(hits[:k]) / k


def mean_reciprocal_rank(hits: Sequence[int]) -> float:
    for idx, rel in enumerate(hits, start=1):
        if rel > 0:
            return 1.0 / idx
    return 0.0


def ndcg_at_k(hits: Sequence[int], total_relevant: int, k: int) -> float:
    if total_relevant <= 0 or k <= 0:
        return 0.0
    dcg = sum(rel / math.log2(idx + 1) for idx, rel in enumerate(hits[:k], start=1))
    ideal_count = min(total_relevant, k)
    idcg = sum(1.0 / math.log2(idx + 1) for idx in range(1, ideal_count + 1))
    return dcg / idcg if idcg > 0 else 0.0


def aggregate_retrieval_metrics(per_query: Iterable[dict]) -> dict:
    """Compute macro averages across supported queries."""
    rows = list(per_query)
    if not rows:
        return {
            "recall_at_k": 0.0,
            "precision_at_k": 0.0,
            "mrr": 0.0,
            "ndcg_at_k": 0.0,
            "context_precision": 0.0,
            "context_recall": 0.0,
        }
    n = len(rows)
    return {
        "recall_at_k": round(sum(r["recall_at_k"] for r in rows) / n, 4),
        "precision_at_k": round(sum(r["precision_at_k"] for r in rows) / n, 4),
        "mrr": round(sum(r["mrr"] for r in rows) / n, 4),
        "ndcg_at_k": round(sum(r["ndcg_at_k"] for r in rows) / n, 4),
        "context_precision": round(sum(r["context_precision"] for r in rows) / n, 4),
        "context_recall": round(sum(r["context_recall"] for r in rows) / n, 4),
    }
