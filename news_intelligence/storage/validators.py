"""Validation of final news records before they are stored.

validate_record(record) -> (errors, warnings)
  errors   - the record must not be saved as completed (schema, unknown symbol/sector,
             label/score mismatch, missing URL, ...)
  warnings - kept in processing.warnings for review (e.g. a figure in the summary that
             cannot be found in the source text)
"""
from __future__ import annotations

import re

import jsonschema

from classification.relevance_classifier import RELEVANCE_LEVELS
from config.sources import SOURCE_NAMES
from classification.sector_mapper import is_valid_sector, sectors
from classification.sentiment_analyzer import label_for
from classification.symbol_mapper import lookup
from llm.structured_output import (HORIZONS, IMPACT, LEVELS, RELATIONSHIP, SCORE, SENTIMENT, STR, UNIT,
                                   enum, obj)

DEVA_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
NULL_STR = {"type": ["string", "null"]}
URL = {"type": "string", "pattern": r"^https?://\S+$"}
ISO = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$"}


def record_schema() -> dict:
    sector_enum = enum(list(sectors()))
    ent = {"impact": enum(IMPACT), "impact_strength": enum(LEVELS), "relationship": enum(RELATIONSHIP), "reason": STR}
    scored = {"label": enum(SENTIMENT), "score": SCORE}
    full = {**scored, "confidence": UNIT, "reasoning": STR}
    return obj({
        "id": STR,
        "title": STR,
        "headline": STR,
        "source": obj({
            "name": enum(list(SOURCE_NAMES.values())), "section": STR, "url": URL, "page_url": URL,
            "published_at": {"anyOf": [ISO, {"type": "null"}]},
            "published_precision": {"enum": ["day", "second", None]}, "document_type": STR,
            "files": {"type": "array", "items": STR},
            "also_published": {"type": "array", "items": {"type": "object"}},
        }),
        "content": obj({"original_language": enum(["ne", "en", "mixed"]), "original_text": STR, "cleaned_text": STR}),
        "classification": obj({
            "is_nepse_relevant": {"const": True}, "relevance_level": enum(["high", "medium"]),
            "relevance_reason": STR, "impact_scope": {"type": "array", "items": enum(["market", "sector", "symbol"]),
                                                      "minItems": 1, "uniqueItems": True},
            "impact_type": enum(RELATIONSHIP)}),
        "summary": obj({"short": STR, "detailed": STR, "nepse_relevance": STR}),
        "impact_analysis": obj({"overall_impact": enum(IMPACT), "impact_strength": enum(LEVELS),
                                "time_horizon": enum(HORIZONS), "reasoning": STR,
                                "uncertainties": {"type": "array", "items": STR}}),
        "affected_entities": obj({
            "market": {"type": "boolean"},
            "sectors": {"type": "array", "items": obj({"name": sector_enum, **ent})},
            "symbols": {"type": "array", "items": obj({"symbol": STR, "company_name": STR, "sector": sector_enum,
                                                       **ent})}}),
        "sentiment": obj({
            "overall": obj(full),
            "time_horizon": obj({h: obj(scored) for h in HORIZONS}),
            "sectors": {"type": "array", "items": obj({"name": sector_enum, **full})},
            "symbols": {"type": "array", "items": obj({"symbol": STR, **full})}}),
        "confidence": obj({"relevance": UNIT, "impact": UNIT, "entity_mapping": UNIT}),
        "processing": obj({"processed_at": ISO, "llm_provider": STR, "llm_model": STR,
                           "status": {"const": "completed"}, "warnings": {"type": "array", "items": STR},
                           "extraction": {"type": "object"}}),
    })


def _numbers(text: str) -> set[str]:
    t = text.translate(DEVA_DIGITS)
    t = re.sub(r"(?<=\d),(?=\d)", "", t)  # 32,65,056 and 3,265,056 -> 3265056
    # a danda between digits is either a decimal point (१२४।९३) or a separator (२०८३।८४): accept both
    t = t + " " + re.sub(r"(?<=\d)।(?=\d)", ".", t)
    nums = set()
    for n in re.findall(r"\d+(?:\.\d+)?", t):
        n = n.rstrip("0").rstrip(".") if "." in n else n
        nums.add(n.lstrip("0") or "0")  # '08' == '8'
    return nums


def unsupported_figures(summary_text: str, source_text: str) -> list[str]:
    """Numbers (>= 2 digits) in the summary that never appear in the source text."""
    src = _numbers(source_text)
    return sorted(n for n in _numbers(summary_text) if len(n.replace(".", "")) >= 2 and n not in src)


def validate_record(record: dict) -> tuple[list[str], list[str]]:
    errors = [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}"
              for e in jsonschema.Draft202012Validator(record_schema()).iter_errors(record)]
    if errors:
        return errors[:15], []
    warnings: list[str] = []
    ents, sent = record["affected_entities"], record["sentiment"]
    for s in ents["symbols"]:
        row = lookup(s["symbol"])
        if not row:
            errors.append(f"symbol {s['symbol']} is not in nepse_listed_securities.json")
        elif row["Name"] != s["company_name"] or row["Sector"] != s["sector"]:
            errors.append(f"symbol {s['symbol']}: company_name/sector differ from the reference file")
    for s in sent["symbols"]:
        if not lookup(s["symbol"]):
            errors.append(f"sentiment symbol {s['symbol']} is not in nepse_listed_securities.json")
    for x in ents["sectors"] + sent["sectors"]:
        if not is_valid_sector(x["name"]):
            errors.append(f"unknown sector {x['name']}")
    scored = [("overall", sent["overall"])] + [(h, v) for h, v in sent["time_horizon"].items()]
    scored += [(x["name"], x) for x in sent["sectors"]] + [(x["symbol"], x) for x in sent["symbols"]]
    for where, x in scored:
        if x["label"] != label_for(x["score"]):
            errors.append(f"sentiment {where}: label {x['label']} disagrees with score {x['score']}")
    if record["classification"]["relevance_level"] not in RELEVANCE_LEVELS:
        errors.append("bad relevance level")
    source_text = f"{record['title']}\n{record['content']['original_text']}"
    summary_text = f"{record['headline']}\n{record['summary']['short']}\n{record['summary']['detailed']}"
    if figs := unsupported_figures(summary_text, source_text):
        warnings.append(f"figures not found in source text (check OCR/summary): {', '.join(figs[:10])}")
    return errors, warnings
