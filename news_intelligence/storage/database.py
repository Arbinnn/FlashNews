"""JSON-file repository. The only module that knows where records live.

A later PostgreSQL backend only has to implement these same methods
(documents table, news table, rejected table, failures table).
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import datetime

from config.settings import DOCUMENTS_DIR, FAILURES_FILE, NPT, REJECTED_DIR, RELEVANT_DIR
from storage.json_writer import append_jsonl, month_file, read_json, remove, upsert, write_json

log = logging.getLogger(__name__)


def now() -> str:
    return datetime.now(NPT).isoformat(timespec="seconds")


class Repository:
    # --- extracted documents (one JSON file each) -----------------------------
    def document_path(self, source: str, doc_id: str):
        return DOCUMENTS_DIR / source / f"{doc_id}.json"

    def get_document(self, source: str, doc_id: str) -> dict | None:
        return read_json(self.document_path(source, doc_id), None)

    def save_document(self, doc: dict) -> None:
        doc["updated_at"] = now()
        write_json(self.document_path(doc["source"], doc["doc_id"]), doc)

    def documents(self, source: str | None = None) -> Iterator[dict]:
        dirs = [DOCUMENTS_DIR / source] if source else sorted(p for p in DOCUMENTS_DIR.glob("*") if p.is_dir())
        for d in dirs:
            for f in sorted(d.glob("*.json")):
                yield read_json(f, {})

    # --- results ---------------------------------------------------------------
    def save_relevant(self, record: dict) -> None:
        published = record["source"]["published_at"]
        upsert(month_file(RELEVANT_DIR, published, "news.json"), record)
        remove(month_file(REJECTED_DIR, published, "rejected.json"), record["id"])

    def save_rejected(self, record: dict) -> None:
        published = record["source"]["published_at"]
        upsert(month_file(REJECTED_DIR, published, "rejected.json"), record)
        remove(month_file(RELEVANT_DIR, published, "news.json"), record["id"])

    def delete_relevant(self, record_id: str, published_at: str | None) -> None:
        remove(month_file(RELEVANT_DIR, published_at, "news.json"), record_id)

    def relevant_records(self) -> Iterator[dict]:
        for f in sorted(RELEVANT_DIR.rglob("news.json")):
            yield from read_json(f, [])

    def log_failure(self, doc_id: str, stage: str, error: str, detail: object = None) -> None:
        log.error("failure %s at %s: %s", doc_id, stage, error)
        append_jsonl(FAILURES_FILE, {"doc_id": doc_id, "stage": stage, "error": error,
                                     "detail": detail, "at": now()})
