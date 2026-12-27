import copy

import pytest

from classification.sector_mapper import is_valid_sector, sectors
from classification.sentiment_analyzer import label_for, strength_band
from classification.symbol_mapper import candidates, lookup
from pipeline import analysis
from storage.validators import unsupported_figures, validate_record
from tests.conftest import make_doc


def test_reference_symbols_and_sectors():
    assert lookup("NABIL")["Name"] == "Nabil Bank Limited"
    assert lookup("NOTREAL") is None
    assert "Commercial Banks" in sectors() and is_valid_sector("Hydro Power")
    assert not is_valid_sector("Banking")


def test_candidates_from_symbol_field_brackets_and_name():
    doc = make_doc(title="Declaration of Dividend [LBBL]", symbol_hint="LBBL",
                   cleaned_text="Nabil Bank Limited announced ... (EBL)")
    syms = [c["symbol"] for c in candidates(doc)]
    assert syms[:2] == ["LBBL", "EBL"] and "NABIL" in syms
    assert "NOTREAL" not in [c["symbol"] for c in candidates(make_doc(cleaned_text="[NOTREAL]"))]


def test_generic_single_word_names_do_not_match():
    doc = make_doc(cleaned_text="National Competitive Bidding for security guards")
    assert candidates(doc) == []


def test_sentiment_bands():
    assert [label_for(x) for x in (0.1, 0.09, -0.09, -0.1)] == ["bullish", "neutral", "neutral", "bearish"]
    assert strength_band(0.75) == "strongly bullish" and strength_band(-0.2) == "slightly bearish"


def test_unsupported_figures():
    assert unsupported_figures("Refund of Rs 3,265,056 in 2083", "रू. ३२,६५,०५६ ... २०८३") == []
    assert unsupported_figures("Rate cut to 4.5%", "rate 5%") == ["4.5"]


ANALYSIS = {
    "headline": "NRB cuts policy rate", "summary": {"short": "s", "detailed": "d", "nepse_relevance": "r"},
    "impact_scope": ["market", "sector", "symbol"], "impact_type": "indirect",
    "impact_analysis": {"overall_impact": "positive", "impact_strength": "medium", "time_horizon": "medium_term",
                        "reasoning": "r", "uncertainties": ["u"]},
    "affected_entities": {"market": True,
                          "sectors": [{"name": "Commercial Banks", "impact": "positive", "impact_strength": "medium",
                                       "relationship": "indirect", "reason": "r"}],
                          "symbols": [{"symbol": "NABIL", "impact": "positive", "impact_strength": "low",
                                       "relationship": "indirect", "reason": "r"}]},
    "sentiment": {"overall": {"label": "bullish", "score": 0.4, "confidence": 0.7, "reasoning": "r"},
                  "time_horizon": {"short_term": {"label": "bullish", "score": 0.3},
                                   "medium_term": {"label": "bullish", "score": 0.4},
                                   "long_term": {"label": "neutral", "score": 0.0}},
                  "sectors": [{"name": "Commercial Banks", "label": "bullish", "score": 0.5, "confidence": 0.7,
                               "reasoning": "r"}],
                  "symbols": [{"symbol": "NABIL", "label": "bullish", "score": 0.3, "confidence": 0.6,
                               "reasoning": "r"}]},
    "confidence": {"impact": 0.7, "entity_mapping": 0.8},
}
RELEVANCE = {"is_nepse_relevant": True, "relevance_level": "high", "relevance_reason": "policy rate",
             "impact_type": "indirect", "confidence": 0.9}
CANDS = [{"symbol": "NABIL"}]


def test_analysis_schema_and_checks_accept_valid():
    from llm.structured_output import validate
    validate(ANALYSIS, analysis.schema())
    assert analysis.check(ANALYSIS, CANDS) == []


@pytest.mark.parametrize("mutate, expect", [
    (lambda a: a["sentiment"]["overall"].update(score=0.05), "label bullish does not match"),
    (lambda a: a["affected_entities"]["symbols"][0].update(symbol="EBL"), "not in the candidate list"),
    (lambda a: a.update(impact_scope=["market", "sector"]), "symbols listed"),
])
def test_analysis_checks_reject(mutate, expect):
    a = copy.deepcopy(ANALYSIS)
    mutate(a)
    assert any(expect in p for p in analysis.check(a, CANDS))


def _record():
    from pipeline.runner import build_record
    doc = make_doc(relevance=RELEVANCE, analysis=copy.deepcopy(ANALYSIS),
                   analysis_meta={"provider": "manual", "model": "m", "at": "2026-12-22T12:00:00+05:45"})
    return build_record(doc)


def test_record_validates_and_company_name_from_reference():
    rec = _record()
    assert rec["affected_entities"]["symbols"][0]["company_name"] == "Nabil Bank Limited"
    errors, _ = validate_record(rec)
    assert errors == []


@pytest.mark.parametrize("mutate, expect", [
    (lambda r: r["affected_entities"]["symbols"][0].update(symbol="FAKE"), "not in nepse_listed_securities"),
    (lambda r: r["affected_entities"]["sectors"][0].update(name="Banking"), "is not one of"),
    (lambda r: r["confidence"].update(impact=1.5), "greater than the maximum"),
    (lambda r: r["sentiment"]["sectors"][0].update(score=-0.5), "disagrees with score"),
    (lambda r: r["source"].update(url="not a url"), "does not match"),
])
def test_record_validation_rejects(mutate, expect):
    rec = _record()
    mutate(rec)
    errors, _ = validate_record(rec)
    assert any(expect in e for e in errors), errors


def test_indirect_news_gets_described_full_list_and_sector_profiles():
    doc = make_doc(title="Petrol price cut", cleaned_text="Nepal Oil Corporation cut the petrol price by Rs 5 per litre.")
    prompt, cands = analysis.build_prompt(doc, {"relevance_level": "medium", "relevance_reason": "fuel prices"})
    nlo = next(c for c in cands if c["symbol"] == "NLO")
    assert "Base oil" in nlo["description"] and nlo["description"] in prompt
    assert "SECTOR PROFILES" in prompt and "fuel prices" in prompt
