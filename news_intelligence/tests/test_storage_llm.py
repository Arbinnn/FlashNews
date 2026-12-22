import json

from classification import relevance_classifier
from llm.client import ManualProvider
from llm.structured_output import InvalidResponse, parse_json
from storage.json_writer import read_json, upsert
from tests.conftest import make_doc

import pytest


def test_upsert_inserts_replaces_and_keeps_others(tmp_path):
    f = tmp_path / "2026" / "12" / "news.json"
    assert upsert(f, {"id": "a", "v": 1, "source": {"published_at": "2026-12-01"}})
    assert upsert(f, {"id": "b", "v": 1, "source": {"published_at": "2026-12-05"}})
    assert not upsert(f, {"id": "a", "v": 2, "source": {"published_at": "2026-12-01"}})
    items = read_json(f, [])
    assert [(i["id"], i["v"]) for i in items] == [("b", 1), ("a", 2)]  # newest first, no duplicates


def test_parse_json_tolerates_fence():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(InvalidResponse):
        parse_json("not json")


def test_manual_provider_round_trip(tmp_data):
    doc = make_doc(cleaned_text="NRB tender for printers")
    client = ManualProvider()
    res = relevance_classifier.classify(doc, client)
    assert res.status == "pending"
    pending = tmp_data / "llm_queue" / "pending" / "relevance" / "d1.json"
    assert "NRB tender for printers" in json.loads(pending.read_text())["prompt"]

    answer = tmp_data / "llm_queue" / "responses" / "relevance" / "d1.json"
    answer.parent.mkdir(parents=True)
    answer.write_text(json.dumps({"model": "claude-opus-5-5", "response": {
        "is_nepse_relevant": False, "relevance_level": "irrelevant", "relevance_reason": "procurement",
        "impact_type": "none", "confidence": 0.95}}))
    res = relevance_classifier.classify(doc, client)
    assert res.ok and res.data["relevance_level"] == "irrelevant" and client.model == "claude-opus-5-5"
    assert not pending.exists()


def test_manual_provider_rejects_inconsistent_answer(tmp_data):
    doc = make_doc()
    answer = tmp_data / "llm_queue" / "responses" / "relevance" / "d1.json"
    answer.parent.mkdir(parents=True)
    answer.write_text(json.dumps({"is_nepse_relevant": True, "relevance_level": "low",
                                  "relevance_reason": "x", "impact_type": "indirect", "confidence": 0.5}))
    res = relevance_classifier.classify(doc, ManualProvider())
    assert res.status == "error" and "high/medium" in res.error


def test_manual_provider_rejects_schema_violation(tmp_data):
    answer = tmp_data / "llm_queue" / "responses" / "relevance" / "d1.json"
    answer.parent.mkdir(parents=True)
    answer.write_text(json.dumps({"relevance_level": "huge"}))
    res = relevance_classifier.classify(make_doc(), ManualProvider())
    assert res.status == "error"


def test_runner_classify_rejects_and_stores(tmp_data):
    from pipeline import runner
    from storage.database import Repository
    repo = Repository()
    repo.save_document(make_doc())
    answer = tmp_data / "llm_queue" / "responses" / "relevance" / "d1.json"
    answer.parent.mkdir(parents=True)
    answer.write_text(json.dumps({"is_nepse_relevant": False, "relevance_level": "irrelevant",
                                  "relevance_reason": "office tender", "impact_type": "none", "confidence": 0.9}))
    stats = runner.classify(repo, ManualProvider(), ["nrb"])
    assert stats["rejected"] == 1
    assert repo.get_document("nrb", "d1")["state"] == "rejected"
    rejected = read_json(tmp_data / "rejected" / "2026" / "12" / "rejected.json", [])
    assert rejected[0]["id"] == "d1" and rejected[0]["classification"]["relevance_level"] == "irrelevant"
    # second run: nothing left to do
    assert sum(runner.classify(repo, ManualProvider(), ["nrb"]).values()) == 0
