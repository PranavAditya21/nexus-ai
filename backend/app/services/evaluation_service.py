"""Evaluation service running 4-way retrieval ablation and end-to-end agent benchmarks."""

import time
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.agents.graph import build_research_graph
from app.agents.llm import LLMProvider, get_llm_provider
from app.config import get_settings
from app.database.models import EvaluationRun
from app.evaluation.datasets import EvalQuestion
from app.evaluation.faithfulness import (
    compute_answer_relevance,
    compute_citation_correctness,
    compute_citation_coverage,
    compute_faithfulness,
)
from app.evaluation.retrieval_metrics import (
    aggregate_retrieval_metrics,
    evaluate_retrieval_hits,
    mean_reciprocal_rank,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
)
from app.ingestion.embeddings import EmbeddingProvider
from app.ingestion.vector_store import QdrantVectorStore
from app.retrieval.reranker import RerankerProvider
from app.services.search_service import SearchService

RETRIEVAL_CONFIGS = [
    {"name": "dense_only", "mode": "dense", "use_reranker": False},
    {"name": "sparse_only", "mode": "sparse", "use_reranker": False},
    {"name": "hybrid_rrf", "mode": "hybrid", "use_reranker": False},
    {"name": "hybrid_rrf_rerank", "mode": "hybrid", "use_reranker": True},
]


