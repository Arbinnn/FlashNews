import pymupdf
import pytest

from conftest import ENG_LINE, NEP_LINES, needs_font
from nepali_pdf.config import Settings
from nepali_pdf.detector import analyze
from nepali_pdf.extractors import mixed
from nepali_pdf.extractors.digital import extract_digital

pytestmark = needs_font


def test_extracts_nepali_unicode_and_english(digital_pdf):
    with pymupdf.open(digital_pdf) as doc:
        md = extract_digital(doc, 0)
    for line in NEP_LINES[:2]:
        assert line in md
    assert "२०८३/०९/२४" in md
    assert ENG_LINE in md


def test_digital_page_never_runs_ocr(digital_pdf, monkeypatch):
    def no_ocr(*a, **k):
        raise AssertionError("OCR must not run on a good DIGITAL page")

    monkeypatch.setattr(mixed, "ocr_page", no_ocr)
    info = analyze(digital_pdf).pages[0]
    with pymupdf.open(digital_pdf) as doc:
        r = mixed.process_page(doc, info, Settings())
    assert r.method == "pymupdf4llm"
    assert r.quality.status == "OK"
    assert NEP_LINES[0] in r.markdown
