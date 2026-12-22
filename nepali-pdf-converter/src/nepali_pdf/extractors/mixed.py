"""Per-page dispatch: pick the extraction method for each page's type, and handle
MIXED pages (digital text + OCR of image regions without duplicating text)."""
from __future__ import annotations

import re

import pymupdf
from pydantic import BaseModel

from ..config import Settings
from ..detector import PageInfo, PageType, image_rects, visible_blocks
from ..formatter import ocr_to_markdown
from ..quality import QualityResult, assess
from .digital import extract_digital
from .ocr import ocr_page

MIN_REGION_CONFIDENCE = 50  # region OCR below this is usually a logo/photo/stamp: kept in raw only


class PageResult(BaseModel):
    page: int
    type: PageType
    classification_confidence: float
    method: str
    markdown: str
    raw_text: str  # unformatted extraction / raw OCR output, never discarded
    quality: QualityResult
    ocr_confidence: float | None = None
    preprocessing: str | None = None
    rotation: int = 0
    warnings: list[str] = []


def _result(info: PageInfo, method: str, markdown: str, raw: str, s: Settings, *,
            conf: float | None = None, preprocessing: str | None = None, rotation: int = 0,
            expected_chars: int | None = None) -> PageResult:
    q = assess(markdown, threshold=s.review_threshold, ocr_confidence=conf, expected_chars=expected_chars)
    return PageResult(page=info.page, type=info.type, classification_confidence=info.classification_confidence,
                      method=method, markdown=markdown, raw_text=raw, quality=q, ocr_confidence=conf,
                      preprocessing=preprocessing, rotation=rotation)


def _digital(doc: pymupdf.Document, info: PageInfo, s: Settings, first: bool, last: bool) -> PageResult:
    page = doc[info.page - 1]
    raw = "\n\n".join(t for _, t in visible_blocks(page)[0])
    md = extract_digital(doc, info.page - 1, keep_header=first, keep_footer=last)
    r = _result(info, "pymupdf4llm", md, raw, s)
    if info.legacy_fonts and r.quality.score > 30:
        # the text is Latin codes for legacy-font glyphs, whatever the heuristics say
        r.quality.score = 30
        r.quality.status = "REVIEW_RECOMMENDED"
        r.quality.warnings.append(f"legacy font encoding ({', '.join(info.legacy_fonts)}): digital text is not Unicode")
    return r


def _ocr(doc: pymupdf.Document, info: PageInfo, s: Settings) -> PageResult:
    o = ocr_page(doc[info.page - 1], s)
    return _result(info, "tesseract", ocr_to_markdown(o.lines), o.text, s, conf=o.confidence,
                   preprocessing=o.preprocessing, rotation=o.rotation)


def merge_rects(rects: list[pymupdf.Rect]) -> list[pymupdf.Rect]:
    """Union overlapping rectangles so overlapping images are OCRed once."""
    rects = [pymupdf.Rect(r) for r in rects]
    merged = True
    while merged:
        merged = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                if rects[i].intersects(rects[j]):
                    rects[i] |= rects.pop(j)
                    merged = True
                    break
            if merged:
                break
    return rects


def _mixed(doc: pymupdf.Document, info: PageInfo, s: Settings) -> PageResult:
    page = doc[info.page - 1]
    blocks, _ = visible_blocks(page)
    area = abs(page.rect)
    regions = merge_rects([r for r in image_rects(page) if abs(r) / area >= s.min_region_area])

    items: list[tuple[float, float, str]] = [(r.y0, r.x0, " ".join(t.split("\n"))) for r, t in blocks]
    raw = ["\n".join(t for _, t in blocks)]
    confs, warnings = [], []
    for region in regions:
        inside = sum(len(re.sub(r"\s", "", t)) for r, t in blocks if r.intersects(region))
        if inside >= s.min_text_chars:
            continue  # the region already has a digital text layer: do not OCR it again
        o = ocr_page(page, s, clip=region)
        raw.append(f"[OCR region {tuple(round(v) for v in region)}]\n{o.text}")
        if o.confidence is not None and o.confidence >= MIN_REGION_CONFIDENCE and len(o.text.strip()) >= 3:
            items.append((region.y0, region.x0, ocr_to_markdown(o.lines)))
            confs.append(o.confidence)
        elif o.text.strip():
            warnings.append(f"low-confidence OCR region at y={region.y0:.0f} left out of Markdown (see raw)")
    items.sort(key=lambda it: (round(it[0]), it[1]))
    md = "\n\n".join(t for _, _, t in items if t.strip())
    r = _result(info, "pymupdf + tesseract regions", md, "\n\n".join(raw), s,
                conf=round(sum(confs) / len(confs), 1) if confs else None)
    r.warnings += warnings
    return r


def process_page(doc: pymupdf.Document, info: PageInfo, s: Settings, *, first: bool = True,
                 last: bool = True) -> PageResult:
    if info.type == PageType.SCANNED:
        return _ocr(doc, info, s)
    if info.type == PageType.MIXED:
        return _mixed(doc, info, s)

    candidates = []
    if info.text_length:
        candidates.append(_digital(doc, info, s, first, last))
    # DIGITAL: OCR only when the extracted text fails the quality check
    if info.type == PageType.UNCERTAIN or not candidates or candidates[0].quality.score < s.review_threshold:
        candidates.append(_ocr(doc, info, s))
    best = max(candidates, key=lambda r: r.quality.score)  # ties keep the digital text
    if len(candidates) > 1:
        other = candidates[1] if best is candidates[0] else candidates[0]
        best.warnings.append(f"compared {other.method} (score {other.quality.score}) and "
                             f"{best.method} (score {best.quality.score}); kept {best.method}")
    return best
