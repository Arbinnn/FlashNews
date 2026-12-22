"""SEBON scraper: first page of four Securities Board of Nepal lists.

Sections: press_releases, notices, news, activities_action
(https://www.sebon.gov.np/<press-releases|notices|news|activities-action>).

Each list row has a title, a date and an English and/or Nepali file link.
News rows link to a web article instead; its text is saved straight to output/<stem>.md.
Files: .pdf -> pdf/, images -> image/ (also wrapped into pdf/<stem>.pdf so the
OCR converter can read them), anything else -> other/ (.docx text goes to output/<stem>.md).
Files already on disk are skipped.
Output: data/raw/sebon/<section>/{items.json, pdf/, image/, other/, output/}
"""
from __future__ import annotations

import hashlib
import html
import logging
import pathlib
import re
import time
import urllib.parse

import requests

from config.settings import RAW_DIR
from extraction.html_extractor import article_text, docx_text, text_of
from extraction.ocr_extractor import IMAGE_EXT, image_to_pdf
from scrapers.common import make_session, merge_items, safe_name

log = logging.getLogger(__name__)
BASE = "https://www.sebon.gov.np"
SECTIONS = {"press_releases": "/press-releases", "notices": "/notices",
            "news": "/news", "activities_action": "/activities-action"}
PAUSE = 1.0  # seconds between requests: be polite to the server
OUT = RAW_DIR / "sebon"
MAGIC = {".pdf": b"%PDF", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".png": b"\x89PNG", ".docx": b"PK"}


def parse_list(page: str) -> list[dict]:
    """One dict per <tr> of the table body: title, date, links {lang: url}."""
    body = page[page.find("<tbody"):page.find("</tbody>")]
    rows = []
    for tr in re.findall(r"<tr>(.*?)</tr>", body, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 4:
            continue
        links = {}
        for lang, td in (("article", tds[0]), ("English", tds[2]), ("Nepali", tds[3])):
            if m := re.search(r'href="([^"]+)"', td):
                links[lang] = html.unescape(m.group(1))
        rows.append({"title": text_of(tds[0]), "date": text_of(tds[1]), "links": links})
    return rows


def folder_for(ext: str) -> str:
    return "pdf" if ext == ".pdf" else "image" if ext in IMAGE_EXT else "other"


def download(s: requests.Session, url: str, dest: pathlib.Path) -> str:
    """'skipped' if already on disk, else 'downloaded'; raises on failure."""
    if dest.exists():
        return "skipped"
    r = s.get(url, timeout=120)
    r.raise_for_status()
    magic = MAGIC.get(dest.suffix.lower())
    if magic and not r.content.startswith(magic):
        raise ValueError(f"not a {dest.suffix} file ({r.headers.get('content-type')})")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(r.content)
    tmp.rename(dest)
    time.sleep(PAUSE)
    return "downloaded"


def save_file(s: requests.Session, d: pathlib.Path, item: dict, url: str, counts: dict) -> None:
    name = safe_name(url)
    ext = pathlib.Path(name).suffix.lower()
    dest = d / folder_for(ext) / name
    item.update(file_url=url, file=str(dest.relative_to(d)), type=ext.lstrip("."))
    try:
        counts[download(s, url, dest)] += 1
        if ext in IMAGE_EXT:
            image_to_pdf(dest, d / "pdf" / f"{dest.stem}.pdf")
        if ext == ".docx" and not (md := d / "output" / f"{dest.stem}.md").exists():
            md.parent.mkdir(exist_ok=True)
            md.write_text(docx_text(dest), encoding="utf-8")
    except Exception as e:  # one bad file must not stop the rest
        item["error"] = str(e)
        counts["failed"] += 1
        log.error("sebon download failed %s: %s", url, e)


def scrape_section(s: requests.Session, name: str, path: str) -> None:
    d = OUT / name
    rows = parse_list(s.get(BASE + path, timeout=60).text)
    items, counts = [], {"downloaded": 0, "skipped": 0, "failed": 0}
    for row in rows:
        base = {"title": row["title"], "date": row["date"], "page_url": BASE + path}
        if "article" in row["links"]:  # news: the row links to a web article
            url = row["links"]["article"]
            stem = f"news_{row['date']}_{hashlib.sha1(url.encode()).hexdigest()[:8]}"
            md = d / "output" / f"{stem}.md"
            item = dict(base, page_url=url, file=str(md.relative_to(d)), type="news", lang="Nepali")
            items.append(item)
            time.sleep(PAUSE)
            text, files = article_text(s.get(url, timeout=60).text)
            md.parent.mkdir(parents=True, exist_ok=True)
            md.write_text(text, encoding="utf-8")
            for f in files:  # attachments inside the article
                att = dict(base, page_url=url, lang="attachment")
                save_file(s, d, att, urllib.parse.urljoin(BASE, f), counts)
                items.append(att)
            continue
        for lang in ("English", "Nepali"):
            if url := row["links"].get(lang):
                item = dict(base, lang=lang)
                save_file(s, d, item, url, counts)
                items.append(item)
    merge_items(d / "items.json", items, lambda i: (i["page_url"], i.get("file_url")))
    log.info("sebon/%s: %d rows, %d items, files %s", name, len(rows), len(items), counts)


def scrape(sections: list[str] | None = None) -> None:
    s = make_session()
    for name, path in SECTIONS.items():
        if sections and name not in sections:
            continue
        try:
            scrape_section(s, name, path)
        except Exception:  # one section failing must not stop the others
            log.exception("sebon/%s scrape failed", name)
