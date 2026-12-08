"""Convert .txt, .md, and .docx documents into clean paginated PDF bytes for unified ingestion."""

import io
import textwrap
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import List, Tuple

import pymupdf

from app.core.exceptions import ValidationError
from app.ingestion.pdf_loader import sanitize_display_filename

SUPPORTED_IMPORT_EXTENSIONS = {".txt", ".md", ".markdown", ".docx"}


def _extract_docx_text(file_bytes: bytes) -> str:
    """Extract paragraph text from a .docx OOXML archive without external dependencies."""
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
            if "word/document.xml" not in archive.namelist():
                raise ValidationError("Invalid .docx archive: missing word/document.xml")
            xml_bytes = archive.read("word/document.xml")
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError("Corrupted or unreadable .docx document") from exc

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValidationError("Malformed XML inside .docx document") from exc

    paragraphs: List[str] = []
    for elem in root.iter():
        if elem.tag.endswith("}p"):
            runs = [node.text for node in elem.iter() if node.tag.endswith("}t") and node.text]
            line = "".join(runs).strip()
            if line:
                paragraphs.append(line)
    return "\n\n".join(paragraphs).strip()


def _extract_utf8_text(file_bytes: bytes) -> str:
    """Decode plain text or Markdown bytes cleanly."""
    try:
        return file_bytes.decode("utf-8").strip()
    except UnicodeDecodeError:
        return file_bytes.decode("latin-1", errors="replace").strip()


def _paginate_text_to_pdf(text: str, title: str, source_ext: str) -> bytes:
    """Render extracted text onto A4 PDF pages using PyMuPDF so page citations work uniformly."""
    wrapped_lines: List[str] = []
    for raw_para in text.replace("\r\n", "\n").split("\n"):
        line = raw_para.rstrip()
        if not line:
            wrapped_lines.append("")
            continue
        wrapped_lines.extend(textwrap.wrap(line, width=88, break_long_words=True) or [""])

    lines_per_page = 46
    pages = [
        "\n".join(wrapped_lines[i : i + lines_per_page]).strip()
        for i in range(0, len(wrapped_lines), lines_per_page)
    ]
    pages = [p for p in pages if p]
    if not pages:
        raise ValidationError("Document contains no extractable text")

    pdf = pymupdf.open()
    pdf.set_metadata(
        {
            "title": Path(title).stem,
            "subject": f"Imported from {source_ext}",
            "creator": "NEXUS AI Multi-Format Importer",
        }
    )
    for page_text in pages:
        page = pdf.new_page(width=595, height=842)
        page.insert_textbox(pymupdf.Rect(52, 54, 543, 788), page_text, fontsize=10.5)

    pdf_bytes = pdf.tobytes()
    pdf.close()
    return pdf_bytes


def convert_document_to_pdf(
    file_bytes: bytes,
    original_filename: str,
    max_upload_size_mb: int,
) -> Tuple[str, bytes]:
    """Validate a .txt, .md, or .docx file and render it as PDF bytes for ingestion."""
    safe_name = sanitize_display_filename(original_filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_IMPORT_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_IMPORT_EXTENSIONS))
        raise ValidationError(f"Unsupported import format '{ext}'. Supported: {supported}")

    if not file_bytes:
        raise ValidationError("Uploaded file is empty")

    if len(file_bytes) > max_upload_size_mb * 1024 * 1024:
        raise ValidationError(f"File exceeds maximum allowed size of {max_upload_size_mb} MB")

    text = _extract_docx_text(file_bytes) if ext == ".docx" else _extract_utf8_text(file_bytes)
    if not text:
        raise ValidationError("Uploaded document contains no readable text")

    pdf_bytes = _paginate_text_to_pdf(text=text, title=safe_name, source_ext=ext)
    pdf_filename = f"{Path(safe_name).stem}.pdf"
    return pdf_filename, pdf_bytes
