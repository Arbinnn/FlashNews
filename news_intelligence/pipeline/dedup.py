"""Duplicate detection across all sources, before anything is sent to the LLM.

Order of checks: same file URL -> same content hash -> fuzzy (title AND content similar
AND the same numbers in both titles AND dates close). A similar title alone is never
enough: NRB's many deposit-auction notices have near-identical titles and bodies that
differ only in amounts, tenors and dates, and those are separate announcements.
A URL only counts when it identifies one item (NEPSE alerts without a file all
point at the same list page).
The earliest-published document is canonical; the others get `duplicate_of`,
and the canonical document lists every copy in `also_published`.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher

from config.settings import DUP_CONTENT_RATIO, DUP_MAX_DAYS, DUP_TITLE_RATIO

COMPARE_CHARS = 5_000  # fuzzy content comparison uses the start of the cleaned text
DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
BRACKET_SYMBOL = re.compile(r"[(\[]([A-Z][A-Z0-9]{1,9})[)\]]")


def numbers(text: str) -> list[str]:
    """Numbers in a text (Devanagari digits normalized), in order."""
    return re.findall(r"\d+(?:\.\d+)?", text.translate(DEVA_DIGITS).replace(",", ""))


def _days_apart(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    return abs((datetime.fromisoformat(a) - datetime.fromisoformat(b)).total_seconds()) / 86400


def _similar(a: str, b: str, threshold: float) -> bool:
    m = SequenceMatcher(None, a, b, autojunk=False)
    # cheap upper bounds first: most pairs are rejected without the full ratio
    return m.real_quick_ratio() >= threshold and m.quick_ratio() >= threshold and m.ratio() >= threshold


def is_fuzzy_duplicate(a: dict, b: dict) -> bool:
    if _days_apart(a.get("published_at"), b.get("published_at")) > DUP_MAX_DAYS:
        return False
    if numbers(a["title"]) != numbers(b["title"]):  # different amount/date/tenor = different item
        return False
    if BRACKET_SYMBOL.findall(a["title"]) != BRACKET_SYMBOL.findall(b["title"]):  # (EBL) vs (NABIL)
        return False
    if not _similar(a["title"].lower(), b["title"].lower(), DUP_TITLE_RATIO):
        return False
    return _similar(a["cleaned_text"][:COMPARE_CHARS], b["cleaned_text"][:COMPARE_CHARS], DUP_CONTENT_RATIO)


def find_duplicates(docs: list[dict]) -> dict[str, str]:
    """Map duplicate doc_id -> canonical doc_id. Only documents with text are compared."""
    candidates = sorted((d for d in docs if d.get("cleaned_text")),
                        key=lambda d: (d.get("published_at") or "9999", d["doc_id"]))
    url_count = Counter(d["url"] for d in candidates)
    canonical: list[dict] = []
    by_url: dict[str, str] = {}
    by_hash: dict[str, str] = {}
    dup_of: dict[str, str] = {}
    for d in candidates:
        # a file URL identifies one item; a list-page URL shared by many items does not
        unique_url = d["url"] != d["page_url"] or url_count[d["url"]] == 1
        target = (by_url.get(d["url"]) if unique_url else None) or by_hash.get(d["content_hash"])
        if not target:
            target = next((c["doc_id"] for c in canonical if is_fuzzy_duplicate(c, d)), None)
        if target:
            dup_of[d["doc_id"]] = target
            continue
        canonical.append(d)
        if unique_url:
            by_url[d["url"]] = d["doc_id"]
        by_hash[d["content_hash"]] = d["doc_id"]
    return dup_of


def apply_duplicates(docs: list[dict], dup_of: dict[str, str]) -> None:
    """Set duplicate_of / also_published on the document dicts in place."""
    by_id = {d["doc_id"]: d for d in docs}
    for d in docs:
        d["duplicate_of"] = dup_of.get(d["doc_id"])
        d["also_published"] = []
    for dup_id, canon_id in dup_of.items():
        dup = by_id[dup_id]
        by_id[canon_id]["also_published"].append({
            "doc_id": dup_id, "source": dup["source"], "section": dup["section"],
            "url": dup["url"], "page_url": dup["page_url"], "published_at": dup["published_at"]})
