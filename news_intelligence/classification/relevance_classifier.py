"""Stage 1: is this document relevant to Nepal's stock market?"""
from __future__ import annotations

from config.settings import RELEVANCE_CHARS
from llm import prompts
from llm.client import LLMClient, LLMResult
from llm.structured_output import STR, UNIT, enum, obj

STAGE = "relevance"
RELEVANCE_LEVELS = ["high", "medium", "low", "irrelevant"]

SCHEMA = obj({
    "is_nepse_relevant": {"type": "boolean"},
    "relevance_level": enum(RELEVANCE_LEVELS),
    "relevance_reason": STR,
    "impact_type": enum(["direct", "indirect", "none"]),
    "confidence": UNIT,
})


def check(result: dict) -> list[str]:
    """Consistency rules the schema cannot express."""
    problems = []
    keep = result["relevance_level"] in ("high", "medium")
    if result["is_nepse_relevant"] != keep:
        problems.append("is_nepse_relevant must be true exactly for high/medium relevance")
    if result["relevance_level"] == "irrelevant" and result["impact_type"] != "none":
        problems.append("irrelevant documents must have impact_type 'none'")
    if keep and result["impact_type"] == "none":
        problems.append("relevant documents need impact_type direct or indirect")
    return problems


def classify(doc: dict, client: LLMClient) -> LLMResult:
    prompt = prompts.relevance_prompt(doc, doc["cleaned_text"][:RELEVANCE_CHARS])
    res = client.complete(STAGE, doc["doc_id"], prompt, SCHEMA)
    if res.ok and (problems := check(res.data)):
        return LLMResult("error", error="; ".join(problems))
    return res
