"""Stage orchestration. Each stage reads and writes document state through the Repository,
so any stage can be rerun on its own and finished work is never redone.

Document state (`doc["state"]`):
  extracted -> (duplicate | skipped) | relevant | rejected -> completed
  `awaiting_llm` names the stage waiting for a manual answer; `last_error` keeps the
  latest failure. A failed stage leaves the state unchanged, so the next run retries it.
"""
from __future__ import annotations

import logging
from collections import Counter

from classification import relevance_classifier
from classification.symbol_mapper import lookup
from config.settings import KEEP_RELEVANCE, RAW_DIR
from config.sources import SECTIONS, SOURCE_NAMES
from extraction.ocr_extractor import wrap_images
from extraction.pdf_extractor import convert_section
from llm.client import LLMClient, QuotaExhausted
from pipeline import analysis
from pipeline.dedup import apply_duplicates, find_duplicates
from pipeline.documents import build_documents
from storage.database import Repository, now
from storage.validators import validate_record

log = logging.getLogger(__name__)
STATE_FIELDS = ("state", "relevance", "relevance_meta", "analysis", "analysis_meta",
                "awaiting_llm", "last_error", "warnings")


# --- scrape ---------------------------------------------------------------------
def scrape(sources: list[str]) -> None:
    from scrapers import giwms, nepse, nrb, sebon  # imported lazily: playwright is only needed here
    for source in sources:
        try:
            {"nepse": nepse.scrape, "nrb": nrb.scrape, "sebon": sebon.scrape,
             "doed": lambda: giwms.scrape("doed"), "mof": lambda: giwms.scrape("mof")}[source]()
        except Exception:  # one source failing must not stop the others
            log.exception("scrape failed for %s", source)


# --- extract + dedup -------------------------------------------------------------
def extract(repo: Repository, sources: list[str], convert: bool = True) -> Counter:
    """Convert new files, (re)build documents, keep pipeline state for unchanged content."""
    stats: Counter = Counter()
    for source in sources:
        if convert:
            for section in SECTIONS[source]:
                d = RAW_DIR / source / section
                if d.exists():
                    wrap_images(d)
                    convert_section(d)
        for doc in build_documents(source):
            old = repo.get_document(source, doc["doc_id"])
            if old and old.get("content_hash") == doc["content_hash"]:
                doc.update({k: old[k] for k in STATE_FIELDS if k in old})
                stats["unchanged"] += 1
            else:
                doc["state"] = "extracted" if doc["status"] == "extracted" else "skipped"
                stats["changed" if old else "new"] += 1
            repo.save_document(doc)
    dedup(repo)
    return stats


def dedup(repo: Repository) -> None:
    docs = list(repo.documents())
    dup_of = find_duplicates([d for d in docs if d["status"] == "extracted"])
    before = {d["doc_id"]: (d.get("duplicate_of"), len(d.get("also_published") or [])) for d in docs}
    apply_duplicates(docs, dup_of)
    for d in docs:
        if d["doc_id"] in dup_of and d["state"] in ("extracted", "relevant", "rejected", "completed"):
            if d["state"] == "completed":
                repo.delete_relevant(d["doc_id"], d["published_at"])  # the canonical record covers it now
            d["state"] = "duplicate"
        elif d["doc_id"] not in dup_of and d["state"] == "duplicate":
            d["state"] = "extracted"  # no longer a duplicate (e.g. canonical changed)
        if before[d["doc_id"]] != (d.get("duplicate_of"), len(d["also_published"])):
            repo.save_document(d)
            if d["state"] == "completed":
                store_record(repo, d)  # refresh also_published in the stored record
    log.info("dedup: %d duplicates", len(dup_of))


# --- records -----------------------------------------------------------------------
def source_block(doc: dict) -> dict:
    return {"name": SOURCE_NAMES[doc["source"]], "section": doc["section"], "url": doc["url"],
            "page_url": doc["page_url"], "published_at": doc["published_at"],
            "published_precision": doc["published_precision"], "document_type": doc["document_type"],
            "files": doc["files"], "also_published": doc.get("also_published") or []}


def build_record(doc: dict) -> dict:
    """Final news record: source facts and AI analysis kept in separate blocks."""
    rel, a = doc["relevance"], doc["analysis"]
    symbols = []
    for s in a["affected_entities"]["symbols"]:
        row = lookup(s["symbol"]) or {}
        symbols.append({"symbol": s["symbol"], "company_name": row.get("Name", ""),
                        "sector": row.get("Sector", ""), **{k: s[k] for k in
                                                           ("impact", "impact_strength", "relationship", "reason")}})
    return {
        "id": doc["doc_id"],
        "title": doc["title"],
        "headline": a["headline"],
        "source": source_block(doc),
        "content": {"original_language": doc["language"], "original_text": doc["original_text"],
                    "cleaned_text": doc["cleaned_text"]},
        "classification": {"is_nepse_relevant": rel["is_nepse_relevant"], "relevance_level": rel["relevance_level"],
                           "relevance_reason": rel["relevance_reason"], "impact_scope": a["impact_scope"],
                           "impact_type": a["impact_type"]},
        "summary": a["summary"],
        "impact_analysis": a["impact_analysis"],
        "affected_entities": {**a["affected_entities"], "symbols": symbols},
        "sentiment": a["sentiment"],
        "confidence": {"relevance": rel["confidence"], **a["confidence"]},
        "processing": {"processed_at": doc["analysis_meta"]["at"], "llm_provider": doc["analysis_meta"]["provider"],
                       "llm_model": doc["analysis_meta"]["model"], "status": "completed",
                       "warnings": doc.get("warnings") or [], "extraction": doc["extraction"]},
    }


