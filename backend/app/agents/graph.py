"""LangGraph stateful Agentic RAG workflow definition."""

from typing import Any, Dict, Optional

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agents.llm import LLMProvider, get_llm_provider
from app.agents.nodes.citation_verifier import make_citation_verifier_node
from app.agents.nodes.generation_node import make_generation_node, unsupported_response_node
from app.agents.nodes.query_analyzer import make_query_analyzer_node
from app.agents.nodes.query_rewriter import make_query_rewriter_node
from app.agents.nodes.relevance_grader import make_relevance_grader_node
from app.agents.nodes.reranking_node import make_reranking_node
from app.agents.nodes.retrieval_node import make_retrieval_node
from app.agents.state import AgentState
from app.config import get_settings
from app.ingestion.embeddings import EmbeddingProvider
from app.ingestion.vector_store import QdrantVectorStore
from app.retrieval.hybrid_search import HybridRetriever
from app.retrieval.reranker import RerankerProvider, get_reranker_provider


def route_after_grading(state: AgentState) -> str:
    """Conditional routing edge based on evidence sufficiency grading."""
    status = state.get("evidence_status", "insufficient")
    if status == "weak":
        return "retry"
    if status == "insufficient":
        return "unsupported"
    return "generate"


def final_response_node(state: AgentState) -> Dict[str, Any]:
    """Assemble final response metadata without exposing hidden reasoning."""
    meta = dict(state.get("execution_metadata") or {})
    evidence = state.get("evidence") or []
    supporting_docs = list(
        dict.fromkeys(c.original_filename for c in evidence if c.original_filename)
    )
    meta["supporting_documents"] = supporting_docs
    meta["retry_count"] = int(state.get("retry_count", 0))
    return {"execution_metadata": meta}


def build_evidence_gathering_graph(
    db: Session,
    llm: Optional[LLMProvider] = None,
    embedder: Optional[EmbeddingProvider] = None,
    vector_store: Optional[QdrantVectorStore] = None,
    reranker: Optional[RerankerProvider] = None,
):
    """Compile the pre-generation evidence gathering & grading subgraph (for SSE streaming)."""
    settings = get_settings()
    llm_client = llm or get_llm_provider()
    reranker_client = reranker or get_reranker_provider()
    retriever = HybridRetriever(db=db, vector_store=vector_store, embedder=embedder)

    builder = StateGraph(AgentState)
    builder.add_node("query_analyzer", make_query_analyzer_node(llm_client))
    builder.add_node("query_rewriter", make_query_rewriter_node(llm_client))
    builder.add_node("hybrid_retrieval", make_retrieval_node(retriever, rrf_k=settings.rrf_k))
    builder.add_node("reranker", make_reranking_node(reranker_client))
    builder.add_node(
        "relevance_grader",
        make_relevance_grader_node(llm_client, min_evidence_score=settings.min_evidence_score),
    )

    builder.add_edge(START, "query_analyzer")
    builder.add_edge("query_analyzer", "query_rewriter")
    builder.add_edge("query_rewriter", "hybrid_retrieval")
    builder.add_edge("hybrid_retrieval", "reranker")
    builder.add_edge("reranker", "relevance_grader")
    builder.add_conditional_edges(
        "relevance_grader",
        route_after_grading,
        {
            "retry": "query_rewriter",
            "unsupported": END,
            "generate": END,
        },
    )
    return builder.compile()


def build_research_graph(
    db: Session,
    llm: Optional[LLMProvider] = None,
    embedder: Optional[EmbeddingProvider] = None,
    vector_store: Optional[QdrantVectorStore] = None,
    reranker: Optional[RerankerProvider] = None,
):
    """Compile and return the stateful LangGraph Agentic RAG workflow."""
    settings = get_settings()
    llm_client = llm or get_llm_provider()
    reranker_client = reranker or get_reranker_provider()
    retriever = HybridRetriever(db=db, vector_store=vector_store, embedder=embedder)

    builder = StateGraph(AgentState)

    builder.add_node("query_analyzer", make_query_analyzer_node(llm_client))
    builder.add_node("query_rewriter", make_query_rewriter_node(llm_client))
    builder.add_node("hybrid_retrieval", make_retrieval_node(retriever, rrf_k=settings.rrf_k))
    builder.add_node("reranker", make_reranking_node(reranker_client))
    builder.add_node(
        "relevance_grader",
        make_relevance_grader_node(llm_client, min_evidence_score=settings.min_evidence_score),
    )
    builder.add_node("answer_generator", make_generation_node(llm_client))
    builder.add_node("citation_verifier", make_citation_verifier_node(db))
    builder.add_node("unsupported_response", unsupported_response_node)
    builder.add_node("final_response", final_response_node)

    builder.add_edge(START, "query_analyzer")
    builder.add_edge("query_analyzer", "query_rewriter")
    builder.add_edge("query_rewriter", "hybrid_retrieval")
    builder.add_edge("hybrid_retrieval", "reranker")
    builder.add_edge("reranker", "relevance_grader")

    builder.add_conditional_edges(
        "relevance_grader",
        route_after_grading,
        {
            "retry": "query_rewriter",
            "unsupported": "unsupported_response",
            "generate": "answer_generator",
        },
    )

    builder.add_edge("answer_generator", "citation_verifier")
    builder.add_edge("citation_verifier", "final_response")
    builder.add_edge("unsupported_response", "final_response")
    builder.add_edge("final_response", END)

    return builder.compile()
