"""Optional LLM clean-up of OCR Markdown, one page at a time. Off by default.

Credentials come from the environment (or a .env file): ANTHROPIC_API_KEY /
`ant auth login` for Anthropic, OPENAI_API_KEY + OPENAI_MODEL for OpenAI.
"""
from __future__ import annotations

import os
from typing import Protocol

SYSTEM_PROMPT = """You correct OCR output of Nepali (Devanagari) and English documents and return Markdown.

Do:
- Fix obvious OCR spelling errors (broken matras, split or merged words, misread characters).
- Join lines that belong to one paragraph; mark clear headings with ## and keep list items as lists.
- Format a table as a Markdown table only when the rows and columns are evident.

Never:
- Translate, summarize, shorten, or add content.
- Change names, company names, dates, numbers, amounts, percentages, or Nepali digits.
- Guess: if a word is unclear, keep the OCR text exactly as given.

Return only the corrected Markdown for the page, with no commentary."""


class CorrectionError(RuntimeError):
    pass


class Corrector(Protocol):
    def correct(self, page_markdown: str) -> str: ...


class AnthropicCorrector:
    def __init__(self) -> None:
        try:
            import anthropic
        except ImportError as e:
            raise CorrectionError("pip install anthropic  (or: pip install '.[llm]')") from e
        self.client = anthropic.Anthropic()  # ANTHROPIC_API_KEY or an `ant auth login` profile
        self.model = os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")

    def correct(self, page_markdown: str) -> str:
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": f"<ocr_page>\n{page_markdown}\n</ocr_page>"}],
            output_config={"effort": "medium"},
            # if a safety classifier declines, the API retries on a fallback model
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason in ("refusal", "max_tokens"):
            raise CorrectionError(f"model stopped with {response.stop_reason}")
        return "".join(b.text for b in response.content if b.type == "text").strip()


class OpenAICorrector:
    def __init__(self) -> None:
        try:
            from openai import OpenAI
        except ImportError as e:
            raise CorrectionError("pip install openai  (or: pip install '.[llm]')") from e
        self.model = os.getenv("OPENAI_MODEL")
        if not self.model:
            raise CorrectionError("set OPENAI_MODEL (e.g. in .env) to the OpenAI model to use")
        self.client = OpenAI()  # OPENAI_API_KEY

    def correct(self, page_markdown: str) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": SYSTEM_PROMPT},
                      {"role": "user", "content": f"<ocr_page>\n{page_markdown}\n</ocr_page>"}],
        )
        return (response.choices[0].message.content or "").strip()


PROVIDERS: dict[str, type] = {"anthropic": AnthropicCorrector, "openai": OpenAICorrector}


def get_corrector(provider: str) -> Corrector:
    if provider not in PROVIDERS:
        raise CorrectionError(f"unknown LLM provider {provider!r}; choose from {', '.join(PROVIDERS)}")
    return PROVIDERS[provider]()


def correct_pages(pages: list[str], corrector: Corrector) -> tuple[list[str], list[str]]:
    """Correct each page; a page that fails keeps its uncorrected text. Returns (pages, errors)."""
    out, errors = [], []
    for i, md in enumerate(pages, 1):
        if not md.strip():
            out.append(md)
            continue
        try:
            out.append(corrector.correct(md) or md)
        except Exception as e:  # one failed page must not lose the document
            errors.append(f"page {i}: LLM correction failed ({e}); kept uncorrected text")
            out.append(md)
    return out, errors
