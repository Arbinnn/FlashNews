"""NRB scraper: Nepal Rastra Bank documents of the current fiscal year.

Sections:
  media_releases           /category/media-releases/?department=ofg
  notices                  /category/notices/
  circulars                /category/circulars/
  macroeconomic_situation  /category/current-macroeconomic-situation/?department=red&fy=<FY>
                           (every subcategory; English PDFs and Excel files only)
  monetary_policy          /monetary-policy-framework-and-transmission-channels/ (latest FY block)

List links on nrb.org.np redirect straight to the file, so each item is one HEAD
(to learn the file URL) plus one download. Files already on disk are skipped.
Output: data/raw/nrb/<section>/{items.json, pdf/, excel/, other/}
"""
from __future__ import annotations

import html
import logging
import pathlib
import re
import time
import urllib.parse
from collections.abc import Callable
from datetime import date, datetime

import requests

from config.settings import RAW_DIR
from scrapers.common import make_session, merge_items, safe_name

log = logging.getLogger(__name__)
BASE = "https://www.nrb.org.np"
FY = "2083-84"
FY_START = date(2026, 7, 16)  # Shrawan 1, 2083 BS
PAUSE = 1.0  # seconds between requests: be polite to the server
OUT = RAW_DIR / "nrb"
LIST_SECTIONS = {
    "media_releases": ("/category/media-releases/", "?department=ofg"),
    "notices": ("/category/notices/", ""),
    "circulars": ("/category/circulars/", ""),
}
MACRO = ("/category/current-macroeconomic-situation/", f"?department=red&fy={FY}")
MP_PAGE = "/monetary-policy-framework-and-transmission-channels/"

DATE_RE = re.compile(r"(January|February|March|April|May|June|July|August|September|October|November|December) "
                     r"(\d{1,2}), (\d{4})")
DEVA = re.compile(r"[\u0900-\u097F]")
FOLDERS = {".pdf": "pdf", ".xls": "excel", ".xlsx": "excel"}

s = make_session()


def fetch(url: str, method: str = "GET", **kw) -> requests.Response:
    time.sleep(PAUSE)
    return s.request(method, url, timeout=120, **kw)


