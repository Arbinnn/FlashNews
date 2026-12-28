"""DoED and MoF scraper: latest items of two Nepal government sites built on the same CMS (GIWMS).

Sections:
  doed/notices          https://doed.gov.np/category/notice/                 (सूचना)
  mof/press_releases    https://mof.gov.np/category/press-release-budget/    (प्रेस विज्ञप्ति)

Each list page shows 10 cards (title, Bikram Sambat date, link to /content/<id>/...).
The first LIMIT cards are taken, walking ?page=2, 3... as needed. A detail page embeds
its document as `var pdf = '<url>'`; that PDF goes to pdf/. Body text, if any, goes to
output/<stem>.md when there is no PDF.

Re-runs: an item whose page_url is already in items.json (and whose file is on disk)
is not fetched again; only new items are fetched and downloaded.

mof.gov.np sends only its leaf certificate, so requests verifies it against certifi plus
the missing GeoTrust intermediate (scrapers/certs/). Verification stays on.
Output: data/raw/<doed|mof>/<section>/{items.json, pdf/, output/}
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import time
from datetime import timedelta
from pathlib import Path

import certifi
import nepali_datetime
import requests

from config.settings import RAW_DIR, ROOT
from extraction.html_extractor import html_to_text, text_of
from scrapers.common import make_session, merge_items, safe_name
from scrapers.sebon import download

log = logging.getLogger(__name__)
SITES = {
    "doed": ("https://doed.gov.np", {"notices": "/category/notice/"}),
    "mof": ("https://mof.gov.np", {"press_releases": "/category/press-release-budget/"}),
}
LIMIT = 18
PAUSE = 1.0  # seconds between requests: be polite to the server
CA_BUNDLE = ROOT / ".cache" / "giwms_ca_bundle.pem"
EXTRA_CA = Path(__file__).parent / "certs" / "geotrust_tls_rsa_ca_g1.pem"
BS_MONTHS = ["बैशाख", "जेठ", "असार", "साउन", "भदौ", "असोज", "कार्तिक", "मंसिर", "पुष", "माघ", "फागुन", "चैत"]
BS_ALIASES = {"वैशाख": 1, "बैसाख": 1, "जेष्ठ": 2, "आषाढ": 3, "श्रावण": 4, "भाद्र": 5,
              "आश्विन": 6, "असोज": 6, "कात्तिक": 7, "मङ्सिर": 8, "मार्ग": 8, "पौष": 9, "पूस": 9,
              "फाल्गुन": 11, "चैत्र": 12}
DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")


def session() -> requests.Session:
    s = make_session()
    if not CA_BUNDLE.exists():
        CA_BUNDLE.parent.mkdir(parents=True, exist_ok=True)
        CA_BUNDLE.write_text(Path(certifi.where()).read_text() + EXTRA_CA.read_text())
    s.verify = str(CA_BUNDLE)
    return s


def bs_to_iso(value: str) -> str | None:
    """'२५ मंसिर, २०८३' -> '2026-12-11' (AD). None if the text is not a BS date."""
    m = re.fullmatch(r"(\S+)\s+(\S+?),?\s+(\S+)", value.translate(DEVANAGARI).strip())
    if not m:
        return None
    day, month, year = m.groups()
    month_no = BS_MONTHS.index(month) + 1 if month in BS_MONTHS else BS_ALIASES.get(month)
    if not (month_no and day.isdigit() and year.isdigit()):
        return None
    # ponytail: day counted from the 1st, so "30 मंसिर" in a 29-day month rolls into पुष.
    # The sites' CMS and calendar tables disagree on 2083 month lengths; ±1 day at month ends.
    first = nepali_datetime.date(int(year), month_no, 1).to_datetime_date()
    return (first + timedelta(days=int(day) - 1)).isoformat()


def parse_list(page: str, base: str) -> list[dict]:
    """Cards of the category grid: title, BS date, detail page URL."""
    grid = page[page.find('class="category-1-grid"'):page.find('class="pagination"')]
    cards = []
    for card in grid.split('class="grid__card"')[1:]:
        title = re.search(r'class="card__title">\s*<a href="\s*([^"]+?)\s*">(.*?)</a>', card, re.S)
        date = re.search(r'fa-clock"></i>(.*?)</p>', card, re.S)
        if title:
            cards.append({"page_url": base + title.group(1), "title": text_of(title.group(2)),
                          "date_bs": text_of(date.group(1)) if date else None})
    return cards


def parse_detail(page: str) -> tuple[list[str], str]:
    """PDF URLs embedded in a detail page, and its body text."""
    i = page.find('class="details__desc"')
    body = page[i:page.find('class="detail__related-news', i)].split(">", 1)[-1] if i >= 0 else ""
    pdfs = [html.unescape(u) for u in re.findall(r"var pdf\s*=\s*'([^']+)'", page)]
    pdfs += [u for u in map(html.unescape, re.findall(r'href="([^"]+\.pdf)"', body, re.I)) if u not in pdfs]
    return pdfs, html_to_text(body)


def fetch_item(s: requests.Session, d: Path, card: dict) -> dict:
    item = dict(card, date=bs_to_iso(card["date_bs"] or ""))
    time.sleep(PAUSE)
    pdfs, body = parse_detail(s.get(card["page_url"], timeout=60).text)
    if len(pdfs) > 1:
        log.warning("%s has %d PDFs, keeping the first", card["page_url"], len(pdfs))
    if pdfs:
        dest = d / "pdf" / safe_name(pdfs[0])
        item.update(file_url=pdfs[0], file=str(dest.relative_to(d)), type="pdf")
        download(s, pdfs[0], dest)
    elif body:
        md = d / "output" / f"page_{hashlib.sha1(card['page_url'].encode()).hexdigest()[:10]}.md"
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(f"{card['title']}\n\n{body}", encoding="utf-8")
        item.update(file=str(md.relative_to(d)), type="html")
    return item


def scrape_section(s: requests.Session, source: str, name: str, base: str, path: str) -> None:
    d = RAW_DIR / source / name
    items_file = d / "items.json"
    known = {i["page_url"]: i for i in json.loads(items_file.read_text(encoding="utf-8"))} \
        if items_file.exists() else {}
    cards, page = [], 1
    while len(cards) < LIMIT:
        got = parse_list(s.get(f"{base}{path}?page={page}", timeout=60).text, base)
        if not got:
            break
        cards += got
        page += 1
        time.sleep(PAUSE)
    items, counts = [], {"new": 0, "existing": 0, "failed": 0}
    for card in cards[:LIMIT]:
        old = known.get(card["page_url"])
        if old and not old.get("error") and (not old.get("file") or (d / old["file"]).exists()):
            items.append(old)
            counts["existing"] += 1
            continue
        try:
            items.append(fetch_item(s, d, card))
            counts["new"] += 1
        except Exception as e:  # one bad item must not stop the rest
            items.append(dict(card, date=bs_to_iso(card["date_bs"] or ""), error=str(e)))
            counts["failed"] += 1
            log.error("%s/%s item failed %s: %s", source, name, card["page_url"], e)
    merge_items(items_file, items, lambda i: i["page_url"])
    log.info("%s/%s: %d items, %s", source, name, len(items), counts)


def scrape(source: str, sections: list[str] | None = None) -> None:
    s = session()
    base, paths = SITES[source]
    for name, path in paths.items():
        if sections and name not in sections:
            continue
        try:
            scrape_section(s, source, name, base, path)
        except Exception:  # one section failing must not stop the others
            log.exception("%s/%s scrape failed", source, name)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for src in SITES:
        scrape(src)
