"""PDF -> Markdown via the existing nepali-pdf-converter tool (digital text + Tesseract OCR).

The converter lives in its own project and venv (../nepali-pdf-converter); it is called
through its CLI so its heavy dependencies stay out of this package. Its
`convert-folder` command skips PDFs whose Markdown already exists.
"""
from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from config.settings import PDF_CONVERTER, PDF_WORKERS

log = logging.getLogger(__name__)


@dataclass
class Extracted:
    text: str
    method: str                      # digital | ocr | mixed | html | docx | none
    ocr_confidence: float | None = None
    pages: int | None = None
    pages_needing_review: list[int] = field(default_factory=list)


def convert_section(section_dir: Path, timeout: int = 6 * 3600) -> bool:
    """Convert new PDFs in <section>/pdf into <section>/output. False if the converter failed."""
    pdf_dir = section_dir / "pdf"
    if not any(pdf_dir.glob("*.pdf")):
        return True
    if not PDF_CONVERTER.exists():
        log.error("PDF converter not found at %s (set PDF_CONVERTER)", PDF_CONVERTER)
        return False
    cmd = [str(PDF_CONVERTER), "convert-folder", str(pdf_dir), str(section_dir / "output"),
           "--workers", str(PDF_WORKERS)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    tail = (r.stdout + r.stderr).strip().splitlines()[-3:]
    (log.info if r.returncode == 0 else log.error)("convert %s: %s", section_dir.name, " | ".join(tail))
    return r.returncode == 0


def read_markdown(md: Path) -> Extracted:
    """Text of a converter output plus quality info from its _report.json (if present)."""
    text = md.read_text(encoding="utf-8")
    report = md.with_name(md.stem + "_report.json")
    if not report.exists():
        return Extracted(text=text, method="digital")
    r = json.loads(report.read_text(encoding="utf-8"))
    confs = [p["ocr_confidence"] for p in r.get("pages", []) if p.get("ocr_confidence") is not None]
    scanned = (r.get("scanned_pages") or 0) + (r.get("mixed_pages") or 0)
    method = "digital" if not scanned else "ocr" if not r.get("digital_pages") else "mixed"
    return Extracted(text=text, method=method,
                     ocr_confidence=round(sum(confs) / len(confs), 1) if confs else None,
                     pages=r.get("total_pages"), pages_needing_review=r.get("pages_needing_review") or [])
