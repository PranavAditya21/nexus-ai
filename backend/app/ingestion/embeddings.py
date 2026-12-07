"""Provider-independent embedding pipeline with batching, caching, and retry logic."""

import hashlib
import math
import time
from collections import OrderedDict
from typing import Dict, List, Protocol, Tuple

import httpx

from app.config import get_settings
from app.core.exceptions import ValidationError
from app.core.logging import get_logger

logger = get_logger(__name__)


def _l2_normalize(vec: List[float]) -> List[float]:
    """L2-normalize an embedding vector for cosine similarity."""
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class EmbeddingProvider(Protocol):
    """Interface for document and query embedding providers."""

    model_name: str
    dimension: int

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """Embed a batch of document chunk texts."""
        ...

    def embed_query(self, query: str) -> List[float]:
        """Embed a single search query."""
        ...


class _LRUEmbeddingCache:
    """Bounded in-memory cache keyed by (model_name, sha256(text))."""

    def __init__(self, max_items: int = 2048) -> None:
        self.max_items = max_items
        self._store: OrderedDict[str, List[float]] = OrderedDict()

    def _make_key(self, model_name: str, text: str) -> str:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return f"{model_name}:{digest}"

    def get(self, model_name: str, text: str) -> List[float] | None:
        key = self._make_key(model_name, text)
        vec = self._store.get(key)
        if vec is not None:
            self._store.move_to_end(key)
        return vec

    def put(self, model_name: str, text: str, vector: List[float]) -> None:
        key = self._make_key(model_name, text)
        self._store[key] = vector
        self._store.move_to_end(key)
        if len(self._store) > self.max_items:
            self._store.popitem(last=False)


_MODEL_REGISTRY: Dict[Tuple[str, str], object] = {}
_SHARED_CACHE = _LRUEmbeddingCache()


