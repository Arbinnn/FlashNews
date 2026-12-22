"""Paths and tunables. Values come from the environment (or .env) where it makes sense."""
from __future__ import annotations

import os
from datetime import timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NPT = timezone(timedelta(hours=5, minutes=45), "NPT")  # Nepal time, +05:45


def _load_env(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE lines; real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


_load_env(ROOT / ".env")

# --- data layout --------------------------------------------------------------
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"                    # scraper output: raw/<source>/<section>/
REFERENCE_FILE = DATA_DIR / "reference" / "nepse_listed_securities.json"  # read-only
DOCUMENTS_DIR = DATA_DIR / "documents"        # documents/<source>/<doc_id>.json
RELEVANT_DIR = DATA_DIR / "relevant"          # relevant/YYYY/MM/news.json
REJECTED_DIR = DATA_DIR / "rejected"          # rejected/YYYY/MM/rejected.json
FAILURES_FILE = DATA_DIR / "failures" / "failures.jsonl"
LLM_QUEUE_DIR = DATA_DIR / "llm_queue"        # manual provider: pending/ and responses/
LLM_USAGE_FILE = DATA_DIR / "llm_usage.jsonl"
LOG_FILE = ROOT / "logs" / "pipeline.log"
LOCK_FILE = ROOT / "logs" / ".pipeline.lock"
BROWSER_PROFILE = ROOT / ".cache" / "nepsealpha_chrome_profile"

# --- external tools -----------------------------------------------------------
PDF_CONVERTER = Path(os.environ.get(
    "PDF_CONVERTER", ROOT.parent / "nepali-pdf-converter" / ".venv" / "bin" / "nepali-pdf"))
PDF_WORKERS = int(os.environ.get("PDF_WORKERS", "4"))

# --- LLM ------------------------------------------------------------------------
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "gemini")      # gemini | manual
LLM_MODEL = os.environ.get("LLM_MODEL") or os.environ.get("GEMINI_MODEL") or "gemini-flash-latest"
LLM_TEMPERATURE = float(os.environ.get("LLM_TEMPERATURE", "0.1"))
LLM_TIMEOUT = int(os.environ.get("LLM_TIMEOUT", "180"))       # seconds per request
LLM_MAX_RETRIES = int(os.environ.get("LLM_MAX_RETRIES", "4"))
LLM_MIN_INTERVAL = float(os.environ.get("LLM_MIN_INTERVAL", "4"))  # seconds between calls (free-tier pacing)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

# --- processing -----------------------------------------------------------------
RELEVANCE_CHARS = 4_000    # text sent to the relevance stage
ANALYSIS_CHARS = 60_000    # text sent to the analysis stage
KEEP_RELEVANCE = ("high", "medium")
DUP_TITLE_RATIO = 0.9
DUP_CONTENT_RATIO = 0.9
DUP_MAX_DAYS = 7
