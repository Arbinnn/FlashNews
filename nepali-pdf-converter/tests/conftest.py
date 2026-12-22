"""Builds small test PDFs on the fly: digital Nepali, scanned, mixed, legacy-font."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import numpy as np
import pymupdf
import pytest

FONT = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
NEP_LINES = [
    "नेपाल स्टक एक्सचेञ्ज लिमिटेड",
    "विषय: लाभांश घोषणा सम्बन्धमा",
    "यस कम्पनीको वार्षिक साधारण सभा मिति २०८३/०९/२४ गते बस्ने भएकोले जानकारी गराइन्छ।",
]
ENG_LINE = "Nepal Stock Exchange Limited, Singhadurbar Plaza, Kathmandu"
# Preeti-encoded Nepali: what a legacy-font PDF's text layer looks like
LEGACY = 'sflnsf kfj/ sDkgL lnld6]8 ;fwf/0f ;ef ;DaGwL ;"rgf dxfg\'efjx? ;+rfns ;ldltsf] lg0f{o adf]lhd'

DEVA_RE = re.compile(r"[\u0900-\u097F]")

needs_tesseract = pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract not installed")
needs_font = pytest.mark.skipif(not Path(FONT).exists(), reason="Noto Sans Devanagari not installed")

CSS = f"* {{font-family: deva; font-size: 22px;}} @font-face {{font-family: deva; src: url({FONT});}}"


def add_digital_page(doc: pymupdf.Document, lines: list[str]) -> None:
    """Selectable Unicode text (one glyph per code point, so extraction is exact)."""
    page = doc.new_page()
    y = 80
    for line in lines:
        if DEVA_RE.search(line):
            page.insert_text((60, y), line, fontsize=13, fontname="deva", fontfile=FONT)
        else:  # the Devanagari font has no Latin glyphs
            page.insert_text((60, y), line, fontsize=12)
        y += 28


def scan_image(lines: list[str], dpi: int = 200, noise: float = 0.0, rotate180: bool = False) -> bytes:
    """PNG of properly shaped text, as a scanner would produce it."""
    src = pymupdf.open()
    page = src.new_page()
    html = "".join(f"<p>{line}</p>" for line in lines)
    page.insert_htmlbox(pymupdf.Rect(50, 50, 560, 780), html, css=CSS)
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    if noise or rotate180:
        img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].astype(float)
        if noise:
            img += np.random.default_rng(0).normal(0, noise, img.shape)
        if rotate180:
            img = img[::-1, ::-1]
        img = np.clip(img, 0, 255).astype(np.uint8)
        pix = pymupdf.Pixmap(pymupdf.csGRAY, img.shape[1], img.shape[0], np.ascontiguousarray(img).tobytes(), False)
    return pix.tobytes("png")


def add_scanned_page(doc: pymupdf.Document, png: bytes, hidden_text: str | None = None) -> None:
    page = doc.new_page()
    page.insert_image(page.rect, stream=png)
    if hidden_text:  # invisible OCR layer, as scanner apps add
        page.insert_text((60, 100), hidden_text, fontsize=11, render_mode=3)


def save(doc: pymupdf.Document, path: Path) -> Path:
    doc.save(path)
    return path


@pytest.fixture
def digital_pdf(tmp_path: Path) -> Path:
    doc = pymupdf.open()
    add_digital_page(doc, NEP_LINES + [ENG_LINE])
    return save(doc, tmp_path / "digital.pdf")


@pytest.fixture
def scanned_pdf(tmp_path: Path) -> Path:
    doc = pymupdf.open()
    add_scanned_page(doc, scan_image(NEP_LINES + [ENG_LINE]))
    return save(doc, tmp_path / "scanned.pdf")


@pytest.fixture
def mixed_doc_pdf(tmp_path: Path) -> Path:
    """Digital, scanned, digital pages in one document."""
    doc = pymupdf.open()
    add_digital_page(doc, [NEP_LINES[0], NEP_LINES[2]])
    add_scanned_page(doc, scan_image(NEP_LINES))
    add_digital_page(doc, [NEP_LINES[1], NEP_LINES[2]])
    return save(doc, tmp_path / "mixed_doc.pdf")


@pytest.fixture
def mixed_page_pdf(tmp_path: Path) -> Path:
    """One page: a digital English header above a scanned Nepali body."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 60), "Swabalamban Laghubitta Bittiya Sanstha Limited - Notice to Shareholders", fontsize=12)
    page.insert_text((60, 80), "Registered office: Kamalpokhari, Kathmandu, Nepal", fontsize=11)
    page.insert_image(pymupdf.Rect(0, 120, page.rect.width, page.rect.height), stream=scan_image(NEP_LINES))
    return save(doc, tmp_path / "mixed_page.pdf")


@pytest.fixture
def legacy_pdf(tmp_path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((60, 80), LEGACY, fontsize=11)
    page.insert_text((60, 100), LEGACY, fontsize=11)
    return save(doc, tmp_path / "legacy.pdf")
