"""NEPSE symbol lookup against data/reference/nepse_listed_securities.json (read-only).

Two jobs:
  candidates(doc) - symbols that are plausibly mentioned in a document, given to the LLM
                    so it picks from real symbols instead of inventing them.
  lookup(symbol)  - the reference row for a symbol, or None; the validator rejects any
                    symbol that is not in the file, and company names always come from here.
"""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from functools import lru_cache

from config.settings import REFERENCE_FILE

# words that carry no identity in company names
STOPWORDS = {"limited", "ltd", "company", "co", "the", "of", "and", "nepal", "pvt", "private",
             "bittiya", "sanstha", "laghubitta", "bank", "bikas", "development", "power",
             "hydropower", "hydro", "insurance", "finance", "fund", "scheme", "mutual",
             "debenture", "plc", "public"}
DEBENTURE = "Non-Convertible Debentures"


@lru_cache(maxsize=1)
def _reference() -> dict:
    return json.loads(REFERENCE_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def reference_rows() -> tuple[dict, ...]:
    return tuple(_reference()["rows"])


def sector_profiles() -> dict[str, dict]:
    """Per sector: a summary and what moves it (fuel prices, interest rates...)."""
    return _reference().get("sector_profiles", {})


@lru_cache(maxsize=1)
def _by_symbol() -> dict[str, dict]:
    return {r["Symbol"]: r for r in reference_rows()}


def lookup(symbol: str) -> dict | None:
    return _by_symbol().get((symbol or "").strip().upper())


def _tokens(name: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", name.lower()) if t not in STOPWORDS and len(t) > 2]


def _name_matches(text_low: str, row: dict) -> bool:
    """Company name appears in the text: full name, or all its distinctive words in order."""
    name = row["Name"].lower()
    if name in text_low:
        return True
    toks = _tokens(name)
    if len(toks) < 2:  # one distinctive word ('National', 'Sanima') matches too much: full name only
        return False
    return re.search(r"\b" + r"\W+(?:\w+\W+){0,2}".join(map(re.escape, toks)) + r"\b", text_low) is not None


def candidates(doc: dict, limit: int = 25) -> list[dict]:
    """Reference rows plausibly referred to by the document (best first, deduplicated).

    Signals: the source's own symbol field, '(SYM)' / '[SYM]' in the title, exact
    upper-case symbol tokens in the text, and company-name matches (English names;
    Nepali-only documents are left to the LLM with this list as the only allowed set).
    """
    text = f"{doc.get('title', '')}\n{doc.get('cleaned_text', '')[:20000]}"
    found: dict[str, str] = {}

    def add(sym: str, why: str) -> None:
        if lookup(sym) and sym not in found:
            found[sym] = why

    if doc.get("symbol_hint"):
        add(doc["symbol_hint"].upper(), "source symbol field")
    for m in re.finditer(r"[(\[]([A-Z][A-Z0-9]{1,9})[)\]]", text):
        add(m.group(1), "symbol in brackets")
    tokens = set(re.findall(r"\b[A-Z][A-Z0-9]{2,9}\b", text))
    for sym in sorted(tokens & set(_by_symbol())):
        if len(sym) >= 4:  # 3-letter tokens (NRB, IPO, CEO...) collide with real symbols too often
            add(sym, "symbol token in text")
    low = text.lower()
    for row in reference_rows():
        if row["Instrument"] != DEBENTURE and _name_matches(low, row):
            add(row["Symbol"], "company name in text")
    return [{"symbol": s, "company_name": lookup(s)["Name"], "sector": lookup(s)["Sector"],
             "instrument": lookup(s)["Instrument"], "description": lookup(s).get("Description", ""),
             "matched_by": why} for s, why in list(found.items())[:limit]]


def best_name_match(name: str, min_ratio: float = 0.85) -> dict | None:
    """Closest listed company for a free-text name, or None if nothing is close enough."""
    best, score = None, 0.0
    for row in reference_rows():
        r = SequenceMatcher(None, name.lower(), row["Name"].lower()).ratio()
        if r > score:
            best, score = row, r
    return best if score >= min_ratio else None
