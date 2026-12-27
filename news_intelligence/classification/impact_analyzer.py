"""Impact part of the analysis stage: scope, direction, strength, horizon, affected entities."""
from __future__ import annotations

from classification.sector_mapper import sectors
from llm.structured_output import HORIZONS, IMPACT, LEVELS, RELATIONSHIP, STR, UNIT, enum, obj

SCOPES = ["market", "sector", "symbol"]


def schema() -> dict:
    entity = {"impact": enum(IMPACT), "impact_strength": enum(LEVELS),
              "relationship": enum(RELATIONSHIP), "reason": STR}
    return {
        "impact_scope": {"type": "array", "items": enum(SCOPES), "uniqueItems": True},
        "impact_type": enum(RELATIONSHIP),
        "impact_analysis": obj({
            "overall_impact": enum(IMPACT),
            "impact_strength": enum(LEVELS),
            "time_horizon": enum(HORIZONS),
            "reasoning": STR,
            "uncertainties": {"type": "array", "items": STR},
        }),
        "affected_entities": obj({
            "market": {"type": "boolean"},
            "sectors": {"type": "array", "items": obj({"name": enum(list(sectors())), **entity})},
            "symbols": {"type": "array", "items": obj({"symbol": STR, **entity})},
        }),
        "confidence": obj({"impact": UNIT, "entity_mapping": UNIT}),
    }


INSTRUCTIONS = """\
IMPACT (fields: impact_scope, impact_type, impact_analysis, affected_entities, confidence)
- `impact_analysis.reasoning` must answer, in order: what happened; why it matters to NEPSE;
  which sectors/companies; through what economic or financial mechanism; direct or indirect;
  short- or long-term; what could change the expected impact.
- Analyse financial mechanisms, not the tone of the words. Good news for one company is not
  automatically positive for its sector; higher rates can help deposits but hurt credit
  growth and valuations. Use `uncertain` when the direction genuinely cannot be judged,
  `mixed` when there are clear effects in both directions.
- Scope: `market` for broad effects (monetary policy, liquidity, trading rules), `sector`
  for sector-specific effects, `symbol` for named listed companies. Several can apply.
- Sectors: only names from the allowed sector list. Use SECTOR PROFILES to find which sectors
  an economic change reaches (fuel prices, interest rates, remittance, rainfall...), even when
  the document names no company or sector.
- Symbols: only from the CANDIDATE SYMBOLS list below, and only if the document concerns that
  company or its effect clearly reaches that company's business as its description says (for
  example crude-oil prices and a lubricant maker). For a broad effect name the sector, not
  every company in it. Never invent or guess a symbol; a company that is not listed gets no
  symbol. Empty lists are fine: say why in the reasoning.
- Mark each entity `direct` (the news is about it) or `indirect` (second-order effect)."""


def check(data: dict) -> list[str]:
    problems = []
    ents, scope = data["affected_entities"], set(data["impact_scope"])
    if ents["market"] != ("market" in scope):
        problems.append("affected_entities.market must match 'market' in impact_scope")
    if ents["sectors"] and "sector" not in scope:
        problems.append("sectors listed but impact_scope has no 'sector'")
    if ents["symbols"] and "symbol" not in scope:
        problems.append("symbols listed but impact_scope has no 'symbol'")
    if "symbol" in scope and not ents["symbols"]:
        problems.append("impact_scope has 'symbol' but no symbols listed")
    if "sector" in scope and not ents["sectors"]:
        problems.append("impact_scope has 'sector' but no sectors listed")
    return problems
