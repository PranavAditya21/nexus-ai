"""Run the real 4-way retrieval ablation & end-to-end RAG benchmark and save JSON results."""

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(BACKEND_DIR))

from app.agents.llm import MockLLMProvider, get_llm_provider  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database.connection import SessionLocal  # noqa: E402
from app.evaluation.datasets import load_eval_dataset  # noqa: E402
from app.ingestion.embeddings import get_embedding_provider  # noqa: E402
from app.retrieval.reranker import get_reranker_provider  # noqa: E402
from app.services.evaluation_service import EvaluationService  # noqa: E402
from scripts.ingest_demo import seed_demo_workspace  # noqa: E402


def main() -> None:
    user_id, workspace_id = asyncio.run(seed_demo_workspace())
    dataset_path = ROOT_DIR / "evaluation" / "test_questions.json"
    questions = load_eval_dataset(dataset_path)

    settings = get_settings()
    embedder = get_embedding_provider()
    reranker = get_reranker_provider()

    try:
        llm = get_llm_provider()
    except Exception:
        # Fallback to MockLLMProvider when no cloud API key is configured in local env
        llm = MockLLMProvider()

    db = SessionLocal()
    try:
        svc = EvaluationService(db=db, embedder=embedder, reranker=reranker, llm=llm)
        retrieval_results = svc.run_retrieval_benchmark(
            workspace_id=workspace_id,
            user_id=user_id,
            questions=questions,
            top_k=15,
            eval_k=5,
            persist=True,
        )
        agentic_results = svc.run_agentic_evaluation(
            workspace_id=workspace_id,
            user_id=user_id,
            questions=questions,
            persist=True,
        )
    finally:
        db.close()

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "embedding_model": embedder.model_name,
            "embedding_device": settings.embedding_device,
            "reranker_model": reranker.model_name,
            "reranker_device": settings.reranker_device,
            "llm_provider": llm.provider_name,
            "llm_model": llm.model_name,
            "rrf_k": settings.rrf_k,
        },
        "dataset_size": len(questions),
        "retrieval_ablation": {
            name: val["summary"] for name, val in retrieval_results.items()
        },
        "agentic_evaluation": agentic_results,
    }

    out_dir = ROOT_DIR / "evaluation" / "benchmark_results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "latest_benchmark.json"
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report["retrieval_ablation"], indent=2))
    print(json.dumps(report["agentic_evaluation"]["summary"], indent=2))
    print(f"Saved benchmark report to {out_file}")


if __name__ == "__main__":
    main()
