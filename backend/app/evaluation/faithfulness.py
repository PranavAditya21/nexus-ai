"""Generation faithfulness, answer relevance, and citation verification metrics."""

import re
from typing import List, Sequence

from app.agents.state import VerifiedCitation
from app.evaluation.datasets import ExpectedSource

_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "is", "are", "was", "were", "be", "been", "being",
    "this", "that", "these", "those", "it", "its", "as", "into", "about",
}


def _content_tokens(text: str) -> set[str]:
    return {
        t
        for t in re.findall(r"[a-z0-9\-]{3,}", text.lower())
        if t not in _STOPWORDS
    }


def compute_faithfulness(answer: str, evidence_texts: Sequence[str]) -> float:
    """Measure fraction of substantive answer sentences supported by evidence tokens."""
    if not answer.strip():
        return 0.0
    if not evidence_texts:
        return 1.0 if "do not contain sufficient evidence" in answer.lower() else 0.0

    evidence_tokens = _content_tokens(" ".join(evidence_texts))
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+|\n+", answer)
        if len(s.strip()) > 15 and not s.strip().startswith("| ---")
    ]
    if not sentences:
        return 1.0

    supported = 0
    for sent in sentences:
        s_toks = _content_tokens(sent)
        if not s_toks:
            supported += 1
            continue
        overlap = len(s_toks.intersection(evidence_tokens)) / len(s_toks)
        if overlap >= 0.35:
            supported += 1

    return round(supported / len(sentences), 4)


def compute_answer_relevance(answer: str, expected_answer: str) -> float:
    """Measure token-level semantic/key-concept coverage against reference expected answer."""
    exp_toks = _content_tokens(expected_answer)
    if not exp_toks:
        return 1.0 if answer.strip() else 0.0
    ans_toks = _content_tokens(answer)
    return round(len(exp_toks.intersection(ans_toks)) / len(exp_toks), 4)


def compute_citation_correctness(
    citations: Sequence[VerifiedCitation],
    expected_sources: Sequence[ExpectedSource],
) -> float:
    """Measure fraction of emitted citations that are verified AND match expected document/page."""
    if not citations:
        return 0.0 if expected_sources else 1.0

    expected_pairs = {(s.filename, s.page_number) for s in expected_sources}
    correct = 0
    for cit in citations:
        if not cit.verified:
            continue
        if not expected_pairs or any(
            cit.original_filename == fn and cit.page_number <= pg <= cit.page_end
            for fn, pg in expected_pairs
        ):
            correct += 1
    return round(correct / len(citations), 4)


def compute_citation_coverage(answer: str, citations: Sequence[VerifiedCitation]) -> float:
    """Fraction of factual sentences containing at least one verified [N] citation."""
    valid_indices = {c.citation_index for c in citations if c.verified}
    sentences = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+(?!\[\d+\])|\n+", answer)
        if len(s.strip()) > 18 and not s.strip().startswith("| ---")
    ]
    if not sentences:
        return 0.0
    covered = 0
    for sent in sentences:
        refs = {int(m) for m in re.findall(r"\[(\d+)\]", sent)}
        if refs.intersection(valid_indices):
            covered += 1
    return round(covered / len(sentences), 4)
