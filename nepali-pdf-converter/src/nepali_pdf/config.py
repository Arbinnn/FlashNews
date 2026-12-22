"""Settings shared by every stage. All thresholds are heuristics: tune them here."""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Preprocessing(str, Enum):
    AUTO = "auto"  # LIGHT for clean images, STANDARD for noisy ones
    NONE = "none"
    LIGHT = "light"
    STANDARD = "standard"
    AGGRESSIVE = "aggressive"


class Settings(BaseModel):
    # OCR
    language: str = "nep+eng"
    dpi: int = Field(300, ge=72, le=1200)
    psm: int = Field(3, ge=0, le=13)  # Tesseract page segmentation mode
    preprocessing: Preprocessing = Preprocessing.AUTO
    ocr_timeout: int = Field(180, ge=0)  # seconds per page/region, 0 = no limit
    auto_rotate: bool = True  # detect pages scanned sideways/upside down (Tesseract OSD)

    # Page classification
    min_text_chars: int = 50  # fewer visible non-space chars = "almost no text"
    scan_coverage: float = 0.6  # one image this big (share of page) = scanned background
    mixed_coverage: float = 0.3  # real text plus images this big = MIXED
    suspicious_ratio: float = 0.2  # share of corrupt/legacy-looking tokens = UNCERTAIN
    min_region_area: float = 0.05  # smaller images are not OCRed on MIXED pages

    # Quality
    review_threshold: int = Field(60, ge=0, le=100)

    # Output
    page_separators: bool = True
    write_report: bool = True
    write_raw: bool = True
    overwrite: bool = False

    # Optional LLM stage
    llm: bool = False
    llm_provider: str = "anthropic"
