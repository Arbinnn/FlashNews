import json

import pymupdf
import pytest

from conftest import NEP_LINES, needs_font, needs_tesseract
from nepali_pdf.batch import convert_file, convert_folder
from nepali_pdf.config import Settings
from nepali_pdf.detector import analyze
from nepali_pdf.extractors.mixed import merge_rects, process_page

pytestmark = [needs_tesseract, needs_font]


def test_mixed_document_keeps_order_and_methods(mixed_doc_pdf, tmp_path):
    out = tmp_path / "out" / "mixed_doc.md"
    r = convert_file(mixed_doc_pdf, out, Settings())
    assert [p.method for p in r.pages] == ["pymupdf4llm", "tesseract", "pymupdf4llm"]
    md = out.read_text()
    assert md.index("<!-- PAGE 1 -->") < md.index("<!-- PAGE 2 -->") < md.index("<!-- PAGE 3 -->")
    page2 = md.split("<!-- PAGE 2 -->")[1].split("<!-- PAGE 3 -->")[0]
    assert "लाभांश" in page2
    assert sorted(p.name for p in (tmp_path / "out" / "mixed_doc_raw").iterdir()) == \
        ["page_001.txt", "page_002.txt", "page_003.txt"]
    report = json.loads((tmp_path / "out" / "mixed_doc_report.json").read_text())
    assert report["total_pages"] == 3 and report["ocr_language"] == "nep+eng"

    with pytest.raises(FileExistsError):  # never overwrite silently
        convert_file(mixed_doc_pdf, out, Settings())
    convert_file(mixed_doc_pdf, out, Settings(overwrite=True))


def test_mixed_page_ocrs_only_the_image_region(mixed_page_pdf):
    info = analyze(mixed_page_pdf).pages[0]
    with pymupdf.open(mixed_page_pdf) as doc:
        r = process_page(doc, info, Settings())
    assert r.method == "pymupdf + tesseract regions"
    assert r.markdown.count("Swabalamban Laghubitta") == 1  # digital header, not duplicated
    assert r.markdown.index("Swabalamban") < r.markdown.index("नेपाल")  # reading order
    assert "लाभांश" in r.markdown


def test_legacy_font_page_is_not_silently_passed(legacy_pdf):
    info = analyze(legacy_pdf).pages[0]
    with pymupdf.open(legacy_pdf) as doc:
        r = process_page(doc, info, Settings())
    assert r.quality.status != "OK"
    assert any("compared" in w for w in r.warnings)


def test_merge_rects():
    a, b, c = pymupdf.Rect(0, 0, 10, 10), pymupdf.Rect(5, 5, 20, 20), pymupdf.Rect(50, 50, 60, 60)
    assert sorted(merge_rects([a, b, c]), key=lambda r: r.x0) == [pymupdf.Rect(0, 0, 20, 20), c]


def test_batch_continues_after_a_bad_pdf(tmp_path, digital_pdf):
    src = tmp_path / "in"
    src.mkdir()
    (src / "good.pdf").write_bytes(digital_pdf.read_bytes())
    (src / "broken.pdf").write_bytes(b"not a pdf")
    summary = convert_folder(src, tmp_path / "md", Settings(), workers=1)
    assert (summary["ok"], summary["failed"]) == (1, 1)
    assert (tmp_path / "md" / "good.md").exists()
    assert convert_folder(src, tmp_path / "md", Settings(), workers=1)["skipped"] == 1
