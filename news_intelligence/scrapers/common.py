"""Helpers shared by the scrapers."""
from __future__ import annotations

import json
import logging
import re
import urllib.parse
from collections.abc import Callable, Hashable
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def make_session() -> requests.Session:
    """requests session with a browser UA and retries on transient HTTP errors."""
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    s.mount("https://", HTTPAdapter(max_retries=Retry(
        total=3, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504])))
    return s


def safe_name(url_or_path: str) -> str:
    """File name a URL is saved under: last path part, unquoted, unsafe chars -> '_'."""
    last = urllib.parse.unquote(url_or_path).rsplit("/", 1)[-1].split("?")[0]
    return re.sub(r"[^\w.-]", "_", last)


def merge_items(path: Path, new: list[dict], key: Callable[[dict], Hashable]) -> list[dict]:
    """Upsert `new` into the items.json at `path` and write it back.

    Scrapers only see the latest page(s); merging keeps older items that have
    scrolled off, so the history grows instead of being replaced each run.
    New items come first (newest first), then older ones not seen this run.
    """
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    fresh = {key(i): i for i in new}
    merged = list(fresh.values()) + [i for i in old if key(i) not in fresh]
    added = len(merged) - len(old)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.part")
    tmp.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    log.info("%s: %d items this run, %d new, %d total", path.parent.name, len(new), added, len(merged))
    return merged
