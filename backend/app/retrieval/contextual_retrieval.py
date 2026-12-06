"""Query-aware contextual retrieval helpers preserving technical identifiers."""

import re
from typing import Dict, List


def extract_technical_identifiers(query: str) -> List[str]:
    """Extract exact acronyms, versioned model names, and quoted terms to preserve."""
    identifiers: List[str] = []
    # Quoted phrases
    identifiers.extend(re.findall(r'"([^"]+)"', query))
    # Alphanumeric codes / model names / hyphenated IDs (e.g., BGE-small, CVE-2025-1, RRF)
    for token in re.findall(r"\b[A-Za-z0-9]+(?:[._\-/][A-Za-z0-9]+)+\b", query):
        if token not in identifiers:
            identifiers.append(token)
    # Uppercase acronyms >= 2 chars
    for acr in re.findall(r"\b[A-Z]{2,}[0-9]*\b", query):
        if acr not in identifiers:
            identifiers.append(acr)
    return identifiers


def build_contextual_query(
    question: str,
    conversation_history: List[Dict[str, str]] | None = None,
) -> str:
    """Resolve coreferences conservatively from recent conversation turns if needed."""
    cleaned = question.strip()
    if not conversation_history:
        return cleaned

    # Ignore document-deictic phrases like "this paper", "this document", "of this"
    deictic_doc_ref = bool(
        re.search(r"\b(this|the)\s+(paper|document|report|pdf|study|file|article)\b", cleaned.lower())
        or re.search(r"\bof\s+this\b", cleaned.lower())
    )
    if deictic_doc_ref:
        return cleaned

    # Only append minimal topic anchor when pronoun/coreference appears in a short follow-up
    has_pronoun = bool(
        re.search(r"\b(it|its|they|them|their|former|latter|previous)\b", cleaned.lower())
    )
    if not has_pronoun:
        return cleaned

    recent_user_turns = [
        turn["content"].strip()
        for turn in conversation_history[-4:]
        if turn.get("role") == "user" and turn.get("content", "").strip()
    ]
    if not recent_user_turns:
        return cleaned

    anchor = recent_user_turns[-1][:180]
    return f"{cleaned} (Context: {anchor})"
