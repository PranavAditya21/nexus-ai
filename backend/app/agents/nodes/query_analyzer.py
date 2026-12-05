"""Query Analyzer node: classifies intent, multi-doc need, entities, and history dependency."""

import re
from typing import Any, Dict

from app.agents.llm import LLMProvider
from app.agents.prompts.templates import QUERY_ANALYZER_SYSTEM_PROMPT
from app.agents.state import AgentState
from app.retrieval.contextual_retrieval import extract_technical_identifiers


def make_query_analyzer_node(llm: LLMProvider):
    """Create the Query Analyzer LangGraph node."""

    def query_analyzer_node(state: AgentState) -> Dict[str, Any]:
        question = state["original_question"].strip()
        research_mode = state.get("research_mode", "standard")
        meta = dict(state.get("execution_metadata") or {})

        extracted_entities = extract_technical_identifiers(question)
        intent = "comparison" if research_mode == "comparison" else "factual"
        requires_multi_doc = research_mode == "comparison"
        depends_on_history = bool(
            re.search(r"\b(it|its|they|them|this|that|previous|former|latter)\b", question.lower())
        )

        try:
            parsed = llm.generate_json(
                system_prompt=QUERY_ANALYZER_SYSTEM_PROMPT,
                user_prompt=f"Question: {question}",
            )
            intent = str(parsed.get("query_intent") or intent)
            if research_mode == "comparison":
                intent = "comparison"
            requires_multi_doc = bool(parsed.get("requires_multi_doc", requires_multi_doc))
            depends_on_history = bool(parsed.get("depends_on_history", depends_on_history))
            llm_entities = parsed.get("technical_entities") or []
            for ent in llm_entities:
                s_ent = str(ent).strip()
                if s_ent and s_ent not in extracted_entities:
                    extracted_entities.append(s_ent)
        except Exception:
            # Deterministic fallback keeps the graph resilient
            if any(k in question.lower() for k in ("compare", "difference", "versus", "vs")):
                intent = "comparison"
                requires_multi_doc = True

        meta["query_intent"] = intent
        meta["requires_multi_doc"] = requires_multi_doc
        meta["technical_entities"] = extracted_entities
        return {
            "query_intent": intent,
            "requires_multi_doc": requires_multi_doc,
            "technical_entities": extracted_entities,
            "depends_on_history": depends_on_history,
            "execution_metadata": meta,
        }

    return query_analyzer_node
