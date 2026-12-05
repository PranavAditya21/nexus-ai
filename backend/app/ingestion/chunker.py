"""Structure-aware, page-preserving document chunker."""

import hashlib
import re
from dataclasses import dataclass, field
from typing import Dict, List

from app.ingestion.text_extractor import ExtractedPage

_HEADING_PATTERNS = [
    re.compile(r"^#{1,6}\s+(.+)$"),
    re.compile(r"^(\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{2,90})$"),
    re.compile(r"^(CHAPTER\s+\d+[:.\s-]*[^\n]{0,80})$", re.IGNORECASE),
    re.compile(
        r"^(abstract|introduction|background|related work|methodology|methods|architecture|"
        r"experiments|evaluation|results|discussion|limitations|conclusion|conclusions|references)$",
        re.IGNORECASE,
    ),
]


@dataclass
class ChunkData:
    chunk_id: str
    document_id: str
    workspace_id: str
    page_number: int
    page_end: int
    section_title: str
    chunk_index: int
    text: str
    content_hash: str
    is_ocr: bool
    page_segments: List[Dict[str, object]] = field(default_factory=list)


@dataclass
class _ParagraphUnit:
    page_number: int
    section_title: str
    text: str
    is_ocr: bool


def _detect_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 100:
        return None
    for pattern in _HEADING_PATTERNS:
        match = pattern.match(stripped)
        if match:
            return match.group(1).strip() if match.groups() else stripped
    # Short ALL-CAPS heading heuristic (at least 2 words or 4+ letters, no trailing period)
    if (
        len(stripped) <= 70
        and not stripped.endswith(".")
        and stripped.isupper()
        and sum(c.isalpha() for c in stripped) >= 4
    ):
        return stripped.title()
    return None


def _split_into_sentences(text: str) -> List[str]:
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"(\[])", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def _split_oversized_unit(unit: _ParagraphUnit, max_chars: int) -> List[_ParagraphUnit]:
    if len(unit.text) <= max_chars:
        return [unit]

    sentences = _split_into_sentences(unit.text)
    if len(sentences) <= 1:
        # Word-boundary fallback for unbroken text
        words = unit.text.split()
        pieces: List[_ParagraphUnit] = []
        buf: List[str] = []
        buf_len = 0
        for word in words:
            add_len = len(word) + (1 if buf else 0)
            if buf and buf_len + add_len > max_chars:
                pieces.append(
                    _ParagraphUnit(
                        page_number=unit.page_number,
                        section_title=unit.section_title,
                        text=" ".join(buf),
                        is_ocr=unit.is_ocr,
                    )
                )
                buf = [word]
                buf_len = len(word)
            else:
                buf.append(word)
                buf_len += add_len
        if buf:
            pieces.append(
                _ParagraphUnit(
                    page_number=unit.page_number,
                    section_title=unit.section_title,
                    text=" ".join(buf),
                    is_ocr=unit.is_ocr,
                )
            )
        return pieces

    pieces = []
    cur: List[str] = []
    cur_len = 0
    for sent in sentences:
        if len(sent) > max_chars:
            if cur:
                pieces.append(
                    _ParagraphUnit(
                        page_number=unit.page_number,
                        section_title=unit.section_title,
                        text=" ".join(cur),
                        is_ocr=unit.is_ocr,
                    )
                )
                cur = []
                cur_len = 0
            pieces.extend(
                _split_oversized_unit(
                    _ParagraphUnit(
                        page_number=unit.page_number,
                        section_title=unit.section_title,
                        text=sent,
                        is_ocr=unit.is_ocr,
                    ),
                    max_chars=max_chars,
                )
            )
            continue

        add_len = len(sent) + (1 if cur else 0)
        if cur and cur_len + add_len > max_chars:
            pieces.append(
                _ParagraphUnit(
                    page_number=unit.page_number,
                    section_title=unit.section_title,
                    text=" ".join(cur),
                    is_ocr=unit.is_ocr,
                )
            )
            cur = [sent]
            cur_len = len(sent)
        else:
            cur.append(sent)
            cur_len += add_len

    if cur:
        pieces.append(
            _ParagraphUnit(
                page_number=unit.page_number,
                section_title=unit.section_title,
                text=" ".join(cur),
                is_ocr=unit.is_ocr,
            )
        )
    return pieces