def clean(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def parse_list(page: str) -> list[dict]:
    """Items of an NRB category page (both list layouts)."""
    body = page[page.find("</header>"):]
    end = body.find("pagination-block")
    body = body[:end] if end > 0 else body
    items = []
    for li in re.split(r"<li[\s>]", body)[1:]:
        when = DATE_RE.search(li)
        if not when:
            continue
        a = re.search(r'class="text-primary">\s*<a href="([^"]+)"[^>]*>(.*?)</a>', li, re.S)
        if a:  # notices / circulars / macroeconomic layout
            link, title = a.group(1), a.group(2)
        else:  # media releases layout
            t = re.search(r'<p class="mb-1 mt-0">(.*?)</p>', li, re.S)
            r = re.search(r'<a href="([^"]+)"[^>]*>\s*Read More', li)
            if not (t and r):
                continue
            link, title = r.group(1), t.group(1)
        items.append({"title": clean(title),
                      "date": datetime.strptime(when.group(0), "%B %d, %Y").date().isoformat(),
                      "page_url": html.unescape(link)})
    return items


def walk(path: str, query: str, min_date: date | None) -> list[dict]:
    """All items of a paginated list, newest first; stops once items predate min_date."""
    items, seen, n = [], set(), 1
    while True:
        url = f"{BASE}{path}{'' if n == 1 else f'page/{n}/'}{query}"
        r = fetch(url)
        page_items = parse_list(r.text) if r.ok else []
        new = {i["page_url"] for i in page_items} - seen
        if not new:  # past the last page (the site may serve page 1 again)
            return items
        seen |= new
        items += [i for i in page_items if not min_date or date.fromisoformat(i["date"]) >= min_date]
        if min_date and min(date.fromisoformat(i["date"]) for i in page_items) < min_date:
            return items
        n += 1


def is_english(title: str) -> bool:
    return "nepali" not in title.lower() and len(DEVA.findall(title)) < len(title) / 3


def file_url(url: str) -> str:
    """List links are attachment pages that redirect to the file."""
    if "/contents/uploads/" in url:
        return url
    r = fetch(url, "HEAD", allow_redirects=False)
    loc = r.headers.get("Location")
    return urllib.parse.urljoin(url, loc) if r.is_redirect and loc else url


def local_name(url: str) -> str:
    return safe_name(urllib.parse.urlparse(url).path)


def download(url: str, dest: pathlib.Path) -> str:
    """'downloaded' | 'skipped' (already there) | error text."""
    if dest.exists() and dest.stat().st_size:
        return "skipped"
    r = fetch(url, stream=True)
    if not r.ok:
        return f"HTTP {r.status_code}"
    head = r.raw.read(8)
    if "text/html" in r.headers.get("content-type", ""):
        return "not a file (HTML page)"
    if dest.suffix.lower() == ".pdf" and not head.startswith(b"%PDF"):
        return "not a PDF"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with tmp.open("wb") as f:
        f.write(head)
        for chunk in r.iter_content(1 << 16):
            f.write(chunk)
    tmp.rename(dest)  # no half-written files if interrupted
    return "downloaded"


def save_section(name: str, items: list[dict],
                 keep: Callable[[dict, str], bool] = lambda item, ext: True) -> None:
    d = OUT / name
    stats: dict[str, int] = {}
    kept = []
    for item in items:
        try:
            item["file_url"] = file_url(item["page_url"])
            ext = pathlib.Path(local_name(item["file_url"])).suffix.lower()
            if not keep(item, ext):
                stats["filtered out"] = stats.get("filtered out", 0) + 1
                continue
            item["type"] = ext.lstrip(".") or "page"
            item["file"] = f"{FOLDERS.get(ext, 'other')}/{local_name(item['file_url'])}"
            status = download(item["file_url"], d / item["file"])
        except requests.RequestException as e:  # one bad item must not stop the section
            status = f"{type(e).__name__}"
        if status not in ("downloaded", "skipped"):
            item["error"], item["file"] = status, None
            status = "failed"
        stats[status] = stats.get(status, 0) + 1
        kept.append(item)
    merge_items(d / "items.json", kept, lambda i: i["page_url"])
    oldest = min((i["date"] for i in kept if i["date"]), default="-")
    log.info("nrb/%s: %d items, oldest %s, %s", name, len(kept), oldest, stats)
    for i in kept:
        if i.get("error"):
            log.error("nrb/%s failed: %s (%s)", name, i["title"][:60], i["error"])


def macro_items() -> list[dict]:
    path, query = MACRO
    first = fetch(f"{BASE}{path}{query}").text
    subs = list(dict.fromkeys(re.findall(rf"fy={FY}&(?:amp;)?subcategory=([\w-]+)", first)))
    items = []
    for sub in subs or [None]:
        for item in walk(path, query + (f"&subcategory={sub}" if sub else ""), None):
            items.append({**item, "fy": FY, "group": sub})
    return list({i["page_url"]: i for i in items}.values())  # dedupe, keep order


def mp_items(page: str) -> list[dict]:
    """Links in the first (latest fiscal year) block of the Monetary Policy accordion."""
    start = page.find('id="pageMonetaryPolicyHeading1"')
    end = page.find('id="pageMonetaryPolicyHeading2"')
    block = page[start:end if end > start else None]
    fy_label = clean(re.search(r"<button[^>]*>(.*?)<i", block, re.S).group(1))
    items, group = [], None
    for m in re.finditer(r'<h4.*?<button[^>]*>(.*?)<i|<a href="([^"]+)"[^>]*>(.*?)</a>', block, re.S):
        if m.group(1) is not None:
            group = clean(m.group(1))
            continue
        url = html.unescape(m.group(2))
        ym = re.search(r"/uploads/(\d{4})/(\d{2})/", url)
        items.append({"title": clean(m.group(3)), "date": f"{ym.group(1)}-{ym.group(2)}-01" if ym else None,
                      "page_url": url, "fy": fy_label, "group": group})
    return items


def scrape(sections: list[str] | None = None) -> None:
    jobs: dict[str, Callable[[], None]] = {
        name: (lambda name=name, path=path, query=query: save_section(
            name, [{**i, "fy": FY, "group": None} for i in walk(path, query, FY_START)]))
        for name, (path, query) in LIST_SECTIONS.items()
    }
    jobs["macroeconomic_situation"] = lambda: save_section(
        "macroeconomic_situation", macro_items(),
        keep=lambda item, ext: ext in (".xls", ".xlsx") or is_english(item["title"]))
    jobs["monetary_policy"] = lambda: save_section("monetary_policy", mp_items(fetch(BASE + MP_PAGE).text))
    for name, job in jobs.items():
        if sections and name not in sections:
            continue
        try:
            job()
        except Exception:  # one section failing must not stop the others
            log.exception("nrb/%s scrape failed", name)
