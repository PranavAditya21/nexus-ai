"""Curated evaluation dataset loader."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List


@dataclass(frozen=True)
class ExpectedSource:
    filename: str
    page_number: int


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    category: str
    demo_type: str
    question: str
    expected_answer: str
    expected_sources: List[ExpectedSource]
    is_unsupported: bool = False
    expects_conflict: bool = False
    must_not_contain: List[str] = ()  # type: ignore[assignment]


def load_eval_dataset(dataset_path: Path) -> List[EvalQuestion]:
    """Load structured evaluation questions from JSON."""
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    items: List[EvalQuestion] = []
    for row in raw:
        sources = [
            ExpectedSource(filename=s["filename"], page_number=int(s["page_number"]))
            for s in row.get("expected_sources", [])
        ]
        items.append(
            EvalQuestion(
                id=str(row["id"]),
                category=str(row.get("category", "factual")),
                demo_type=str(row.get("demo_type", "general")),
                question=str(row["question"]),
                expected_answer=str(row.get("expected_answer", "")),
                expected_sources=sources,
                is_unsupported=bool(row.get("is_unsupported", False)),
                expects_conflict=bool(row.get("expects_conflict", False)),
                must_not_contain=list(row.get("must_not_contain", [])),
            )
        )
    return items
