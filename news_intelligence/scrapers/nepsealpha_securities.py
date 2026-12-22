"""Scrape the "Nepal Stock Exchange Data" table from https://nepsealpha.com/traded-stocks.

Filters used: All Sectors, Active, All Instruments (change FILTERS below).
Output: data/raw/nepsealpha/nepse_listed_securities_<YYYY-MM-DD>.json (all rows, every page).
The pipeline's reference file (data/reference/nepse_listed_securities.json) is never
overwritten by this scraper; replace it by hand after reviewing a fresh snapshot.

The site sits behind a Cloudflare "verify you are human" check, so this opens a
visible Chrome window. If the check appears, tick it yourself; the script waits.
The Chrome profile is kept in .cache/nepsealpha_chrome_profile, so later runs usually skip the check.
(That folder holds the site's cookies: don't share it.)

Usage: .venv/bin/python main.py --refresh-securities
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime

from playwright.sync_api import sync_playwright

from config.settings import BROWSER_PROFILE, NPT, RAW_DIR

log = logging.getLogger(__name__)

URL = "https://nepsealpha.com/traded-stocks"
PROFILE = BROWSER_PROFILE
OUT_DIR = RAW_DIR / "nepsealpha"
TABLE = "#DataTables_Table_1"  # the table under "Nepal Stock Exchange Data"
# The tab's three filter dropdowns, in page order: sector, status, instrument.
FILTERS = {"sector": "", "status": "A", "instrument": ""}  # "" = All, "A" = Active


def total_entries(info_text: str) -> int:
    """'Showing 1 to 100 of 284 entries' -> 284 (DataTables info line)."""
    m = re.search(r"of ([\d,]+) entries", info_text)
    return int(m.group(1).replace(",", "")) if m else 0


def scrape() -> None:
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE), channel="chrome", headless=False, viewport={"width": 1300, "height": 900})
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        pg.goto(URL, wait_until="domcontentloaded", timeout=60000)
        if "Just a moment" in pg.title():
            log.warning("Cloudflare check shown: tick the checkbox in the Chrome window (waiting up to 5 min)...")
        pg.wait_for_function("() => !document.title.includes('Just a moment')", timeout=300000)
        pg.wait_for_selector(TABLE, state="attached", timeout=60000)  # hidden until its tab is clicked

        pg.get_by_role("button", name="Nepal Stock Exchange Data").click()
        pg.wait_for_selector(TABLE, state="visible", timeout=30000)
        selects = pg.locator("select[class='form-control']")  # exactly this class: the tab's 3 filters
        assert selects.count() == 3, f"expected 3 filter dropdowns, found {selects.count()}"
        for i, value in enumerate(FILTERS.values()):
            selects.nth(i).select_option(value)
        pg.wait_for_timeout(1500)  # let the table redraw
        pg.select_option(f"select[name='{TABLE[1:]}_length']", "100")
        pg.wait_for_timeout(1000)

        headers = pg.locator(f"{TABLE} thead th").all_inner_texts()
        headers = [h.strip() for h in headers]
        expected = total_entries(pg.inner_text(f"{TABLE}_info"))
        rows = []
        while True:
            for tr in pg.locator(f"{TABLE} tbody tr").all():
                cells = [c.strip() for c in tr.locator("td").all_inner_texts()]
                if len(cells) == len(headers):  # skips the "No matching records" row
                    rows.append(dict(zip(headers, cells)))
            nxt = pg.locator(f"{TABLE}_next")
            if "disabled" in (nxt.get_attribute("class") or ""):
                break
            nxt.click()
            pg.wait_for_timeout(300)
        ctx.close()

    assert len(rows) == expected, f"read {len(rows)} rows but the table says {expected}"
    out = OUT_DIR / f"nepse_listed_securities_{datetime.now(NPT).date()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "source": URL,
        "tab": "Nepal Stock Exchange Data",
        "filters": {"sector": "All Sectors", "status": "Active", "instrument": "All Instruments"},
        "scraped_at": datetime.now(NPT).isoformat(timespec="seconds"),
        "count": len(rows),
        "columns": headers,
        "rows": rows,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("%d rows -> %s", len(rows), out)

