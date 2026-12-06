"""Cross-encoder reranking providers for selecting top precision evidence."""

import math
from copy import deepcopy
from typing import Dict, List, Protocol, Tuple

from app.config import get_settings
from app.core.logging import get_logger
from app.retrieval.models import RetrievedChunk
from app.retrieval.sparse_search import tokenize_technical

logger = get_logger(__name__)

_RERANKER_REGISTRY: Dict[Tuple[str, str], object] = {}


class RerankerProvider(Protocol):
    """Interface for candidate passage rerankers."""

    model_name: str

    def rerank(
        self, query: str, candidates: List[RetrievedChunk], top_k: int = 6
    ) -> List[RetrievedChunk]:
        """Score, sort, and return top_k candidates."""
        ...


def _sigmoid(logit: float) -> float:
    clamped = max(-50.0, min(50.0, float(logit)))
    return 1.0 / (1.0 + math.exp(-clamped))


class CrossEncoderReranker:
    """CPU/GPU-configurable cross-encoder reranker (default: BAAI/bge-reranker-base)."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-reranker-base",
        device: str = "cpu",
        batch_size: int = 16,
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self._model = self._load_model(model_name, device)

    @staticmethod
    def _load_model(model_name: str, device: str) -> object:
        key = (model_name, device)
        if key not in _RERANKER_REGISTRY:
            from sentence_transformers import CrossEncoder

            logger.info(
                "Loading cross-encoder reranker",
                extra={"extra_data": {"model": model_name, "device": device}},
            )
            _RERANKER_REGISTRY[key] = CrossEncoder(model_name, device=device)
        return _RERANKER_REGISTRY[key]

    def rerank(
        self, query: str, candidates: List[RetrievedChunk], top_k: int = 6
    ) -> List[RetrievedChunk]:
        if not candidates or top_k <= 0:
            return []

        pairs = [(query, c.text) for c in candidates]
        raw_scores = self._model.predict(pairs, batch_size=self.batch_size, show_progress_bar=False)

        reranked: List[RetrievedChunk] = []
        for candidate, raw in zip(candidates, raw_scores):
            item = deepcopy(candidate)
            item.rerank_score = _sigmoid(float(raw))
            reranked.append(item)

        reranked.sort(key=lambda c: c.rerank_score if c.rerank_score is not None else 0.0, reverse=True)
        return reranked[:top_k]


class LexicalOverlapReranker:
    """Fast deterministic reranker for offline unit tests (no model download needed)."""

    def __init__(self, model_name: str = "lexical-test-reranker") -> None:
        self.model_name = model_name

    def rerank(
        self, query: str, candidates: List[RetrievedChunk], top_k: int = 6
    ) -> List[RetrievedChunk]:
        if not candidates or top_k <= 0:
            return []

        q_tokens = set(tokenize_technical(query))
        reranked: List[RetrievedChunk] = []
        for c in candidates:
            item = deepcopy(c)
            c_tokens = set(tokenize_technical(f"{c.section_title} {c.text}"))
            overlap = len(q_tokens.intersection(c_tokens)) / max(len(q_tokens), 1) if q_tokens else 0.0
            # Blend lexical coverage with normalized RRF signal into [0, 1]
            item.rerank_score = min(1.0, 0.75 * overlap + 0.25 * min(1.0, c.rrf_score * 30.0))
            reranked.append(item)

        reranked.sort(key=lambda c: c.rerank_score if c.rerank_score is not None else 0.0, reverse=True)
        return reranked[:top_k]


def get_reranker_provider() -> RerankerProvider:
    """Construct the configured reranker ('local' CrossEncoder or 'lightweight' for 512MB PaaS)."""
    settings = get_settings()
    if settings.reranker_provider.strip().lower() == "lightweight":
        return LexicalOverlapReranker(model_name="lightweight-lexical-reranker")
    return CrossEncoderReranker(
        model_name=settings.reranker_model,
        device=settings.reranker_device,
    )
