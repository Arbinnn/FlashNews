"""Atomic JSON file helpers and month-partitioned upserts."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def read_json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path: Path, data: Any) -> None:
    """Write via temp file + rename so a crash never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.part")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def month_file(base: Path, published_at: str | None, name: str) -> Path:
    """base/YYYY/MM/name from an ISO timestamp; undated items go to base/undated/name."""
    if not published_at:
        return base / "undated" / name
    return base / published_at[:4] / published_at[5:7] / name


def upsert(path: Path, record: dict, key: str = "id") -> bool:
    """Insert or replace the record with the same `key` in a JSON list file.

    Other records are left untouched. Returns True if the record was new.
    The list is kept newest first by source.published_at when present.
    """
    items: list[dict] = read_json(path, [])
    new = True
    for i, item in enumerate(items):
        if item.get(key) == record[key]:
            items[i], new = record, False
            break
    else:
        items.append(record)
    items.sort(key=lambda r: (r.get("source") or {}).get("published_at") or r.get("published_at") or "",
               reverse=True)
    write_json(path, items)
    return new


def remove(path: Path, record_id: str, key: str = "id") -> bool:
    """Delete a record from a JSON list file (used when an item moves between relevant/rejected)."""
    items: list[dict] = read_json(path, [])
    kept = [i for i in items if i.get(key) != record_id]
    if len(kept) != len(items):
        write_json(path, kept)
        return True
    return False
