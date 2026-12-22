"""Per-document JSON processing report."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from .config import Settings
from .detector import DocumentAnalysis
from .extractors.mixed import PageResult


class PageReport(BaseModel):
    page: int
    type: str
    classification_confidence: float  # heuristic
    classification_reasons: list[str]
    method: str
    quality_score: int  # heuristic 0-100, not a probability
    ocr_confidence: float | None  # Tesseract mean word confidence
    status: str
    preprocessing: str | None
    rotation: int
    warnings: list[str]


class ConversionReport(BaseModel):
    file: str
    output: str
    processed_at: str
    total_pages: int
    digital_pages: int
    scanned_pages: int
    mixed_pages: int
    uncertain_pages: int
    pages_needing_review: list[int]
    ocr_language: str
    dpi: int
    psm: int
    llm_correction: bool
    llm_provider: str | None
    duration_seconds: float
    pages: list[PageReport]
    warnings: list[str]
    errors: list[str]


def build_report(analysis: DocumentAnalysis, results: list[PageResult], s: Settings, output: Path,
                 duration: float, warnings: list[str], errors: list[str]) -> ConversionReport:
    reasons = {p.page: p.reasons for p in analysis.pages}
    pages = [
        PageReport(page=r.page, type=r.type.value, classification_confidence=r.classification_confidence,
                   classification_reasons=reasons[r.page], method=r.method, quality_score=r.quality.score,
                   ocr_confidence=r.ocr_confidence, status=r.quality.status, preprocessing=r.preprocessing,
                   rotation=r.rotation, warnings=r.quality.warnings + r.warnings)
        for r in results
    ]
    return ConversionReport(
        file=analysis.file, output=str(output), processed_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        total_pages=analysis.total_pages, digital_pages=analysis.digital_pages,
        scanned_pages=analysis.scanned_pages, mixed_pages=analysis.mixed_pages,
        uncertain_pages=analysis.uncertain_pages,
        pages_needing_review=[p.page for p in pages if p.status != "OK"],
        ocr_language=s.language, dpi=s.dpi, psm=s.psm, llm_correction=s.llm,
        llm_provider=s.llm_provider if s.llm else None, duration_seconds=round(duration, 2),
        pages=pages, warnings=warnings, errors=errors,
    )


def write_report(report: ConversionReport, path: Path) -> None:
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