def store_record(repo: Repository, doc: dict) -> bool:
    """Validate and store a completed record. False (and a logged failure) if invalid."""
    record = build_record(doc)
    errors, warnings = validate_record(record)
    if errors:
        repo.log_failure(doc["doc_id"], "validation", "; ".join(errors))
        doc["last_error"] = "validation: " + "; ".join(errors)
        return False
    record["processing"]["warnings"] = doc["warnings"] = warnings
    repo.save_relevant(record)
    return True


def rejected_record(doc: dict) -> dict:
    return {"id": doc["doc_id"], "title": doc["title"], "source": source_block(doc),
            "classification": doc["relevance"], "content": {"original_language": doc["language"],
                                                            "document": f"documents/{doc['source']}/{doc['doc_id']}.json"},
            "processing": {**doc["relevance_meta"], "status": "rejected"}}


# --- LLM stages --------------------------------------------------------------------
def _meta(client: LLMClient) -> dict:
    return {"provider": client.provider, "model": client.model, "at": now()}


def classify(repo: Repository, client: LLMClient, sources: list[str], limit: int | None = None) -> Counter:
    stats: Counter = Counter()
    todo = [d for s in sources for d in repo.documents(s) if d["state"] == "extracted"]
    for doc in todo[:limit]:
        res = relevance_classifier.classify(doc, client)
        stats[res.status] += 1
        if res.status == "pending":
            doc["awaiting_llm"] = relevance_classifier.STAGE
        elif res.status == "error":
            doc["last_error"] = f"relevance: {res.error}"
            repo.log_failure(doc["doc_id"], "relevance", res.error)
        else:
            doc.update(relevance=res.data, relevance_meta=_meta(client), awaiting_llm=None, last_error=None)
            keep = res.data["relevance_level"] in KEEP_RELEVANCE
            doc["state"] = "relevant" if keep else "rejected"
            if not keep:
                repo.save_rejected(rejected_record(doc))
            stats["kept" if keep else "rejected"] += 1
        repo.save_document(doc)
    return stats


def analyze(repo: Repository, client: LLMClient, sources: list[str], limit: int | None = None) -> Counter:
    stats: Counter = Counter()
    todo = [d for s in sources for d in repo.documents(s) if d["state"] == "relevant"]
    for doc in todo[:limit]:
        res = analysis.analyze(doc, doc["relevance"], client)
        stats[res.status] += 1
        if res.status == "pending":
            doc["awaiting_llm"] = analysis.STAGE
        elif res.status == "error":
            doc["last_error"] = f"analysis: {res.error}"
            repo.log_failure(doc["doc_id"], "analysis", res.error)
        else:
            doc.update(analysis=res.data, analysis_meta=_meta(client), awaiting_llm=None, last_error=None)
            if store_record(repo, doc):
                doc["state"] = "completed"
                stats["completed"] += 1
            else:
                stats["invalid"] += 1
        repo.save_document(doc)
    return stats


def run_llm_stages(repo: Repository, client: LLMClient, sources: list[str], stages: list[str],
                   limit: int | None = None) -> dict:
    out = {}
    try:
        if "classify" in stages:
            out["classify"] = classify(repo, client, sources, limit)
        if "analyze" in stages:
            out["analyze"] = analyze(repo, client, sources, limit)
    except QuotaExhausted as e:
        log.error("LLM quota exhausted, stopping LLM stages for this run: %s", e)
        out["quota_exhausted"] = True
    return out


def rebuild_records(repo: Repository) -> Counter:
    """Re-validate and re-store every completed record from saved LLM results (no LLM calls).
    Use after changing validators, the reference file or document metadata."""
    stats: Counter = Counter()
    for doc in repo.documents():
        if doc.get("state") == "completed":
            ok = store_record(repo, doc)
            stats["stored" if ok else "invalid"] += 1
            repo.save_document(doc)
        elif doc.get("state") == "rejected":
            repo.save_rejected(rejected_record(doc))
            stats["rejected"] += 1
    return stats


def status(repo: Repository) -> Counter:
    return Counter((d["source"], d["state"], d.get("awaiting_llm")) for d in repo.documents())


def reset(repo: Repository, sources: list[str]) -> None:
    """--reprocess: forget LLM results so every document is classified again."""
    for s in sources:
        for d in repo.documents(s):
            for k in STATE_FIELDS:
                d.pop(k, None)
            d["state"] = "extracted" if d["status"] == "extracted" else "skipped"
            repo.save_document(d)
    dedup(repo)
