"""Turn each source's raw items.json into unified Document dicts.

Document fields (all sources):
  doc_id, source, section, title, published_at, published_precision, url, page_url,
  document_type, language, files, symbol_hint, raw_ref,
  original_text, cleaned_text, content_hash, extraction{method, ocr_confidence, pages, pages_needing_review},
  status ("extracted" | "unsupported_format" | "no_text")
Pipeline state (relevance, analysis, duplicate_of, ...) is added later by the runner.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path

from config.settings import RAW_DIR
from config.sources import SECTIONS, document_type
from extraction.cleaner import clean_text, content_hash, detect_language, to_iso
from extraction.html_extractor import html_to_text
from extraction.pdf_extractor import Extracted, read_markdown
from scrapers.common import safe_name
from scrapers.nepse import BASE as NEPSE_BASE, PAGES as NEPSE_PAGES, pdf_url as nepse_file_url

log = logging.getLogger(__name__)
SYMBOL_IN_TITLE = re.compile(r"\(([A-Z][A-Z0-9]{1,9})\)|\[([A-Z][A-Z0-9]{1,9})\]")
UNSUPPORTED = {".xls", ".xlsx"}


def make_id(source: str, section: str, key: str) -> str:
    return hashlib.sha1(f"{source}|{section}|{key}".encode()).hexdigest()[:16]


def _text_for_file(section_dir: Path, rel: str | None) -> tuple[Extracted | None, str]:
    """Extracted text of one downloaded file. Returns (extracted or None, reason)."""
    if not rel:
        return None, "no_file"
    path = section_dir / rel
    if path.suffix.lower() in UNSUPPORTED:
        return None, "unsupported_format"
    md = path if path.suffix == ".md" else section_dir / "output" / f"{path.stem}.md"
    if not md.exists():
        return None, "not_converted"
    ex = read_markdown(md)
    if path.suffix == ".md":
        ex.method = "html"
    elif path.suffix.lower() == ".docx":
        ex.method = "docx"
    return ex, "ok"


def _status(cleaned: str, extracted: list[Extracted], reasons: list[str]) -> str:
    """'extracted' when there is text to analyse. An item whose file could not be read
    (Excel, not yet converted) is not analysed from its title alone."""
    if not cleaned:
        return "no_text"
    expected = [r for r in reasons if r != "no_file"]
    if expected and not extracted:
        return "unsupported_format" if "unsupported_format" in expected else "not_converted"
    return "extracted"


def _finish(doc: dict, body: str, extracted: list[Extracted], reasons: list[str]) -> dict:
    parts = [body] + [e.text for e in extracted]
    original = "\n\n".join(p.strip() for p in parts if p and p.strip())
    cleaned = clean_text(original)
    confs = [e.ocr_confidence for e in extracted if e.ocr_confidence is not None]
    methods = sorted({e.method for e in extracted} | ({"html"} if body.strip() else set()))
    doc.update(
        document_type=document_type(doc["source"], doc["section"], doc["title"]),
        language=detect_language(cleaned or doc["title"]),
        original_text=original,
        cleaned_text=cleaned,
        content_hash=content_hash(cleaned) if cleaned else None,
        extraction={
            "method": "+".join(methods) or "none",
            "ocr_confidence": min(confs) if confs else None,
            "pages": sum(e.pages or 0 for e in extracted) or None,
            "pages_needing_review": sorted({p for e in extracted for p in e.pages_needing_review}),
            "file_notes": [r for r in reasons if r != "ok"],
        },
        status=_status(cleaned, extracted, reasons),
    )
    return doc


def _base(source: str, section: str, key: str, title: str, date: str | None,
          url: str, page_url: str, raw_ref: dict) -> dict:
    published, precision = to_iso(date)
    return {"doc_id": make_id(source, section, key), "source": source, "section": section,
            "title": re.sub(r"\s+", " ", title or "").strip(), "published_at": published,
            "published_precision": precision, "url": url, "page_url": page_url,
            "files": [], "symbol_hint": None, "raw_ref": raw_ref}


# --- NEPSE ----------------------------------------------------------------------
def nepse_documents(section: str) -> Iterator[dict]:
    d = RAW_DIR / "nepse" / section
    items = json.loads((d / "items.json").read_text(encoding="utf-8"))
    by_id: dict = {}
    for item in items:  # one announcement can span several rows (one per attachment)
        by_id.setdefault(item["id"], []).append(item)
    page = NEPSE_BASE + NEPSE_PAGES[section][0]
    for ann_id, rows in by_id.items():
        first = rows[0]
        title = first.get("newsHeadline") or first.get("messageTitle") or ""
        files = [r["filePath"] for r in rows if r.get("filePath")]
        doc = _base("nepse", section, str(ann_id), title,
                    first.get("publishedDate") or first.get("addedDate") or first.get("approvedDate"),
                    nepse_file_url(files[0]) if files else page, page,
                    {"items_file": f"raw/nepse/{section}/items.json", "id": ann_id})
        m = SYMBOL_IN_TITLE.search(title)
        doc["symbol_hint"] = first.get("symbol") or (m and (m.group(1) or m.group(2)))
        extracted, reasons = [], []
        for fp in files:
            name = safe_name(fp)
            rel = f"pdf/{name}" if name.lower().endswith(".pdf") else f"image/{name}"
            doc["files"].append(rel)
            ex, why = _text_for_file(d, rel)
            reasons.append(why)
            if ex:
                extracted.append(ex)
        body = html_to_text(first.get("newsBody") or first.get("messageBody"))
        yield _finish(doc, f"{title}\n{body}", extracted, reasons)


# --- NRB, DoED, MoF: one file per item --------------------------------------------
def nrb_documents(section: str, source: str = "nrb") -> Iterator[dict]:
    d = RAW_DIR / source / section
    for item in json.loads((d / "items.json").read_text(encoding="utf-8")):
        doc = _base(source, section, item["page_url"], item["title"], item.get("date"),
                    item.get("file_url") or item["page_url"], item["page_url"],
                    {"items_file": f"raw/{source}/{section}/items.json", "page_url": item["page_url"]})
        rel = item.get("file")
        if rel:
            doc["files"].append(rel)
        ex, why = _text_for_file(d, rel)
        yield _finish(doc, item["title"], [ex] if ex else [], [why])


# --- SEBON ------------------------------------------------------------------------
def sebon_documents(section: str) -> Iterator[dict]:
    d = RAW_DIR / "sebon" / section
    items = json.loads((d / "items.json").read_text(encoding="utf-8"))
    attachments: dict[str, list[dict]] = {}
    for item in items:  # files linked inside a news article belong to that article
        if item.get("lang") == "attachment":
            attachments.setdefault(item["page_url"], []).append(item)
    for item in items:
        if item.get("lang") == "attachment":
            continue
        key = item["page_url"] if item.get("type") == "news" else f"{item['page_url']}|{item.get('file_url')}"
        doc = _base("sebon", section, key, item["title"], item.get("date"),
                    item.get("file_url") or item["page_url"], item["page_url"],
                    {"items_file": f"raw/sebon/{section}/items.json", "key": key})
        extracted, reasons = [], []
        for part in [item] + attachments.get(item["page_url"], []) * (item.get("type") == "news"):
            if part.get("file"):
                doc["files"].append(part["file"])
            ex, why = _text_for_file(d, part.get("file"))
            reasons.append(why)
            if ex:
                extracted.append(ex)
        yield _finish(doc, item["title"] if item.get("type") != "news" else "", extracted, reasons)


ADAPTERS = {"nepse": nepse_documents, "nrb": nrb_documents, "sebon": sebon_documents,
            "doed": lambda s: nrb_documents(s, "doed"), "mof": lambda s: nrb_documents(s, "mof")}


def build_documents(source: str) -> Iterator[dict]:
    for section in SECTIONS[source]:
        if not (RAW_DIR / source / section / "items.json").exists():
            continue
        try:
            yield from ADAPTERS[source](section)
        except Exception:  # a broken section must not stop the others
            log.exception("building documents failed for %s/%s", source, section)
