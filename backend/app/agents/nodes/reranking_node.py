"""Reranker node: cross-encoder scoring and evidence selection."""

import time
from typing import Any, Dict

from app.agents.state import AgentState
from app.retrieval.evidence_filter import filter_evidence
from app.retrieval.reranker import RerankerProvider


def make_reranking_node(reranker: RerankerProvider):
    """Create the Reranker LangGraph node."""

    def reranking_node(state: AgentState) -> Dict[str, Any]:
        candidates = state.get("retrieved_chunks") or []
        query = state.get("rewritten_question") or state["original_question"]
        rerank_top_k = int(state.get("rerank_top_k", 6))
        meta = dict(state.get("execution_metadata") or {})

        if not candidates:
            meta["rerank_latency_ms"] = 0.0
            meta["reranked_count"] = 0
            return {"reranked_chunks": [], "evidence": [], "execution_metadata": meta}

        t0 = time.perf_counter()
        reranked = reranker.rerank(query=query, candidates=candidates, top_k=rerank_top_k)
        rerank_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        evidence = filter_evidence(reranked, min_rerank_score=0.0, max_chunks=rerank_top_k)

        meta["rerank_latency_ms"] = rerank_ms
        meta["reranked_count"] = len(evidence)
        return {
            "reranked_chunks": reranked,
            "evidence": evidence,
            "execution_metadata": meta,
        }

    return reranking_node
