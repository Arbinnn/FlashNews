"""Normalize extracted text for the LLM; the original text is always kept separately."""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime

from config.settings import NPT

DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
DEVANAGARI = re.compile(r"[\u0900-\u097F]")
LATIN = re.compile(r"[A-Za-z]")
# Lines that carry no content: office addresses, phone/fax/email footers, OCR noise.
BOILERPLATE = re.compile(
    r"(post box|पोष्ट बक्स|फोन नं|phone:|fax|फ्याक्स|toll free|टोल फ्रि|e-?mail:|ईमेल|इमेल|website:|वेबसाइट|वेभसाइट)",
    re.I)
PAGE_MARKER = re.compile(r"<!--.*?-->", re.S)


def clean_text(text: str) -> str:
    """Drop page markers, footers and repeated lines; collapse whitespace. Keeps figures and language."""
    text = PAGE_MARKER.sub("\n", text)
    text = text.replace("\u00ad", "").replace("\u200b", "")  # soft hyphen, zero-width space
    seen: set[str] = set()
    out: list[str] = []
    for raw in text.splitlines():
        line = re.sub(r"[ \t\u00a0]+", " ", raw).strip()
        if not line:
            if out and out[-1]:
                out.append("")
            continue
        if len(BOILERPLATE.findall(line)) >= 2:  # footer lines list several contact fields
            continue
        key = re.sub(r"\W+", "", line.lower())
        if len(key) > 20 and key in seen:  # repeated headers/footers across pages
            continue
        seen.add(key)
        if len(re.sub(r"[\W_]", "", line)) < 2:  # lone symbols / OCR specks
            continue
        out.append(line)
    return "\n".join(out).strip()


def content_hash(cleaned: str) -> str:
    """Hash that ignores whitespace, punctuation and digit script, for duplicate detection."""
    norm = re.sub(r"[\W_]+", "", cleaned.translate(DEVA_DIGITS).lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def detect_language(text: str) -> str:
    """'ne', 'en' or 'mixed' by share of Devanagari among letters."""
    deva, latin = len(DEVANAGARI.findall(text)), len(LATIN.findall(text))
    if deva + latin == 0:
        return "en"
    share = deva / (deva + latin)
    return "ne" if share >= 0.7 else "en" if share <= 0.3 else "mixed"


def to_iso(value: str | None) -> tuple[str | None, str | None]:
    """Normalize a source date to ISO 8601 in Nepal time. Returns (iso, precision 'second'|'day')."""
    if not value:
        return None, None
    value = value.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        d = date.fromisoformat(value)
        return datetime(d.year, d.month, d.day, tzinfo=NPT).isoformat(), "day"
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    dt = dt.replace(tzinfo=NPT) if dt.tzinfo is None else dt.astimezone(NPT)  # NEPSE times are local
    return dt.isoformat(timespec="seconds"), "second"


def bs_year(iso_date: str) -> int:
    """Approximate Bikram Sambat year of an AD date (new year ~ April 14)."""
    d = date.fromisoformat(iso_date[:10])
    return d.year + (57 if (d.month, d.day) >= (4, 14) else 56)
