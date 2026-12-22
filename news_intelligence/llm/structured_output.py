"""JSON schemas for LLM outputs, and parsing/validation of responses.

The same schema is sent to the provider (Gemini `responseJsonSchema`) and used to
validate what comes back, so a malformed answer can never be stored as completed.
"""
from __future__ import annotations

import json
import re
from typing import Any

import jsonschema

LEVELS = ["high", "medium", "low"]
IMPACT = ["positive", "negative", "neutral", "mixed", "uncertain"]
SENTIMENT = ["bullish", "bearish", "neutral"]
RELATIONSHIP = ["direct", "indirect"]
HORIZONS = ["short_term", "medium_term", "long_term"]


def obj(properties: dict[str, Any], required: list[str] | None = None) -> dict:
    """Object schema where every listed property is required and no others are allowed."""
    return {"type": "object", "properties": properties,
            "required": required if required is not None else list(properties),
            "additionalProperties": False}


STR = {"type": "string", "minLength": 1}
UNIT = {"type": "number", "minimum": 0, "maximum": 1}
SCORE = {"type": "number", "minimum": -1, "maximum": 1}


def enum(values: list[str]) -> dict:
    return {"type": "string", "enum": values}


class InvalidResponse(ValueError):
    """The LLM answer is not valid JSON or does not match the stage schema."""


def parse_json(text: str) -> Any:
    """JSON from a model reply; tolerates a ```json fence around it."""
    text = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.S)
    try:
        return json.loads(fenced.group(1) if fenced else text)
    except json.JSONDecodeError as e:
        raise InvalidResponse(f"not JSON: {e}") from e


def validate(data: Any, schema: dict) -> Any:
    errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(data), key=lambda e: list(e.path))
    if errors:
        raise InvalidResponse("; ".join(f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}"
                                        for e in errors[:10]))
    return data
