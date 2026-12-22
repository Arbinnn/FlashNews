"""Sentiment part of the analysis stage: overall, per horizon, per sector, per symbol.

Score bands (prompt.md): >= +0.10 bullish, <= -0.10 bearish, otherwise neutral.
Sentiment is direction only; magnitude is impact_strength and reliability is confidence.
"""
from __future__ import annotations

from classification.sector_mapper import sectors
from llm.structured_output import SCORE, SENTIMENT, STR, UNIT, enum, obj

BULLISH_FROM = 0.10
BEARISH_FROM = -0.10


def label_for(score: float) -> str:
    if score >= BULLISH_FROM:
        return "bullish"
    if score <= BEARISH_FROM:
        return "bearish"
    return "neutral"


def strength_band(score: float) -> str:
    """Human-readable band from prompt.md's table (for display; not stored as a label)."""
    a = abs(score)
    if a < 0.10:
        return "neutral"
    side = "bullish" if score > 0 else "bearish"
    return f"strongly {side}" if a >= 0.70 else side if a >= 0.30 else f"slightly {side}"


def schema() -> dict:
    scored = {"label": enum(SENTIMENT), "score": SCORE}
    full = {**scored, "confidence": UNIT, "reasoning": STR}
    return {"sentiment": obj({
        "overall": obj(full),
        "time_horizon": obj({h: obj(scored) for h in ("short_term", "medium_term", "long_term")}),
        "sectors": {"type": "array", "items": obj({"name": enum(list(sectors())), **full})},
        "symbols": {"type": "array", "items": obj({"symbol": STR, **full})},
    })}


INSTRUCTIONS = """\
SENTIMENT (field: sentiment)
- Labels must agree with scores: score >= 0.10 bullish, <= -0.10 bearish, otherwise neutral.
- Score the financial effect (profitability, liquidity, financing cost, investor confidence),
  not the wording. Do not give every sector/symbol the same score: each gets its own score,
  confidence and reasoning. Only include sectors/symbols that you also list under
  affected_entities.
- Overall sentiment is a judgement about the whole market, not an average of sector scores.
- If the effect is genuinely unclear, score near 0 (neutral) and say why in the reasoning;
  low confidence expresses uncertainty, it is not the same as neutral."""


def check(data: dict, entities: dict) -> list[str]:
    s = data["sentiment"]
    problems = []
    items = [("overall", s["overall"])] + [(f"time_horizon.{k}", v) for k, v in s["time_horizon"].items()]
    items += [(f"sectors.{x['name']}", x) for x in s["sectors"]] + [(f"symbols.{x['symbol']}", x) for x in s["symbols"]]
    for where, x in items:
        if x["label"] != label_for(x["score"]):
            problems.append(f"sentiment {where}: label {x['label']} does not match score {x['score']}")
    if not {x["name"] for x in s["sectors"]} <= {x["name"] for x in entities["sectors"]}:
        problems.append("sentiment lists a sector that is not in affected_entities.sectors")
    if not {x["symbol"] for x in s["symbols"]} <= {x["symbol"] for x in entities["symbols"]}:
        problems.append("sentiment lists a symbol that is not in affected_entities.symbols")
    return problems
