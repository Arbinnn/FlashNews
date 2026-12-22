"""Provider-independent LLM client.

Every stage calls `client.complete(stage, doc_id, prompt, schema)` and gets an
LLMResult back: data (validated against `schema`), pending (manual provider is
waiting for an answer) or error. Swapping providers is a config change
(LLM_PROVIDER / LLM_MODEL); to add one, implement `_call()` in a new class.

Providers:
  gemini  Google Generative Language REST API (stdlib only), JSON-schema output.
  manual  File-based: writes the request to data/llm_queue/pending/<stage>/<doc_id>.json
          and reads the answer from data/llm_queue/responses/<stage>/<doc_id>.json.
          Used when a person (or Claude Code) does the analysis by hand.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from config import settings
from llm.structured_output import InvalidResponse, parse_json, validate
from storage.json_writer import append_jsonl, read_json, write_json

log = logging.getLogger(__name__)


@dataclass
class LLMResult:
    status: str                       # "ok" | "pending" | "error"
    data: Any = None
    error: str | None = None
    usage: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == "ok"


class QuotaExhausted(RuntimeError):
    """Provider keeps refusing for rate/quota reasons: stop calling it for this run."""


class LLMClient(Protocol):
    provider: str
    model: str

    def complete(self, stage: str, doc_id: str, prompt: str, schema: dict) -> LLMResult: ...


def _log_usage(provider: str, model: str, stage: str, doc_id: str, usage: dict, status: str) -> None:
    append_jsonl(settings.LLM_USAGE_FILE, {
        "at": datetime.now(settings.NPT).isoformat(timespec="seconds"), "provider": provider,
        "model": model, "stage": stage, "doc_id": doc_id, "status": status, **usage})


class GeminiProvider:
    provider = "gemini"
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    RETRY_CODES = {429, 500, 502, 503, 504}

    def __init__(self, model: str = settings.LLM_MODEL, api_key: str = settings.GEMINI_API_KEY,
                 temperature: float = settings.LLM_TEMPERATURE) -> None:
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not set (put it in news_intelligence/.env)")
        self.model, self._key, self.temperature = model, api_key, temperature
        self._last_call = 0.0

    def _post(self, body: dict) -> dict:
        req = urllib.request.Request(self.URL.format(model=self.model), data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": self._key})
        with urllib.request.urlopen(req, timeout=settings.LLM_TIMEOUT) as r:
            return json.loads(r.read())

    def _call(self, prompt: str, schema: dict) -> tuple[str, dict]:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": self.temperature,
                                     "responseMimeType": "application/json",
                                     "responseJsonSchema": schema}}
        quota_hits = 0
        for attempt in range(settings.LLM_MAX_RETRIES + 1):
            wait = settings.LLM_MIN_INTERVAL - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)  # free-tier pacing
            self._last_call = time.monotonic()
            try:
                out = self._post(body)
                cand = (out.get("candidates") or [{}])[0]
                text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
                if not text:
                    raise InvalidResponse(f"empty reply (finishReason={cand.get('finishReason')})")
                meta = out.get("usageMetadata", {})
                return text, {"prompt_tokens": meta.get("promptTokenCount"),
                              "output_tokens": meta.get("candidatesTokenCount"),
                              "total_tokens": meta.get("totalTokenCount")}
            except urllib.error.HTTPError as e:
                if e.code not in self.RETRY_CODES or attempt == settings.LLM_MAX_RETRIES:
                    detail = e.read().decode(errors="replace")[:300]
                    if e.code == 429:
                        raise QuotaExhausted(detail) from e
                    raise RuntimeError(f"HTTP {e.code}: {detail}") from e
                quota_hits += e.code == 429
                if quota_hits >= 3:
                    raise QuotaExhausted("repeated HTTP 429") from e
                delay = 2 ** attempt * 10
                log.warning("gemini HTTP %s, retry in %ss", e.code, delay)
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt == settings.LLM_MAX_RETRIES:
                    raise RuntimeError(f"network: {e}") from e
                delay = 2 ** attempt * 5
                log.warning("gemini network error %s, retry in %ss", e, delay)
            time.sleep(delay)
        raise RuntimeError("unreachable")

    def complete(self, stage: str, doc_id: str, prompt: str, schema: dict) -> LLMResult:
        try:
            text, usage = self._call(prompt, schema)
            data = validate(parse_json(text), schema)
        except QuotaExhausted:
            _log_usage(self.provider, self.model, stage, doc_id, {}, "quota")
            raise
        except Exception as e:  # noqa: BLE001 - every failure becomes an error result, never data
            _log_usage(self.provider, self.model, stage, doc_id, {}, "error")
            return LLMResult("error", error=str(e))
        _log_usage(self.provider, self.model, stage, doc_id, usage, "ok")
        return LLMResult("ok", data=data, usage=usage)


class ManualProvider:
    provider = "manual"

    def __init__(self, model: str = "manual") -> None:
        self.model = model

    def complete(self, stage: str, doc_id: str, prompt: str, schema: dict) -> LLMResult:
        answer = settings.LLM_QUEUE_DIR / "responses" / stage / f"{doc_id}.json"
        pending = settings.LLM_QUEUE_DIR / "pending" / stage / f"{doc_id}.json"
        if answer.exists():
            try:
                raw = read_json(answer, None)
                data = validate(raw.get("response", raw) if isinstance(raw, dict) else raw, schema)
            except (InvalidResponse, json.JSONDecodeError) as e:
                _log_usage(self.provider, self.model, stage, doc_id, {}, "error")
                return LLMResult("error", error=f"manual response invalid: {e}")
            if isinstance(raw, dict) and raw.get("model"):
                self.model = raw["model"]
            pending.unlink(missing_ok=True)
            _log_usage(self.provider, self.model, stage, doc_id, {}, "ok")
            return LLMResult("ok", data=data)
        write_json(pending, {"stage": stage, "doc_id": doc_id, "prompt": prompt, "schema": schema,
                             "answer_to": str(answer.relative_to(settings.ROOT))})
        return LLMResult("pending")


def get_client(provider: str | None = None) -> LLMClient:
    name = provider or settings.LLM_PROVIDER
    if name == "gemini":
        return GeminiProvider()
    if name == "manual":
        return ManualProvider()
    raise ValueError(f"unknown LLM provider {name!r} (expected gemini or manual)")
