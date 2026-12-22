import numpy as np
import pymupdf
import pytest

from conftest import add_scanned_page, needs_font, needs_tesseract, save, scan_image
from nepali_pdf.config import Preprocessing, Settings
from nepali_pdf.extractors import ocr
from nepali_pdf.quality import DEVA, assess

pytestmark = [needs_tesseract, needs_font]


def test_check_tesseract():
    ocr.check_tesseract("nep+eng")
    with pytest.raises(RuntimeError, match="tesseract-ocr-xyz"):
        ocr.check_tesseract("nep+xyz")


def test_scanned_nepali_and_english(scanned_pdf):
    with pymupdf.open(scanned_pdf) as doc:
        r = ocr.ocr_page(doc[0], Settings())
    assert "नेपाल" in r.text and "लाभांश" in r.text
    assert "Stock Exchange" in r.text  # English kept, not translated
    assert len(DEVA.findall(r.text)) > 50
    assert r.confidence and r.confidence > 70


def test_upside_down_scan_is_rotated(tmp_path):
    doc = pymupdf.open()
    add_scanned_page(doc, scan_image(["नेपाल स्टक एक्सचेञ्ज लिमिटेड", "विषय: लाभांश घोषणा सम्बन्धमा"] * 3,
                                     rotate180=True))
    with pymupdf.open(save(doc, tmp_path / "flipped.pdf")) as d:
        r = ocr.ocr_page(d[0], Settings())
    assert r.rotation == 180
    assert "नेपाल" in r.text


def test_preprocessing_modes_keep_a_grayscale_image():
    gray = np.full((400, 600), 255, np.uint8)
    gray[100:120, 50:550] = 0
    for mode in Preprocessing:
        out = ocr.preprocess(gray, mode)
        assert out.ndim == 2 and out.dtype == np.uint8
    assert set(np.unique(ocr.preprocess(gray, Preprocessing.AGGRESSIVE))) <= {0, 255}
    assert ocr.choose_mode(gray) == Preprocessing.LIGHT


def test_skew_estimate():
    img = np.full((800, 800), 255, np.uint8)
    for y in range(100, 700, 40):
        img[y:y + 8, 100:700] = 0
    m = ocr.cv2.getRotationMatrix2D((400, 400), 3.0, 1.0)
    skewed = ocr.cv2.warpAffine(img, m, (800, 800), borderValue=255)
    assert abs(ocr.estimate_skew(skewed) + 3.0) <= 0.5


def test_poor_quality_scan_gets_scored_and_flagged(tmp_path):
    doc = pymupdf.open()
    add_scanned_page(doc, scan_image(["नेपाल स्टक एक्सचेञ्ज"], dpi=40, noise=90))
    with pymupdf.open(save(doc, tmp_path / "poor.pdf")) as d:
        r = ocr.ocr_page(d[0], Settings())
    q = assess(r.text, ocr_confidence=r.confidence)
    assert 0 <= q.score <= 100
    assert r.preprocessing == "standard"  # noisy image -> stronger cleanup chosen automatically
    assert q.status != "OK"
