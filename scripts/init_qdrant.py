"""Initialize Qdrant collection and payload indexes for NEXUS AI."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.ingestion.embeddings import get_embedding_provider  # noqa: E402
from app.ingestion.vector_store import QdrantVectorStore  # noqa: E402


def main() -> None:
    settings = get_settings()
    embedder = get_embedding_provider()
    store = QdrantVectorStore()
    store.ensure_collection(vector_size=embedder.dimension)
    print(
        f"Initialized Qdrant collection '{store.collection_name}' "
        f"(dimension={embedder.dimension}, mode={'remote' if settings.qdrant_url else 'local-disk'})."
    )


if __name__ == "__main__":
    main()
