"""Direct text extraction for pages with a real (visible, Unicode) text layer."""
from __future__ import annotations

import pymupdf
import pymupdf4llm


def extract_digital(doc: pymupdf.Document, page_index: int, *, keep_header: bool = True,
                    keep_footer: bool = True) -> str:
    """Markdown for one page (0-based index) via PyMuPDF4LLM.

    No OCR here. Invisible text layers are ignored. Running headers/footers are
    kept only where asked (first page / last page), so they are not repeated.
    """
    chunks = pymupdf4llm.to_markdown(
        doc, pages=[page_index], page_chunks=True, use_ocr=False, invisible_text="IGNORE",
        header=keep_header, footer=keep_footer, show_progress=False,
    )
    return chunks[0]["text"].strip() if chunks else ""
