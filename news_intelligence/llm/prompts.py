"""Prompt templates. Stage-specific rules live next to each stage's schema."""
from __future__ import annotations

import json

from config.sources import SOURCE_NAMES

CONTEXT = """\
You are a financial analyst covering the Nepal Stock Exchange (NEPSE). You read official
announcements from NEPSE, Nepal Rastra Bank (NRB, the central bank) and the Securities
Board of Nepal (SEBON, the market regulator), plus the Department of Electricity Development
(DoED, hydropower licences) and the Ministry of Finance (MoF). Documents are often in Nepali and may be
OCR output with errors. Base every statement on the document; do not invent facts."""


def _header(doc: dict) -> str:
    return (f"SOURCE: {SOURCE_NAMES[doc['source']]} / {doc['section']}\n"
            f"TITLE: {doc['title']}\n"
            f"PUBLISHED: {doc.get('published_at') or 'unknown'}\n"
            f"DOCUMENT TYPE (rule-based guess): {doc['document_type']}\n"
            f"URL: {doc['url']}")


def relevance_prompt(doc: dict, text: str) -> str:
    return f"""{CONTEXT}

TASK: decide whether this document is relevant to Nepal's stock market.

Levels:
- high: direct and significant (company dividend/bonus/right/AGM/results, trading suspension or
  listing, IPO/FPO approval, NRB monetary policy or bank regulation, SEBON market rules).
- medium: indirect but meaningful (liquidity operations, macro/inflation/FX data, banking
  sector directives with modest effect, regulatory proposals not yet in force).
- low: weak or speculative link (routine personnel changes, events, awareness programmes).
- irrelevant: no economic or market implication (tenders and procurement of the regulator
  itself, job vacancies, office notices).
Do NOT call a document relevant just because it mentions a bank, a company or Nepal; judge
the actual economic, financial, regulatory or market implication.
is_nepse_relevant is true exactly for high and medium. impact_type is "none" for irrelevant.

{_header(doc)}

TEXT (first part):
{text}

Answer with JSON only, matching the schema."""


def analysis_prompt(doc: dict, text: str, relevance: dict, candidates: list[dict],
                    sectors: tuple[str, ...], profiles: dict[str, dict], instructions: list[str]) -> str:
    if not candidates:
        cands = "[] (no listed company found in this document: use no symbols)"
    elif candidates[0]["matched_by"].startswith("reference list"):
        cands = ("No company was matched by name, so this is the full list of listed securities "
                 "(SYMBOL | company | sector | what it does). Use a symbol as `direct` only if the document "
                 "clearly names that company, or as `indirect` only if the document's effect clearly and "
                 "specifically reaches that company's business as described:\n"
                 + "\n".join(f"{c['symbol']} | {c['company_name']} | {c['sector']} | {c['description']}"
                              for c in candidates))
    else:
        cands = json.dumps(candidates, ensure_ascii=False, indent=1)
    rules = "\n\n".join(instructions)
    return f"""{CONTEXT}

TASK: analyse this NEPSE-relevant document. Keep facts (summary) separate from analysis
(impact, sentiment). The analysis is an assessment, not a price prediction.

Relevance (from the previous stage): {relevance['relevance_level']} - {relevance['relevance_reason']}

ALLOWED SECTORS: {", ".join(sectors)}

SECTOR PROFILES (what each sector does and what moves it; use them to trace indirect effects):
{json.dumps(profiles, ensure_ascii=False, indent=1)}

CANDIDATE SYMBOLS (the only symbols you may use):
{cands}

{rules}

{_header(doc)}

TEXT:
{text}

Answer with JSON only, matching the schema."""
