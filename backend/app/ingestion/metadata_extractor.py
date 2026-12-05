"""PDF metadata extractor using PyMuPDF."""

from dataclasses import dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class PdfMetadata:
    title: str
    author: str
    subject: str
    page_count: int
    raw_metadata: Dict[str, Any]


def extract_pdf_metadata(pdf_doc: Any, fallback_title: str) -> PdfMetadata:
    """Extract clean document metadata from an open PyMuPDF document."""
    raw = dict(pdf_doc.metadata or {})
    title = (raw.get("title") or "").strip() or fallback_title
    author = (raw.get("author") or "").strip()
    subject = (raw.get("subject") or "").strip()

    cleaned_meta = {
        k: str(v).strip()
        for k, v in raw.items()
        if v is not None and str(v).strip()
    }

    return PdfMetadata(
        title=title[:512],
        author=author[:255],
        subject=subject[:512],
        page_count=int(pdf_doc.page_count),
        raw_metadata=cleaned_meta,
    )
