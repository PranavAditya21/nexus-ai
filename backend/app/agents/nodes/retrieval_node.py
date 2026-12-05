"""Hybrid Retrieval node: executes workspace-isolated dense + BM25 + RRF search."""

import time
from typing import Any, Dict, List

from app.agents.state import AgentState
from app.retrieval.hybrid_search import HybridRetriever, reciprocal_rank_fusion
from app.retrieval.models import RetrievedChunk


def make_retrieval_node(retriever: HybridRetriever, rrf_k: int = 60):
    """Create the Hybrid Retrieval LangGraph node."""

    def retrieval_node(state: AgentState) -> Dict[str, Any]:
        workspace_id = state["workspace_id"]
        document_ids = state.get("document_ids")
        retry_count = int(state.get("retry_count", 0))
        base_top_k = int(state.get("top_k", 15))
        # Widen candidate pool on retry
        effective_top_k = base_top_k + (retry_count * 10)

        queries = list(dict.fromkeys(state.get("subqueries") or [state.get("rewritten_question") or state["original_question"]]))
        meta = dict(state.get("execution_metadata") or {})

        t0 = time.perf_counter()
        all_dense: List[RetrievedChunk] = []
        all_sparse: List[RetrievedChunk] = []
        fused_per_query: List[List[RetrievedChunk]] = []

        for q in queries[:3]:
            dense_res, sparse_res, fused_res = retriever.retrieve(
                query=q,
                workspace_id=workspace_id,
                mode="hybrid",
                dense_top_k=effective_top_k,
                sparse_top_k=effective_top_k,
                rrf_k=rrf_k,
                document_ids=document_ids,
            )
            all_dense.extend(dense_res)
            all_sparse.extend(sparse_res)
            fused_per_query.append(fused_res)

        if len(fused_per_query) == 1:
            merged_candidates = fused_per_query[0]
        else:
            # Fuse results across subqueries while preserving deduplication
            merged_by_id: Dict[str, RetrievedChunk] = {}
            for q_list in fused_per_query:
                for rank, item in enumerate(q_list, start=1):
                    contrib = 1.0 / (rrf_k + rank)
                    existing = merged_by_id.get(item.chunk_id)
                    if existing is None:
                        item_copy = reciprocal_rank_fusion([item], [], rrf_k=rrf_k)[0]
                        item_copy.rrf_score = contrib
                        item_copy.dense_score = item.dense_score
                        item_copy.sparse_score = item.sparse_score
                        item_copy.retrieval_sources = list(item.retrieval_sources)
                        merged_by_id[item.chunk_id] = item_copy
                    else:
                        existing.rrf_score += contrib
                        for src in item.retrieval_sources:
                            if src not in existing.retrieval_sources:
                                existing.retrieval_sources.append(src)
            merged_candidates = sorted(merged_by_id.values(), key=lambda c: c.rrf_score, reverse=True)

        retrieval_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        meta["retrieval_latency_ms"] = retrieval_ms
        meta["dense_count"] = len(all_dense)
        meta["sparse_count"] = len(all_sparse)
        meta["retrieved_count"] = len(merged_candidates)

        return {
            "retrieved_chunks": merged_candidates,
            "execution_metadata": meta,
        }

    return retrieval_node
