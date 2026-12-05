"""Query Rewriter node: resolves history coreferences, preserves entities, and handles retries."""

from typing import Any, Dict, List

from app.agents.llm import LLMProvider
from app.agents.prompts.templates import QUERY_REWRITER_SYSTEM_PROMPT
from app.agents.state import AgentState
from app.retrieval.contextual_retrieval import build_contextual_query


def make_query_rewriter_node(llm: LLMProvider):
    """Create the Query Rewriter LangGraph node."""

    def query_rewriter_node(state: AgentState) -> Dict[str, Any]:
        original = state["original_question"].strip()
        history = state.get("conversation_context") or []
        entities = state.get("technical_entities") or []
        retry_count = int(state.get("retry_count", 0))
        meta = dict(state.get("execution_metadata") or {})

        recent_turns = [
            f"{t.get('role', 'user')}: {t.get('content', '').strip()[:200]}"
            for t in history[-4:]
            if t.get("content", "").strip()
        ]
        history_text = "\n".join(recent_turns) if recent_turns else "None"

        rewritten = build_contextual_query(original, history)
        subqueries: List[str] = [rewritten]

        try:
            prompt = (
                f"Recent History:\n{history_text}\n"
                f"Original Question: {original}\n"
                f"Preserved Technical Terms: {', '.join(entities) if entities else 'None'}\n"
                f"Retry Attempt: {retry_count}"
            )
            parsed = llm.generate_json(
                system_prompt=QUERY_REWRITER_SYSTEM_PROMPT,
                user_prompt=prompt,
            )
            candidate = str(parsed.get("rewritten_question") or "").strip()
            if candidate:
                rewritten = candidate
            raw_subs = parsed.get("subqueries") or []
            clean_subs = [str(s).strip() for s in raw_subs if str(s).strip()][:3]
            if clean_subs:
                subqueries = clean_subs
        except Exception:
            pass

        # Ensure preserved exact technical identifiers are never dropped during rewriting
        missing_entities = [e for e in entities if e.lower() not in rewritten.lower()]
        if missing_entities:
            rewritten = f"{rewritten} {' '.join(missing_entities)}".strip()

        if retry_count > 0:
            # Broaden on retry by including both original and rewritten variants
            if original not in subqueries:
                subqueries.append(original)

        meta["rewritten_question"] = rewritten
        meta["subqueries"] = subqueries
        return {
            "rewritten_question": rewritten,
            "subqueries": subqueries,
            "execution_metadata": meta,
        }

    return query_rewriter_node
