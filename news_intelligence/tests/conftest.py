"""Shared fixtures: redirect every data path into a temp dir so tests never touch real data."""
from __future__ import annotations

import pytest

from config import settings


@pytest.fixture
def tmp_data(tmp_path, monkeypatch):
    import llm.client as client
    import storage.database as database
    paths = {
        "DOCUMENTS_DIR": tmp_path / "documents", "RELEVANT_DIR": tmp_path / "relevant",
        "REJECTED_DIR": tmp_path / "rejected", "FAILURES_FILE": tmp_path / "failures" / "f.jsonl",
        "LLM_QUEUE_DIR": tmp_path / "llm_queue", "LLM_USAGE_FILE": tmp_path / "usage.jsonl",
        "ROOT": tmp_path,
    }
    for name, value in paths.items():
        monkeypatch.setattr(settings, name, value)
        if hasattr(database, name):
            monkeypatch.setattr(database, name, value)
    monkeypatch.setattr(client, "settings", settings)
    return tmp_path


def make_doc(**kw) -> dict:
    doc = {"doc_id": "d1", "source": "nrb", "section": "notices", "title": "Notice",
           "published_at": "2026-12-18T00:00:00+05:45", "published_precision": "day",
           "url": "https://www.nrb.org.np/contents/uploads/2026/12/a.pdf",
           "page_url": "https://www.nrb.org.np/pdm/a/", "document_type": "notice", "language": "en",
           "files": ["pdf/a.pdf"], "symbol_hint": None, "original_text": "Notice text",
           "cleaned_text": "Notice text", "content_hash": "h1", "status": "extracted", "state": "extracted",
           "extraction": {"method": "digital", "ocr_confidence": None, "pages": 1,
                          "pages_needing_review": [], "file_notes": []}}
    doc.update(kw)
    return doc
