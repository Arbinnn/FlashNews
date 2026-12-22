"""Summary part of the analysis stage: headline, short/detailed summary, NEPSE relevance."""
from __future__ import annotations

from llm.structured_output import STR, obj

SCHEMA = {
    "headline": STR,
    "summary": obj({
        "short": STR,         # 1-2 sentences
        "detailed": STR,      # facts only: figures, dates, names, regulatory details
        "nepse_relevance": STR,
    }),
}

INSTRUCTIONS = """\
SUMMARY (fields: headline, summary.short, summary.detailed, summary.nepse_relevance)
- English, even when the source is Nepali. Facts only in `short` and `detailed`; no opinions.
- Keep every important figure, percentage, amount, date, company name and regulatory reference
  exactly as in the source. Convert Nepali digits to Western digits; keep BS dates as BS
  (e.g. "Poush 3, 2083") and do not invent AD conversions.
- Never add facts that are not in the source. If OCR text is garbled, leave the unclear part out.
- `nepse_relevance`: one or two sentences on why the market should care (analysis, clearly so)."""


def clean(data: dict) -> dict:
    """Trim whitespace in the generated text fields."""
    data["headline"] = data["headline"].strip()
    data["summary"] = {k: v.strip() for k, v in data["summary"].items()}
    return data