class SentenceTransformerEmbedder:
    """CPU/GPU-configurable SentenceTransformer embedder with caching and retries."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        device: str = "cpu",
        batch_size: int = 16,
        max_retries: int = 2,
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self.max_retries = max_retries
        self._model = self._load_model(model_name, device)
        dim_fn = getattr(self._model, "get_embedding_dimension", None) or getattr(
            self._model, "get_sentence_embedding_dimension"
        )
        self.dimension = int(dim_fn())

    @staticmethod
    def _load_model(model_name: str, device: str) -> object:
        key = (model_name, device)
        if key not in _MODEL_REGISTRY:
            from sentence_transformers import SentenceTransformer

            logger.info(
                "Loading embedding model",
                extra={"extra_data": {"model": model_name, "device": device}},
            )
            _MODEL_REGISTRY[key] = SentenceTransformer(model_name, device=device)
        return _MODEL_REGISTRY[key]

    def _encode_with_retry(self, texts: List[str]) -> List[List[float]]:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                vectors = self._model.encode(
                    texts,
                    batch_size=self.batch_size,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
                return [vec.tolist() for vec in vectors]
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(0.5 * (attempt + 1))
        raise RuntimeError(f"Embedding failed after {self.max_retries + 1} attempts: {last_exc}")

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        results: List[List[float] | None] = [None] * len(texts)
        missing_indices: List[int] = []
        missing_texts: List[str] = []

        for idx, text in enumerate(texts):
            cached = _SHARED_CACHE.get(self.model_name, text)
            if cached is not None:
                results[idx] = cached
            else:
                missing_indices.append(idx)
                missing_texts.append(text)

        if missing_texts:
            encoded = self._encode_with_retry(missing_texts)
            for idx, text, vec in zip(missing_indices, missing_texts, encoded):
                _SHARED_CACHE.put(self.model_name, text, vec)
                results[idx] = vec

        return [vec for vec in results if vec is not None]

    def embed_query(self, query: str) -> List[float]:
        # BGE v1.5 retrieval models recommend a short query instruction prefix
        formatted = query
        if "bge-" in self.model_name.lower() and "reranker" not in self.model_name.lower():
            formatted = f"Represent this sentence for searching relevant passages: {query}"
        return self._encode_with_retry([formatted])[0]


class DeterministicTestEmbedder:
    """Fast deterministic n-gram projection embedder for offline unit tests."""

    def __init__(self, model_name: str = "deterministic-test-embedder", dimension: int = 384) -> None:
        self.model_name = model_name
        self.dimension = dimension

    def _embed_one(self, text: str) -> List[float]:
        vec = [0.0] * self.dimension
        tokens = [t.strip(".,:;!?()[]{}\"'").lower() for t in text.split() if t.strip()]
        if not tokens:
            vec[0] = 1.0
            return vec
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[bucket] += sign
        return _l2_normalize(vec)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._embed_one(t) for t in texts]

    def embed_query(self, query: str) -> List[float]:
        return self._embed_one(query)


class HuggingFaceApiEmbedder:
    """Zero-PyTorch remote embedding client using Hugging Face Inference Router."""

    def __init__(
        self,
        api_token: str,
        model_name: str = "BAAI/bge-small-en-v1.5",
        dimension: int = 384,
        batch_size: int = 16,
        timeout_seconds: int = 30,
    ) -> None:
        if not api_token:
            raise ValidationError(
                "HF_API_TOKEN is required when EMBEDDING_PROVIDER=huggingface_api."
            )
        self.api_token = api_token
        self.model_name = model_name
        self.dimension = dimension
        self.batch_size = batch_size
        self.timeout_seconds = timeout_seconds
        self.endpoint = (
            f"https://router.huggingface.co/hf-inference/models/{model_name}/pipeline/feature-extraction"
        )

    def _request_embeddings(self, texts: List[str]) -> List[List[float]]:
        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }
        payload = {"inputs": texts if len(texts) > 1 else texts[0]}
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(self.endpoint, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                # Normalize single vs batch response shapes
                raw_vectors = [data] if len(texts) == 1 and data and isinstance(data[0], (int, float)) else data
                vectors = [_l2_normalize([float(x) for x in v]) for v in raw_vectors]
                if vectors:
                    self.dimension = len(vectors[0])
                return vectors
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(0.8 * (attempt + 1))
        raise RuntimeError(f"Hugging Face embedding API failed: {last_exc}")

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        all_vectors: List[List[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            all_vectors.extend(self._request_embeddings(batch))
        return all_vectors

    def embed_query(self, query: str) -> List[float]:
        formatted = query
        if "bge-" in self.model_name.lower() and "reranker" not in self.model_name.lower():
            formatted = f"Represent this sentence for searching relevant passages: {query}"
        return self._request_embeddings([formatted])[0]


class GeminiApiEmbedder:
    """Zero-PyTorch remote embedding client using Google Gemini Embedding API."""

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-embedding-001",
        dimension: int = 384,
        batch_size: int = 16,
        timeout_seconds: int = 30,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValidationError(
                "GEMINI_API_KEY is required when EMBEDDING_PROVIDER=gemini_api."
            )
        cleaned_model = model_name.strip()
        if cleaned_model.startswith("models/"):
            cleaned_model = cleaned_model[len("models/") :]
        if not cleaned_model or "/" in cleaned_model:
            logger.warning(
                "Unsupported Gemini embedding model '%s'; falling back to gemini-embedding-001",
                model_name,
            )
            cleaned_model = "gemini-embedding-001"

        self.api_key = api_key.strip()
        self.model_name = cleaned_model
        self.dimension = max(1, int(dimension))
        # Gemini batchEmbedContents caps each request at 100 items
        self.batch_size = min(max(1, int(batch_size)), 100)
        self.timeout_seconds = timeout_seconds
        self.endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:batchEmbedContents"
        )

    def _request_embeddings(self, texts: List[str], task_type: str) -> List[List[float]]:
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "requests": [
                {
                    "model": f"models/{self.model_name}",
                    "content": {"parts": [{"text": text}]},
                    "taskType": task_type,
                    "outputDimensionality": self.dimension,
                }
                for text in texts
            ]
        }
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(self.endpoint, headers=headers, json=payload)
                if resp.status_code in (400, 401, 403, 404):
                    raise RuntimeError(
                        f"Gemini embedding API rejected request ({resp.status_code}): {resp.text[:300]}"
                    )
                resp.raise_for_status()
                data = resp.json()
                raw_items = data.get("embeddings", [])
                if len(raw_items) != len(texts):
                    raise RuntimeError(
                        f"Gemini embedding API returned {len(raw_items)} vectors for {len(texts)} inputs"
                    )
                vectors = [_l2_normalize([float(x) for x in item["values"]]) for item in raw_items]
                if vectors:
                    self.dimension = len(vectors[0])
                return vectors
            except RuntimeError as exc:
                # Fail fast on non-retryable 4xx / shape errors
                if "rejected request" in str(exc) or "returned" in str(exc):
                    raise
                last_exc = exc
            except Exception as exc:
                last_exc = exc
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
        raise RuntimeError(f"Gemini embedding API failed: {last_exc}")

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        cache_model = f"gemini:{self.model_name}:doc:{self.dimension}"
        results: List[List[float] | None] = [None] * len(texts)
        missing_indices: List[int] = []
        missing_texts: List[str] = []

        for idx, text in enumerate(texts):
            cached = _SHARED_CACHE.get(cache_model, text)
            if cached is not None:
                results[idx] = cached
            else:
                missing_indices.append(idx)
                missing_texts.append(text)

        for start in range(0, len(missing_texts), self.batch_size):
            batch_idx = missing_indices[start : start + self.batch_size]
            batch_txt = missing_texts[start : start + self.batch_size]
            encoded = self._request_embeddings(batch_txt, task_type="RETRIEVAL_DOCUMENT")
            for idx, text, vec in zip(batch_idx, batch_txt, encoded):
                _SHARED_CACHE.put(cache_model, text, vec)
                results[idx] = vec

        return [vec for vec in results if vec is not None]

    def embed_query(self, query: str) -> List[float]:
        return self._request_embeddings([query], task_type="RETRIEVAL_QUERY")[0]


def get_embedding_provider() -> EmbeddingProvider:
    """Construct the configured embedding provider from settings."""
    settings = get_settings()
    provider = settings.embedding_provider.strip().lower()
    if provider == "gemini_api":
        return GeminiApiEmbedder(
            api_key=settings.gemini_api_key,
            model_name=settings.embedding_model,
            dimension=settings.embedding_dimension,
            batch_size=settings.embedding_batch_size,
        )
    if provider == "huggingface_api":
        return HuggingFaceApiEmbedder(
            api_token=settings.hf_api_token,
            model_name=settings.embedding_model,
            batch_size=settings.embedding_batch_size,
        )
    return SentenceTransformerEmbedder(
        model_name=settings.embedding_model,
        device=settings.embedding_device,
        batch_size=settings.embedding_batch_size,
    )
