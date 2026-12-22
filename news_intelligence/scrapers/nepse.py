"""NEPSE scraper: first page of corporate disclosures and news & alerts.

Opens each page in headless Chrome (the site's own JS gets its API token),
captures the JSON list the page loads and downloads every PDF/image it references.
Images go to image/ and are wrapped into pdf/<stem>.pdf for OCR.
Output: data/raw/nepse/<section>/{items.json, pdf/, image/}
"""
from __future__ import annotations

import logging
import time
import urllib.parse
from collections.abc import Iterator
from typing import Any

from playwright.sync_api import BrowserContext, sync_playwright

from config.settings import RAW_DIR
from extraction.ocr_extractor import IMAGE_EXT, image_to_pdf
from scrapers.common import USER_AGENT, merge_items, safe_name

log = logging.getLogger(__name__)
BASE = "https://nepalstock.com"
# page path -> API endpoint the page loads its list from.
# Both endpoints return the whole archive; the site groups items by id and
# shows 20 rows per page client-side, so the first page = first 20 unique ids.
PAGES = {
    "corporate_disclosures": ("/corporatedisclosures", "/api/nots/news/media/company-news"),
    "news_and_alerts": ("/news-and-alerts", "/api/nots/news/media/news-and-alerts"),
}
ROWS_PER_PAGE = 20
OUT = RAW_DIR / "nepse"


FILE_EXT = (".pdf", *IMAGE_EXT)
MAGIC = {".pdf": b"%PDF", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".png": b"\x89PNG"}


def file_paths(obj: Any) -> Iterator[str]:
    """Yield every string in the JSON tree that points to a PDF or image (schema-agnostic)."""
    if isinstance(obj, dict):
        for v in obj.values():
            yield from file_paths(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from file_paths(v)
    elif isinstance(obj, str) and obj.lower().split("?")[0].endswith(FILE_EXT):
        yield obj


def first_page(items: list[dict], rows: int = ROWS_PER_PAGE) -> list[dict]:
    ids = list(dict.fromkeys(i["id"] for i in items))[:rows]
    return [i for i in items if i["id"] in ids]


def pdf_url(path: str) -> str:
    if path.startswith("http"):
        return path
    # same URL the site's viewFile() opens
    return f"{BASE}/api/nots/security/fetchFiles?fileLocation={urllib.parse.quote(path)}"


def item_key(item: dict) -> tuple:
    return (item["id"], item.get("filePath"))


def scrape_section(ctx: BrowserContext, name: str, path: str, api: str) -> None:
    d = OUT / name
    pg = ctx.new_page()
    with pg.expect_response(lambda r: urllib.parse.urlparse(r.url).path.rstrip("/") == api, timeout=90000) as resp:
        pg.goto(BASE + path, wait_until="networkidle", timeout=90000)
    data = first_page(resp.value.json())
    pg.close()
    merge_items(d / "items.json", data, item_key)

    counts = {"downloaded": 0, "skipped": 0, "failed": 0}
    for p in dict.fromkeys(file_paths(data)):
        fname = safe_name(p)
        ext = "." + fname.rsplit(".", 1)[-1].lower()
        dest = d / ("pdf" if ext == ".pdf" else "image") / fname
        if dest.exists():
            counts["skipped"] += 1
            continue
        body = None
        for attempt in range(3):  # server drops connections now and then
            try:
                r = ctx.request.get(pdf_url(p), headers={"Referer": BASE + path}, timeout=120000)
                body = r.body() if r.ok else None
                break
            except Exception as e:  # noqa: BLE001 - network errors of any kind are retried
                log.warning("retry %d for %s: %s", attempt + 1, p, e.__class__.__name__)
                time.sleep(3)
        if not body or not body.startswith(MAGIC[ext]):
            log.error("download failed: %s", p)
            counts["failed"] += 1
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        if ext in IMAGE_EXT:
            image_to_pdf(dest, d / "pdf" / f"{dest.stem}.pdf")
        counts["downloaded"] += 1
    log.info("nepse/%s: %d items, files %s", name, len(data), counts)


def scrape(sections: list[str] | None = None) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        # ponytail: site cert chain fails verification, hence ignore_https_errors
        ctx = browser.new_context(user_agent=USER_AGENT, ignore_https_errors=True)
        for name, (path, api) in PAGES.items():
            if sections and name not in sections:
                continue
            try:
                scrape_section(ctx, name, path, api)
            except Exception:  # one section failing must not stop the others
                log.exception("nepse/%s scrape failed", name)
        browser.close()