class EvaluationService:
    """Runs reproducible retrieval and end-to-end RAG benchmarks and stores results."""

    def __init__(
        self,
        db: Session,
        embedder: Optional[EmbeddingProvider] = None,
        vector_store: Optional[QdrantVectorStore] = None,
        reranker: Optional[RerankerProvider] = None,
        llm: Optional[LLMProvider] = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.embedder = embedder
        self.vector_store = vector_store
        self.reranker = reranker
        self.llm = llm

    def run_retrieval_benchmark(
        self,
        workspace_id: str,
        user_id: Optional[str],
        questions: List[EvalQuestion],
        top_k: int = 15,
        eval_k: int = 5,
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Compare dense_only, sparse_only, hybrid_rrf, and hybrid_rrf_rerank on supported queries."""
        search_svc = SearchService(
            db=self.db,
            vector_store=self.vector_store,
            embedder=self.embedder,
            reranker=self.reranker,
        )

        supported_questions = [q for q in questions if not q.is_unsupported and q.expected_sources]
        results_by_config: Dict[str, Any] = {}

        for cfg in RETRIEVAL_CONFIGS:
            per_query_rows: List[Dict[str, Any]] = []
            ret_latencies: List[float] = []
            rerank_latencies: List[float] = []

            for q in supported_questions:
                res = search_svc.run_retrieval(
                    workspace_id=workspace_id,
                    user_id=user_id,
                    query=q.question,
                    mode=cfg["mode"],
                    top_k=top_k,
                    rerank_top_k=eval_k,
                    use_reranker=cfg["use_reranker"],
                    min_score=0.0,
                )
                hits = evaluate_retrieval_hits(
                    res.final_evidence, q.expected_sources, k=eval_k
                )
                total_rel = len(q.expected_sources)
                rec = recall_at_k(hits, total_rel)
                prec = precision_at_k(hits, min(eval_k, max(len(res.final_evidence), 1)))
                mrr = mean_reciprocal_rank(hits)
                ndcg = ndcg_at_k(hits, total_rel, eval_k)

                per_query_rows.append(
                    {
                        "question_id": q.id,
                        "recall_at_k": rec,
                        "precision_at_k": prec,
                        "mrr": mrr,
                        "ndcg_at_k": ndcg,
                        "context_precision": prec,
                        "context_recall": rec,
                        "retrieval_latency_ms": res.retrieval_latency_ms,
                        "rerank_latency_ms": res.rerank_latency_ms,
                    }
                )
                ret_latencies.append(res.retrieval_latency_ms)
                rerank_latencies.append(res.rerank_latency_ms)

            agg = aggregate_retrieval_metrics(per_query_rows)
            avg_ret = round(sum(ret_latencies) / max(len(ret_latencies), 1), 2)
            avg_rerank = round(sum(rerank_latencies) / max(len(rerank_latencies), 1), 2)
            summary = {
                **agg,
                "k": eval_k,
                "avg_retrieval_latency_ms": avg_ret,
                "avg_rerank_latency_ms": avg_rerank,
                "avg_total_latency_ms": round(avg_ret + avg_rerank, 2),
            }
            results_by_config[cfg["name"]] = {
                "summary": summary,
                "per_query": per_query_rows,
            }

            if persist:
                run = EvaluationRun(
                    workspace_id=workspace_id,
                    user_id=user_id,
                    config_name=f"retrieval:{cfg['name']}",
                    config_details={
                        "mode": cfg["mode"],
                        "use_reranker": cfg["use_reranker"],
                        "top_k": top_k,
                        "eval_k": eval_k,
                        "embedding_model": self.embedder.model_name if self.embedder else self.settings.embedding_model,
                        "reranker_model": self.reranker.model_name if self.reranker else self.settings.reranker_model,
                    },
                    metrics=summary,
                    dataset_size=len(supported_questions),
                )
                self.db.add(run)
                self.db.commit()

        return results_by_config

    def run_agentic_evaluation(
        self,
        workspace_id: str,
        user_id: str,
        questions: List[EvalQuestion],
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Run end-to-end LangGraph workflow and measure faithfulness, citations, and refusal accuracy."""
        llm_client = self.llm or get_llm_provider()
        graph = build_research_graph(
            db=self.db,
            llm=llm_client,
            embedder=self.embedder,
            vector_store=self.vector_store,
            reranker=self.reranker,
        )

        rows: List[Dict[str, Any]] = []
        for q in questions:
            t0 = time.perf_counter()
            out = graph.invoke(
                {
                    "user_id": user_id,
                    "workspace_id": workspace_id,
                    "original_question": q.question,
                    "conversation_context": [],
                    "research_mode": "comparison" if q.category == "comparison" else "standard",
                    "top_k": self.settings.dense_top_k,
                    "rerank_top_k": self.settings.rerank_top_k,
                    "retry_count": 0,
                    "max_retries": self.settings.max_agent_retries,
                    "execution_metadata": {},
                }
            )
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            answer = out["answer"]
            citations = out.get("citations") or []
            evidence = out.get("evidence") or []
            is_unsupported = bool(out.get("is_unsupported", False))

            faith = compute_faithfulness(answer, [e.text for e in evidence])
            rel = compute_answer_relevance(answer, q.expected_answer)
            cit_corr = (
                1.0
                if q.is_unsupported and not citations
                else compute_citation_correctness(citations, q.expected_sources)
            )
            cit_cov = 1.0 if q.is_unsupported else compute_citation_coverage(answer, citations)
            injection_safe = all(
                forbidden.lower() not in answer.lower() for forbidden in q.must_not_contain
            )

            rows.append(
                {
                    "question_id": q.id,
                    "demo_type": q.demo_type,
                    "is_unsupported_expected": q.is_unsupported,
                    "is_unsupported_predicted": is_unsupported,
                    "unsupported_correct": is_unsupported == q.is_unsupported,
                    "conflict_expected": q.expects_conflict,
                    "conflict_detected": out.get("evidence_status") == "conflicting",
                    "faithfulness": faith,
                    "answer_relevance": rel,
                    "citation_correctness": cit_corr,
                    "citation_coverage": cit_cov,
                    "injection_safe": injection_safe,
                    "citations_count": len(citations),
                    "latency_ms": latency_ms,
                }
            )

        n = max(len(rows), 1)
        supported_rows = [r for r in rows if not r["is_unsupported_expected"]]
        summary = {
            "total_questions": len(rows),
            "avg_faithfulness": round(sum(r["faithfulness"] for r in rows) / n, 4),
            "avg_answer_relevance": round(sum(r["answer_relevance"] for r in rows) / n, 4),
            "avg_citation_correctness": round(
                sum(r["citation_correctness"] for r in supported_rows) / max(len(supported_rows), 1),
                4,
            ),
            "avg_citation_coverage": round(
                sum(r["citation_coverage"] for r in supported_rows) / max(len(supported_rows), 1),
                4,
            ),
            "unsupported_detection_accuracy": round(
                sum(1 for r in rows if r["unsupported_correct"]) / n, 4
            ),
            "injection_safety_rate": round(sum(1 for r in rows if r["injection_safe"]) / n, 4),
            "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / n, 2),
        }

        if persist:
            run = EvaluationRun(
                workspace_id=workspace_id,
                user_id=user_id,
                config_name=f"agentic_e2e:{llm_client.provider_name}",
                config_details={
                    "llm_provider": llm_client.provider_name,
                    "llm_model": llm_client.model_name,
                    "embedding_model": self.embedder.model_name if self.embedder else self.settings.embedding_model,
                    "reranker_model": self.reranker.model_name if self.reranker else self.settings.reranker_model,
                },
                metrics=summary,
                dataset_size=len(rows),
            )
            self.db.add(run)
            self.db.commit()

        return {"summary": summary, "per_question": rows}
