"""Optional LLM-as-Judge faithfulness/relevance evaluator compatible with RAGAS dimensions."""

from typing import Any, Dict, Sequence

from app.agents.llm import LLMProvider


def evaluate_with_llm_judge(
    llm: LLMProvider,
    question: str,
    answer: str,
    contexts: Sequence[str],
) -> Dict[str, Any]:
    """Score faithfulness and answer_relevance on [0, 1] using configured LLMProvider.

    Falls back gracefully if mock provider or judge call fails.
    """
    if llm.provider_name == "mock":
        return {"judge_mode": "deterministic_lexical", "llm_faithfulness": None}

    system_prompt = (
        "You are an impartial RAG evaluation judge. Return ONLY JSON with keys "
        "'faithfulness' (float 0..1) and 'answer_relevance' (float 0..1)."
    )
    user_prompt = (
        f"Question: {question}\n\n"
        f"Contexts:\n" + "\n---\n".join(contexts[:5]) + "\n\n"
        f"Answer: {answer}"
    )
    try:
        res = llm.generate_json(system_prompt=system_prompt, user_prompt=user_prompt)
        return {
            "judge_mode": llm.model_name,
            "llm_faithfulness": float(res.get("faithfulness", 0.0)),
            "llm_answer_relevance": float(res.get("answer_relevance", 0.0)),
        }
    except Exception as exc:
        return {"judge_mode": "error", "error": str(exc)}
