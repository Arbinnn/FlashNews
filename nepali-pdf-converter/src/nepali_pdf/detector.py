"""Per-page PDF inspection and classification (DIGITAL / SCANNED / MIXED / UNCERTAIN)."""
from __future__ import annotations

import re
from enum import Enum
from pathlib import Path

import pymupdf
from pydantic import BaseModel

from .config import Settings
from .quality import suspicious_score

# Pre-Unicode Nepali fonts: their text layer is Latin codes, not Devanagari.
LEGACY_FONTS = ("preeti", "kantipur", "sagarmatha", "himalb", "himalaya", "ganesh", "shangrila",
                "aakriti", "fontasy", "pcs nepali", "navjeevan", "sumodacharya", "kanchan", "shree-dev")


class PageType(str, Enum):
    DIGITAL = "DIGITAL"
    SCANNED = "SCANNED"
    MIXED = "MIXED"
    UNCERTAIN = "UNCERTAIN"


RECOMMENDED = {
    PageType.DIGITAL: "direct text extraction (PyMuPDF4LLM)",
    PageType.SCANNED: "render + Tesseract OCR",
    PageType.MIXED: "digital text + OCR of image regions",
    PageType.UNCERTAIN: "try digital and OCR, keep the better result",
}


class PageInfo(BaseModel):
    page: int  # 1-based
    type: PageType
    classification_confidence: float  # heuristic, 0-1
    text_length: int  # visible non-space characters
    word_count: int
    image_count: int
    image_coverage: float
    largest_image: float
    text_blocks: int
    hidden_text_chars: int  # invisible text, e.g. a scanner's own OCR layer (ignored)
    legacy_fonts: list[str]
    suspicious_ratio: float
    has_scan_background: bool
    reasons: list[str]


class DocumentAnalysis(BaseModel):
    file: str
    total_pages: int
    digital_pages: int
    scanned_pages: int
    mixed_pages: int
    uncertain_pages: int
    pages: list[PageInfo]


def visible_blocks(page: pymupdf.Page) -> tuple[list[tuple[pymupdf.Rect, str]], int]:
    """Text blocks drawn visibly, plus the count of invisible (render mode 3) characters.

    Scanners often add an invisible OCR layer; for Nepali it is usually junk,
    so it must not make a scanned page look digital.
    """
    blocks, hidden = [], 0
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        lines = []
        for line in b["lines"]:
            vis = "".join(s["text"] for s in line["spans"] if s["alpha"] > 0)
            hidden += sum(len(s["text"].strip()) for s in line["spans"] if s["alpha"] == 0)
            if vis.strip():
                lines.append(vis)
        if lines:
            blocks.append((pymupdf.Rect(b["bbox"]), "\n".join(lines)))
    return blocks, hidden


def image_rects(page: pymupdf.Page) -> list[pymupdf.Rect]:
    rects = [pymupdf.Rect(i["bbox"]) & page.rect for i in page.get_image_info()]
    return [r for r in rects if not r.is_empty]


def analyze_page(page: pymupdf.Page, s: Settings) -> PageInfo:
    blocks, hidden = visible_blocks(page)
    text = "\n".join(t for _, t in blocks)
    chars = len(re.sub(r"\s", "", text))
    area = abs(page.rect) or 1.0
    imgs = image_rects(page)
    # ponytail: overlapping images are double-counted, then clamped; rasterize a mask if that matters
    coverage = min(1.0, sum(abs(r) for r in imgs) / area)
    largest = max((abs(r) for r in imgs), default=0.0) / area
    fonts = {f[3].split("+")[-1] for f in page.get_fonts()}
    legacy = sorted(f for f in fonts if any(k in f.lower() for k in LEGACY_FONTS))
    suspicious = suspicious_score(text) if chars else 0.0
    scan_bg = largest >= s.scan_coverage

    reasons: list[str] = []
    if chars >= s.min_text_chars and (legacy or suspicious >= s.suspicious_ratio):
        ptype, conf = PageType.UNCERTAIN, 0.6
        if legacy:
            reasons.append(f"legacy (non-Unicode) Nepali fonts: {', '.join(legacy)}")
        if suspicious >= s.suspicious_ratio:
            reasons.append(f"suspicious extracted text ({suspicious:.0%})")
    elif chars < s.min_text_chars:
        if scan_bg or coverage >= s.scan_coverage:
            ptype, conf = PageType.SCANNED, 0.95 if chars == 0 else 0.85
            reasons.append(f"{chars} visible chars, images cover {coverage:.0%}")
        else:
            ptype, conf = PageType.UNCERTAIN, 0.5
            reasons.append(f"little text ({chars} chars) and no page-sized image")
    elif coverage >= s.mixed_coverage:
        ptype, conf = PageType.MIXED, 0.7
        reasons.append(f"{chars} visible chars plus images covering {coverage:.0%}")
    else:
        ptype, conf = PageType.DIGITAL, 0.9 if chars > 4 * s.min_text_chars else 0.75
        reasons.append(f"{chars} visible chars, images cover {coverage:.0%}")
    if hidden:
        reasons.append(f"ignored {hidden} chars of invisible text layer")

    return PageInfo(
        page=page.number + 1, type=ptype, classification_confidence=conf,
        text_length=chars, word_count=len(text.split()), image_count=len(imgs),
        image_coverage=round(coverage, 3), largest_image=round(largest, 3),
        text_blocks=len(blocks), hidden_text_chars=hidden, legacy_fonts=legacy,
        suspicious_ratio=round(suspicious, 3), has_scan_background=scan_bg, reasons=reasons,
    )


def analyze(pdf: Path, s: Settings | None = None) -> DocumentAnalysis:
    s = s or Settings()
    with pymupdf.open(pdf) as doc:
        pages = [analyze_page(p, s) for p in doc]
    count = {t: sum(p.type == t for p in pages) for t in PageType}
    return DocumentAnalysis(
        file=Path(pdf).name, total_pages=len(pages),
        digital_pages=count[PageType.DIGITAL], scanned_pages=count[PageType.SCANNED],
        mixed_pages=count[PageType.MIXED], uncertain_pages=count[PageType.UNCERTAIN], pages=pages,
    )
