"""Secure PDF upload validation and safe disk persistence."""

import hashlib
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app.core.exceptions import ValidationError

ALLOWED_MIME_TYPES = {"application/pdf", "application/x-pdf", "application/octet-stream"}


@dataclass(frozen=True)
class ValidatedUpload:
    document_id: str
    stored_filename: str
    stored_path: Path
    original_filename: str
    file_hash: str
    file_size: int
    mime_type: str
    page_count: int


def sanitize_display_filename(filename: str) -> str:
    """Strip directory components and unsafe control chars for safe display."""
    base = Path(filename or "document.pdf").name
    cleaned = re.sub(r"[^\w.\- ()]", "_", base).strip()
    return (cleaned or "document.pdf")[:255]


def validate_pdf_bytes(
    file_bytes: bytes,
    original_filename: str,
    content_type: str | None,
    max_upload_size_mb: int,
) -> tuple[str, str, int]:
    """Validate extension, size, MIME type, %PDF- magic bytes, and PyMuPDF structure."""
    safe_name = sanitize_display_filename(original_filename)
    if not safe_name.lower().endswith(".pdf"):
        raise ValidationError("Only .pdf files are supported")

    if not file_bytes:
        raise ValidationError("Uploaded file is empty")

    max_bytes = max_upload_size_mb * 1024 * 1024
    if len(file_bytes) > max_bytes:
        raise ValidationError(f"File exceeds maximum allowed size of {max_upload_size_mb} MB")

    mime = (content_type or "application/pdf").split(";")[0].strip().lower()
    if mime not in ALLOWED_MIME_TYPES:
        raise ValidationError(f"Unsupported MIME type '{mime}'; expected application/pdf")

    header_slice = file_bytes[:1024]
    if b"%PDF-" not in header_slice:
        raise ValidationError("Invalid PDF signature; file is not a valid PDF document")

    try:
        with pymupdf.open(stream=file_bytes, filetype="pdf") as pdf_doc:
            if pdf_doc.is_encrypted and pdf_doc.needs_pass:
                raise ValidationError("Password-protected PDFs are not supported")
            page_count = pdf_doc.page_count
            if page_count <= 0:
                raise ValidationError("PDF document contains no pages")
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError("Corrupted or unreadable PDF file") from exc

    file_hash = hashlib.sha256(file_bytes).hexdigest()
    return safe_name, file_hash, page_count


def save_validated_pdf(
    file_bytes: bytes,
    original_filename: str,
    content_type: str | None,
    workspace_id: str,
    upload_dir: str,
    max_upload_size_mb: int,
) -> ValidatedUpload:
    """Validate a PDF upload and save it under a UUID filename inside the workspace directory."""
    safe_name, file_hash, page_count = validate_pdf_bytes(
        file_bytes=file_bytes,
        original_filename=original_filename,
        content_type=content_type,
        max_upload_size_mb=max_upload_size_mb,
    )

    # Enforce strict UUID workspace directory boundary to prevent path traversal
    if not re.fullmatch(r"[a-zA-Z0-9\-_]+", workspace_id):
        raise ValidationError("Invalid workspace identifier")

    base_dir = Path(upload_dir).resolve()
    workspace_dir = (base_dir / workspace_id).resolve()
    if workspace_dir.parent != base_dir:
        raise ValidationError("Invalid storage path")
    workspace_dir.mkdir(parents=True, exist_ok=True)

    document_id = str(uuid.uuid4())
    stored_filename = f"{document_id}.pdf"
    stored_path = (workspace_dir / stored_filename).resolve()
    if stored_path.parent != workspace_dir:
        raise ValidationError("Invalid target file path")

    stored_path.write_bytes(file_bytes)

    return ValidatedUpload(
        document_id=document_id,
        stored_filename=stored_filename,
        stored_path=stored_path,
        original_filename=safe_name,
        file_hash=file_hash,
        file_size=len(file_bytes),
        mime_type="application/pdf",
        page_count=page_count,
    )
