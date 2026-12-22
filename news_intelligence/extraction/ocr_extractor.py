"""Scanned images (JPG/PNG notices) -> one-page PDFs, so the OCR converter can read them.

The OCR itself (Tesseract nep+eng, rotation, preprocessing) lives in
nepali-pdf-converter; see extraction/pdf_extractor.py.
"""
from __future__ import annotations

from pathlib import Path

import pymupdf

IMAGE_EXT = {".jpg", ".jpeg", ".png"}


def image_to_pdf(image: Path, pdf: Path) -> bool:
    """Write `pdf` from `image` unless it exists. Returns True if written."""
    if pdf.exists():
        return False
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(pymupdf.open(image).convert_to_pdf())
    return True


def wrap_images(section_dir: Path) -> int:
    """Wrap every image in <section>/image/ and <section>/other/ into <section>/pdf/<stem>.pdf."""
    n = 0
    for sub in ("image", "other"):
        for img in sorted((section_dir / sub).glob("*")):
            if img.suffix.lower() in IMAGE_EXT:
                n += image_to_pdf(img, section_dir / "pdf" / f"{img.stem}.pdf")
    return n
