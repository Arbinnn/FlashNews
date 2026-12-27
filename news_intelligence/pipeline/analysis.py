"""Stage 2: summary + sentiment + impact + entity mapping, in one LLM request.

Each part keeps its own schema, instructions and checks in its own module
(llm/summarizer.py, classification/sentiment_analyzer.py, classification/impact_analyzer.py);
this module only composes them into one request and runs every part's checks.
"""
from __future__ import annotations

from classification import impact_analyzer, sentiment_analyzer
from classification.sector_mapper import sectors
from classification.symbol_mapper import DEBENTURE, reference_rows, sector_profiles
from classification.symbol_mapper import candidates as symbol_candidates
from config.settings import ANALYSIS_CHARS
from llm import prompts, summarizer
from llm.client import LLMClient, LLMResult
from llm.structured_output import obj

STAGE = "analysis"


def schema() -> dict:
    return obj({**summarizer.SCHEMA, **impact_analyzer.schema(), **sentiment_analyzer.schema()})


def allowed_symbols(doc: dict) -> list[dict]:
    """Symbols the LLM may use. When no company matched, the whole reference list (with
    descriptions) is offered instead: Nepali company names cannot be matched to the English
    reference names, and indirect news (fuel prices, rates) names no company at all.
    The LLM picks a real symbol from it, never invents one."""
    # ponytail: full list is ~100k chars per unmatched doc; strip sector-template text if cost matters
    if cands := symbol_candidates(doc):
        return cands
    return [{"symbol": r["Symbol"], "company_name": r["Name"], "sector": r["Sector"],
             "instrument": r["Instrument"], "description": r.get("Description", ""),
             "matched_by": "reference list (no direct match)"}
            for r in reference_rows() if r["Instrument"] != DEBENTURE]


def build_prompt(doc: dict, relevance: dict) -> tuple[str, list[dict]]:
    cands = allowed_symbols(doc)
    prompt = prompts.analysis_prompt(
        doc, doc["cleaned_text"][:ANALYSIS_CHARS], relevance, cands, sectors(), sector_profiles(),
        [summarizer.INSTRUCTIONS, impact_analyzer.INSTRUCTIONS, sentiment_analyzer.INSTRUCTIONS])
    return prompt, cands


def check(data: dict, cands: list[dict]) -> list[str]:
    problems = impact_analyzer.check(data) + sentiment_analyzer.check(data, data["affected_entities"])
    allowed = {c["symbol"] for c in cands}
    for s in data["affected_entities"]["symbols"]:
        if s["symbol"] not in allowed:
            problems.append(f"symbol {s['symbol']} is not in the candidate list")
    return problems


def analyze(doc: dict, relevance: dict, client: LLMClient) -> LLMResult:
    prompt, cands = build_prompt(doc, relevance)
    res = client.complete(STAGE, doc["doc_id"], prompt, schema())
    if res.ok:
        if problems := check(res.data, cands):
            return LLMResult("error", error="; ".join(problems))
        res.data = summarizer.clean(res.data)
    return res
