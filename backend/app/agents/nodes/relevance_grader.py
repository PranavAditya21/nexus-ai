"""Evidence Grader node: evaluates sufficiency, conflicts, and retry/unsupported routing."""

from typing import Any, Dict

from app.agents.llm import LLMProvider
from app.agents.prompts.templates import EVIDENCE_GRADER_SYSTEM_PROMPT, format_evidence_passages
from app.agents.state import AgentState


def make_relevance_grader_node(llm: LLMProvider, min_evidence_score: float = 0.25):
    """Create the Evidence Grader LangGraph node."""

    def relevance_grader_node(state: AgentState) -> Dict[str, Any]:
        question = state["original_question"]
        evidence = state.get("evidence") or []
        retry_count = int(state.get("retry_count", 0))
        max_retries = int(state.get("max_retries", 2))
        meta = dict(state.get("execution_metadata") or {})

        if not evidence:
            meta["evidence_status"] = "insufficient"
            meta["evidence_score"] = 0.0
            return {
                "evidence_score": 0.0,
                "evidence_status": "insufficient",
                "conflict_summary": None,
                "unsupported_reason": "No matching passages were found in the authorized workspace documents.",
                "execution_metadata": meta,
            }

        top_score = max((c.rerank_score if c.rerank_score is not None else 0.0) for c in evidence)
        top_dense = max((c.dense_score if c.dense_score is not None else 0.0) for c in evidence)
        top_sparse = max((c.sparse_score if c.sparse_score is not None else 0.0) for c in evidence)

        # Multi-signal gate: only short-circuit before LLM grading when ALL retrieval signals are weak.
        # Broad summary/author/intro queries can get low MS-MARCO logits despite strong dense/BM25 matches.
        all_signals_weak = (
            top_score < min_evidence_score
            and top_dense < 0.45
            and top_sparse < 2.0
        )
        if all_signals_weak:
            next_status = "weak" if retry_count < max_retries else "insufficient"
            meta["evidence_status"] = next_status
            meta["evidence_score"] = round(top_score, 4)
            return {
                "evidence_score": round(top_score, 4),
                "evidence_status": next_status,
                "retry_count": retry_count + 1 if next_status == "weak" else retry_count,
                "conflict_summary": None,
                "unsupported_reason": (
                    "Retrieved passages scored below the configured evidence relevance threshold."
                    if next_status == "insufficient"
                    else None
                ),
                "execution_metadata": meta,
            }

        # Semantic sufficiency & conflict check via LLM
        passages_block = format_evidence_passages(evidence)
        status = "sufficient"
        conflict_summary = None
        reason = "Evidence appears sufficient."

        try:
            graded = llm.generate_json(
                system_prompt=EVIDENCE_GRADER_SYSTEM_PROMPT,
                user_prompt=f"Question: {question}\n\nRetrieved Evidence:\n{passages_block}",
            )
            raw_status = str(graded.get("status") or "sufficient").lower()
            has_conflict = bool(graded.get("has_conflict", False))
            conflict_summary = str(graded.get("conflict_summary") or "").strip() or None
            reason = str(graded.get("reason") or reason).strip()

            if has_conflict or raw_status == "conflicting":
                status = "conflicting"
            elif raw_status in ("weak", "insufficient"):
                status = "weak" if retry_count < max_retries else "insufficient"
            else:
                status = "sufficient"
        except Exception:
            # If LLM grader fails transiently while rerank score passed threshold, proceed carefully
            status = "sufficient"

        meta["evidence_status"] = status
        meta["evidence_score"] = round(top_score, 4)
        if conflict_summary:
            meta["conflict_summary"] = conflict_summary

        return {
            "evidence_score": round(top_score, 4),
            "evidence_status": status,
            "retry_count": retry_count + 1 if status == "weak" else retry_count,
            "conflict_summary": conflict_summary,
            "unsupported_reason": reason if status == "insufficient" else None,
            "execution_metadata": meta,
        }

    return relevance_grader_node
