"""Independent check of everything in data/relevant/: run from news_intelligence/.

    .venv/bin/python tools/verify_records.py

Fails (exit 1) on: schema/business-rule errors, duplicate ids, a record that is also
in rejected/, empty original text, or a symbol/sector not in the reference file.
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from classification.sector_mapper import sectors  # noqa: E402
from classification.symbol_mapper import lookup  # noqa: E402
from config.settings import REJECTED_DIR  # noqa: E402
from storage.database import Repository  # noqa: E402
from storage.json_writer import read_json  # noqa: E402
from storage.validators import validate_record  # noqa: E402


def main() -> int:
    records = list(Repository().relevant_records())
    rejected_ids = {r["id"] for f in REJECTED_DIR.rglob("rejected.json") for r in read_json(f, [])}
    problems: list[str] = []
    ids = Counter(r["id"] for r in records)
    problems += [f"duplicate id {i}" for i, n in ids.items() if n > 1]
    stats: Counter = Counter()
    for r in records:
        errors, warnings = validate_record(r)
        problems += [f"{r['id']}: {e}" for e in errors]
        if r["id"] in rejected_ids:
            problems.append(f"{r['id']}: also stored as rejected")
        if not r["content"]["original_text"].strip():
            problems.append(f"{r['id']}: empty original text")
        for s in r["affected_entities"]["symbols"]:
            if not lookup(s["symbol"]):
                problems.append(f"{r['id']}: unknown symbol {s['symbol']}")
        for s in r["affected_entities"]["sectors"]:
            if s["name"] not in sectors():
                problems.append(f"{r['id']}: unknown sector {s['name']}")
        stats["records"] += 1
        stats["with_warnings"] += bool(warnings)
        stats["with_symbols"] += bool(r["affected_entities"]["symbols"])
        stats["market_scope"] += r["affected_entities"]["market"]
        stats[f"source_{r['source']['name']}"] += 1
        stats[f"sentiment_{r['sentiment']['overall']['label']}"] += 1
    print(dict(stats), f"rejected={len(rejected_ids)}")
    for p in problems:
        print("PROBLEM", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
