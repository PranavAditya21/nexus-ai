"""Optional contextual enrichment for chunks prior to embedding.

Preserves original chunk text separately so citations always quote raw source text.
"""

from typing import Callable, Optional

from app.ingestion.chunker import ChunkData


def build_contextual_enrichment(
    chunk: ChunkData,
    doc_title: str,
    original_filename: str,
    enable_enrichment: bool = False,
    llm_summarizer: Optional[Callable[[str, str], str]] = None,
) -> Optional[str]:
    """Build optional contextual text for embedding without modifying chunk.text."""
    if not enable_enrichment:
        return None

    page_label = (
        f"Page {chunk.page_number}"
        if chunk.page_number == chunk.page_end
        else f"Pages {chunk.page_number}-{chunk.page_end}"
    )
    header = (
        f"Document: {doc_title or original_filename} ({original_filename}) | "
        f"Section: {chunk.section_title} | {page_label}"
    )

    if llm_summarizer is not None:
        context_note = llm_summarizer(header, chunk.text)
        if context_note:
            return f"{header}\nContext: {context_note.strip()}\n\n{chunk.text}"

    return f"{header}\n\n{chunk.text}"
