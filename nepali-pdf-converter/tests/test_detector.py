import pymupdf

from conftest import add_scanned_page, needs_font, save, scan_image
from nepali_pdf.detector import PageType, analyze


@needs_font
def test_digital_page(digital_pdf):
    a = analyze(digital_pdf)
    assert [p.type for p in a.pages] == [PageType.DIGITAL]
    assert a.pages[0].text_length > 100 and a.pages[0].suspicious_ratio == 0


@needs_font
def test_scanned_page(scanned_pdf):
    p = analyze(scanned_pdf).pages[0]
    assert p.type == PageType.SCANNED
    assert p.text_length == 0 and p.image_coverage > 0.9 and p.has_scan_background


@needs_font
def test_mixed_document_classified_per_page(mixed_doc_pdf):
    a = analyze(mixed_doc_pdf)
    assert [p.type for p in a.pages] == [PageType.DIGITAL, PageType.SCANNED, PageType.DIGITAL]
    assert (a.digital_pages, a.scanned_pages) == (2, 1)


@needs_font
def test_mixed_page(mixed_page_pdf):
    assert analyze(mixed_page_pdf).pages[0].type == PageType.MIXED


def test_legacy_font_text_is_uncertain(legacy_pdf):
    p = analyze(legacy_pdf).pages[0]
    assert p.type == PageType.UNCERTAIN
    assert any("suspicious" in r for r in p.reasons)


@needs_font
def test_invisible_ocr_layer_does_not_make_scan_digital(tmp_path):
    doc = pymupdf.open()
    add_scanned_page(doc, scan_image(["नेपाल"]), hidden_text="gurd i5rsfuq FrRr6 qF{ftF6} " * 5)
    p = analyze(save(doc, tmp_path / "hidden.pdf")).pages[0]
    assert p.type == PageType.SCANNED
    assert p.hidden_text_chars > 50 and p.text_length == 0


def test_blank_page_is_uncertain(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((60, 60), "Page 2", fontsize=11)
    assert analyze(save(doc, tmp_path / "blank.pdf")).pages[0].type == PageType.UNCERTAIN