def _extract_paragraph_units(pages: List[ExtractedPage], chunk_size: int) -> List[_ParagraphUnit]:
    units: List[_ParagraphUnit] = []
    current_section = "Document Body"

    for page in pages:
        if not page.text.strip():
            continue

        raw_blocks = [b.strip() for b in re.split(r"\n\s*\n", page.text) if b.strip()]
        for block in raw_blocks:
            lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
            if not lines:
                continue

            # Check if first line is a heading
            heading = _detect_heading(lines[0])
            if heading:
                current_section = heading[:255]
                remainder = "\n".join(lines[1:]).strip()
                if not remainder:
                    continue
                body_text = remainder
            else:
                body_text = " ".join(lines)

            unit = _ParagraphUnit(
                page_number=page.page_number,
                section_title=current_section,
                text=body_text,
                is_ocr=page.is_ocr,
            )
            units.extend(_split_oversized_unit(unit, max_chars=chunk_size))

    return units


def _compute_overlap_units(units: List[_ParagraphUnit], overlap_chars: int) -> List[_ParagraphUnit]:
    if overlap_chars <= 0 or not units:
        return []
    last = units[-1]
    if len(last.text) <= overlap_chars:
        return [last]
    # Take trailing sentences or word-aligned tail up to overlap_chars
    tail = last.text[-overlap_chars:]
    space_idx = tail.find(" ")
    if space_idx != -1 and space_idx < len(tail) - 1:
        tail = tail[space_idx + 1 :]
    return [
        _ParagraphUnit(
            page_number=last.page_number,
            section_title=last.section_title,
            text=tail.strip(),
            is_ocr=last.is_ocr,
        )
    ]


def chunk_extracted_pages(
    pages: List[ExtractedPage],
    document_id: str,
    workspace_id: str,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> List[ChunkData]:
    """Chunk extracted PDF pages into structure- and page-preserving chunks."""
    if chunk_size < 100:
        raise ValueError("chunk_size must be at least 100 characters")
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")

    units = _extract_paragraph_units(pages, chunk_size=chunk_size)
    if not units:
        return []

    chunks: List[ChunkData] = []
    buffer: List[_ParagraphUnit] = []
    buffer_len = 0

    def _flush(buf: List[_ParagraphUnit], idx: int) -> ChunkData:
        combined_text = "\n\n".join(u.text for u in buf).strip()
        page_start = min(u.page_number for u in buf)
        page_end = max(u.page_number for u in buf)
        section_title = buf[0].section_title
        is_ocr = any(u.is_ocr for u in buf)
        content_hash = hashlib.sha256(combined_text.encode("utf-8")).hexdigest()
        chunk_id = f"{document_id}:{idx}"

        # Preserve per-page text segments when a chunk spans multiple pages
        page_map: Dict[int, List[str]] = {}
        for u in buf:
            page_map.setdefault(u.page_number, []).append(u.text)
        page_segments = [
            {"page_number": pg, "text": "\n\n".join(parts)}
            for pg, parts in sorted(page_map.items())
        ]

        return ChunkData(
            chunk_id=chunk_id,
            document_id=document_id,
            workspace_id=workspace_id,
            page_number=page_start,
            page_end=page_end,
            section_title=section_title,
            chunk_index=idx,
            text=combined_text,
            content_hash=content_hash,
            is_ocr=is_ocr,
            page_segments=page_segments,
        )

    for unit in units:
        section_changed = bool(buffer) and unit.section_title != buffer[-1].section_title
        add_len = len(unit.text) + (2 if buffer else 0)
        if buffer and (section_changed or buffer_len + add_len > chunk_size):
            chunks.append(_flush(buffer, len(chunks)))
            if section_changed:
                # Do not bleed previous section text into a new heading's chunk
                buffer = []
                buffer_len = 0
            else:
                overlap_units = _compute_overlap_units(buffer, overlap_chars=chunk_overlap)
                # Avoid duplicating overlap if the next unit itself doesn't fit with it
                if overlap_units and (len(overlap_units[0].text) + 2 + len(unit.text) <= chunk_size):
                    buffer = list(overlap_units)
                    buffer_len = sum(len(u.text) for u in buffer)
                else:
                    buffer = []
                    buffer_len = 0

        buffer.append(unit)
        buffer_len += len(unit.text) + (2 if len(buffer) > 1 else 0)

    if buffer:
        chunks.append(_flush(buffer, len(chunks)))

    return chunks
