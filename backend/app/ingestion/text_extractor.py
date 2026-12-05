"""Page-preserving PDF text extractor using PyMuPDF with optional OCR."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

import pymupdf

from app.core.exceptions import ValidationError
from app.ingestion.metadata_extractor import PdfMetadata, extract_pdf_metadata
from app.ingestion.ocr import ocr_pdf_page


@dataclass(frozen=True)
class ExtractedPage:
    page_number: int  # 1-based human-readable PDF page number
    text: str
    is_ocr: bool
    char_count: int


def _normalize_page_text(raw_text: str) -> str:
    """Normalize line endings and whitespace while preserving paragraph breaks."""
    cleaned = raw_text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    # Collapse excessive spaces/tabs per line, keep double newlines as paragraph boundaries
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.split("\n")]
    normalized = "\n".join(lines)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def extract_pdf_pages(
    pdf_path: Path,
    fallback_title: str,
    enable_ocr: bool = False,
    min_chars_for_native_text: int = 25,
    on_page_processed: Optional[Callable[[int, int], None]] = None,
) -> Tuple[PdfMetadata, List[ExtractedPage]]:
    """Extract metadata and 1-based page text from a PDF file.

    Raises ValidationError if no meaningful text can be extracted from any page.
    """
    if not pdf_path.exists():
        raise ValidationError("Stored PDF file is missing on disk")

    pages: List[ExtractedPage] = []
    with pymupdf.open(str(pdf_path)) as pdf_doc:
        metadata = extract_pdf_metadata(pdf_doc, fallback_title=fallback_title)
        total = pdf_doc.page_count

        for idx in range(total):
            page = pdf_doc.load_page(idx)
            page_num = idx + 1
            raw_text = page.get_text("text") or ""
            text = _normalize_page_text(raw_text)
            used_ocr = False

            if len(text) < min_chars_for_native_text and enable_ocr:
                ocr_text = _normalize_page_text(ocr_pdf_page(page))
                if len(ocr_text) > len(text):
                    text = ocr_text
                    used_ocr = True

            pages.append(
                ExtractedPage(
                    page_number=page_num,
                    text=text,
                    is_ocr=used_ocr,
                    char_count=len(text),
                )
            )
            if on_page_processed is not None:
                on_page_processed(page_num, total)

    total_chars = sum(p.char_count for p in pages)
    if total_chars == 0:
        raise ValidationError(
            "No extractable text found in PDF. The document may contain scanned images while OCR is disabled."
        )

    return metadata, pages
