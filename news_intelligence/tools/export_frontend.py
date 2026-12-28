"""Export stored news records for the static frontend: writes frontend/data.js.

    .venv/bin/python tools/export_frontend.py

data.js sets `window.NEWS_DATA`, so frontend/index.html works opened straight from disk
(no server, no fetch). Large text fields are left out; the frontend links to the source.
Sector effects come from the record's sector sentiment; company-only news is mapped to
the company's sector from the reference file and marked `via` that symbol.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from classification.sector_mapper import sectors  # noqa: E402
from classification.symbol_mapper import reference_rows  # noqa: E402
from config.settings import NPT, ROOT  # noqa: E402
from storage.database import Repository  # noqa: E402

OUT = ROOT / "frontend" / "data.js"


def sector_effects(r: dict) -> list[dict]:
    """Per-sector sentiment: explicit sector entries first, then sectors implied by symbols."""
    reasons = {s["name"]: s for s in r["affected_entities"]["sectors"]}
    effects = {s["name"]: {"name": s["name"], "label": s["label"], "score": s["score"],
                           "confidence": s["confidence"], "reasoning": s["reasoning"],
                           "impact": reasons.get(s["name"], {}).get("impact"), "via": None}
               for s in r["sentiment"]["sectors"]}
    sym_sector = {s["symbol"]: s["sector"] for s in r["affected_entities"]["symbols"]}
    for s in r["sentiment"]["symbols"]:
        sec = sym_sector.get(s["symbol"])
        if sec and sec not in effects:
            effects[sec] = {"name": sec, "label": s["label"], "score": s["score"], "confidence": s["confidence"],
                            "reasoning": s["reasoning"], "impact": None, "via": s["symbol"]}
    return list(effects.values())


def sector_symbols() -> dict[str, list[dict]]:
    """Listed equities per sector, for the frontend's 'show symbols' toggle (no bonds or funds)."""
    out: dict[str, list[dict]] = {}
    for r in reference_rows():
        if r["Instrument"] == "Equity":
            out.setdefault(r["Sector"], []).append(
                {"symbol": r["Symbol"], "name": r["Name"], "description": r.get("Description", "")})
    return out


def slim(r: dict) -> dict:
    symbols = {s["symbol"]: s for s in r["affected_entities"]["symbols"]}
    return {
        "id": r["id"],
        "title": r["title"],
        "headline": r["headline"],
        "source": {k: r["source"][k] for k in ("name", "section", "url", "page_url", "published_at", "document_type")},
        "relevance": {"level": r["classification"]["relevance_level"], "score": r["confidence"]["relevance"],
                      "reason": r["classification"]["relevance_reason"], "scope": r["classification"]["impact_scope"],
                      "type": r["classification"]["impact_type"]},
        "summary": r["summary"],
        "impact": r["impact_analysis"],
        "market": r["affected_entities"]["market"],
        "overall": r["sentiment"]["overall"],
        "horizon": r["sentiment"]["time_horizon"],
        "sectors": sector_effects(r),
        "symbols": [{**s, "company_name": symbols.get(s["symbol"], {}).get("company_name", ""),
                     "sector": symbols.get(s["symbol"], {}).get("sector", "")} for s in r["sentiment"]["symbols"]],
        "warnings": r["processing"]["warnings"],
    }


def main() -> None:
    records = sorted(Repository().relevant_records(),
                     key=lambda r: r["source"]["published_at"] or "", reverse=True)
    data = {"generated_at": datetime.now(NPT).isoformat(timespec="seconds"),
            "sectors": list(sectors()), "sector_symbols": sector_symbols(), "news": [slim(r) for r in records]}
    OUT.write_text("window.NEWS_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")
    print(f"{len(records)} news -> {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
