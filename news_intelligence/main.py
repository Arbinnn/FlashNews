"""NEPSE news intelligence pipeline.

  scrape -> extract (+OCR) -> dedup -> classify (relevance) -> analyze (summary, sentiment,
  impact, sectors/symbols) -> validate -> store

Examples:
  python main.py --source all                      # full incremental run
  python main.py --source nrb                      # one source
  python main.py --skip-scrape                     # process already-scraped data only
  python main.py --stage classify --provider manual
  python main.py --status                          # document counts per state
  python main.py --rebuild-records                 # re-validate stored records (no LLM calls)
  python main.py --refresh-securities              # new snapshot of the listed-securities table

Safe to run from cron: a lock file stops overlapping runs, and finished work is skipped.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import settings  # noqa: E402
from config.sources import SECTIONS  # noqa: E402
from pipeline import runner  # noqa: E402
from storage.database import Repository  # noqa: E402

STAGES = ["scrape", "extract", "classify", "analyze"]
log = logging.getLogger("main")


def setup_logging(verbose: bool) -> None:
    settings.LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=[logging.FileHandler(settings.LOG_FILE, encoding="utf-8"), logging.StreamHandler()])


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", default="all", choices=["all", *SECTIONS], help="which source to run")
    p.add_argument("--stage", action="append", choices=STAGES,
                   help="run only these stages (repeatable); default: all")
    p.add_argument("--skip-scrape", action="store_true", help="process existing data without scraping")
    p.add_argument("--no-convert", action="store_true", help="do not run the PDF/OCR converter")
    p.add_argument("--provider", choices=["gemini", "manual"], default=settings.LLM_PROVIDER)
    p.add_argument("--limit", type=int, help="max documents per LLM stage (useful for testing)")
    p.add_argument("--reprocess", action="store_true", help="forget LLM results and classify everything again")
    p.add_argument("--status", action="store_true", help="print document states and exit")
    p.add_argument("--rebuild-records", action="store_true",
                   help="re-validate and re-store completed records from saved LLM results, then exit")
    p.add_argument("--refresh-securities", action="store_true",
                   help="scrape a new nepsealpha listed-securities snapshot (opens Chrome) and exit")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    setup_logging(args.verbose)
    repo = Repository()
    sources = list(SECTIONS) if args.source == "all" else [args.source]

    if args.status:
        for (source, state, awaiting), n in sorted(runner.status(repo).items(), key=str):
            print(f"{source:6} {state:10} {awaiting or '':10} {n}")
        return 0
    if args.rebuild_records:
        log.info("rebuild: %s", dict(runner.rebuild_records(repo)))
        return 0
    if args.refresh_securities:
        from scrapers.nepsealpha_securities import scrape
        scrape()
        return 0

    settings.LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    lock = settings.LOCK_FILE.open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.warning("another run is in progress; exiting")
        return 1

    stages = args.stage or STAGES
    if args.skip_scrape:
        stages = [s for s in stages if s != "scrape"]
    if args.reprocess:
        runner.reset(repo, sources)
    if "scrape" in stages:
        runner.scrape(sources)
    if "extract" in stages:
        log.info("extract: %s", dict(runner.extract(repo, sources, convert=not args.no_convert)))
    llm_stages = [s for s in stages if s in ("classify", "analyze")]
    if llm_stages:
        from llm.client import get_client
        result = runner.run_llm_stages(repo, get_client(args.provider), sources, llm_stages, args.limit)
        log.info("llm: %s", json.dumps({k: dict(v) if hasattr(v, "items") else v for k, v in result.items()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
