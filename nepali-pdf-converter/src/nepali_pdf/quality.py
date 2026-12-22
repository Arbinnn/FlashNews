"""Heuristic text-quality checks, aware of Devanagari.

The score is a 0-100 heuristic, not a calibrated probability. OCR engine
confidence and classification confidence are reported separately.
"""
from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel

# Devanagari + Devanagari Extended
DEVA = re.compile(r"[\u0900-\u097F\uA8E0-\uA8FF]")
# Signs that can never start a word: dependent vowels, virama, nukta, candrabindu,
# anusvara, visarga. A Devanagari token starting with one is broken.
DEPENDENT_START = re.compile(r"^[\u0900-\u0903\u093A-\u093C\u093E-\u094F\u0951-\u0957\u0962\u0963]")
# Characters that do not belong in Nepali/English text: replacement char,
# private use area, C0/C1 controls, Latin-extended/IPA letters (what broken
# ToUnicode maps for shaped Devanagari look like).
BAD_CHAR = re.compile(r"[\uFFFD\uE000-\uF8FF\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\u00C0-\u02FF]")
# Characters expected in Nepali/English documents.
EXPECTED = re.compile(
    r"[\u0900-\u097F\uA8E0-\uA8FF\u200C\u200D\x20-\x7E\s\u00A0\u2010-\u2027\u2030-\u203A\u20B9\u00A9\u00AE\u00B0\u00B7\u00D7]"
)
LATIN_TOKEN = re.compile(r"^[^\s]*[A-Za-z][^\s]*$")
# Legacy Nepali fonts (Preeti, Kantipur, ...) map Devanagari glyphs to Latin codes,
# so their text extracts as "sDkgL lnld6]8 ;fwf/0f". These patterns are rare in English.
LEGACY_PATTERNS = (
    re.compile(r"[a-z][A-Z]"),  # case flip inside a word: sDkgL
    re.compile(r"[A-Za-z][\]\[{}/\\|=+^&*@#%$!~`0-9;]+[A-Za-z]"),  # symbol/digit between letters: lnld6]8
    re.compile(r"^[;\]\[{}/\\|=+]+[A-Za-z]"),  # word starting with ; ] { ...: ;fwf/0f
)
VOWEL = re.compile(r"[aeiouyAEIOUY]")


def _tokens(text: str) -> list[str]:
    return [t.strip(".,:()\"“”‘’!?") for t in text.split() if t.strip(".,:()\"“”‘’!?")]


def legacy_ratio(text: str) -> float:
    """Share of Latin tokens that look like legacy-font Nepali rather than English."""
    latin = [t for t in _tokens(text) if LATIN_TOKEN.match(t) and not DEVA.search(t) and len(t) >= 3]
    latin = [t for t in latin if not t.isupper() and not re.match(r"^(https?://|www\.|\S+@\S+)", t)]
    if not latin:
        return 0.0
    flagged = 0
    for t in latin:
        t = re.sub(r"'(s|t|re|ll|ve|d|m)$", "", t)  # English contractions
        no_vowel = t.isalpha() and t.islower() and len(t) >= 4 and not VOWEL.search(t)
        if no_vowel or any(p.search(t) for p in LEGACY_PATTERNS):
            flagged += 1
    # a few stray OCR fragments on a Nepali page are not a legacy-font layer
    return flagged / max(len(latin), 10)


def text_signals(text: str) -> dict[str, float]:
    """Corruption signals in [0, 1]; all zero for clean Nepali or English."""
    chars = re.sub(r"\s", "", text)
    if not chars:
        return {"bad_chars": 0.0, "legacy": 0.0, "orphan_signs": 0.0}
    deva_tokens = [t for t in _tokens(text) if DEVA.search(t)]
    orphans = sum(1 for t in deva_tokens if DEPENDENT_START.match(t))
    return {
        "bad_chars": len(BAD_CHAR.findall(chars)) / len(chars),
        "legacy": legacy_ratio(text),
        "orphan_signs": orphans / len(deva_tokens) if deva_tokens else 0.0,
    }


def suspicious_score(text: str) -> float:
    s = text_signals(text)
    # a few bad chars already mean broken encoding, so weight them up
    return min(1.0, max(s["bad_chars"] * 5, s["legacy"], s["orphan_signs"]))


class QualityResult(BaseModel):
    score: int
    status: str  # OK | REVIEW_RECOMMENDED | FAILED
    warnings: list[str]
    metrics: dict[str, float]


def assess(text: str, *, threshold: int = 60, ocr_confidence: float | None = None,
           expected_chars: int | None = None) -> QualityResult:
    chars = re.sub(r"\s", "", text)
    if not chars:
        return QualityResult(score=0, status="FAILED", warnings=["empty extraction"], metrics={})

    sig = text_signals(text)
    warnings: list[str] = []
    score = 100.0
    n = len(chars)

    if n < 30:
        score -= 30
        warnings.append(f"very short output ({n} chars)")
    if sig["bad_chars"] > 0.002:
        score -= min(60, sig["bad_chars"] * 500)
        warnings.append(f"replacement/corrupted characters ({sig['bad_chars']:.1%})")
    if sig["legacy"] > 0.15:
        score -= min(70, sig["legacy"] * 120)
        warnings.append(f"text looks like legacy-font Nepali, not Unicode ({sig['legacy']:.0%} of Latin words)")
    if sig["orphan_signs"] > 0.05:
        score -= min(60, sig["orphan_signs"] * 200)
        warnings.append(f"Devanagari words starting with a vowel sign ({sig['orphan_signs']:.0%})")

    unexpected = 1 - len(EXPECTED.findall(chars)) / n
    if unexpected > 0.05:
        score -= min(30, unexpected * 150)
        warnings.append(f"unusual characters ({unexpected:.0%})")

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    repeat = Counter(lines).most_common(1)[0][1] / len(lines) if len(lines) >= 5 else 0.0
    if repeat > 0.3:
        score -= 20
        warnings.append(f"repeated lines ({repeat:.0%})")
    if re.search(r"([^\W\d_])\1{6,}", text):
        score -= 10
        warnings.append("long runs of one repeated letter")

    whitespace = 1 - n / len(text)
    if whitespace > 0.6:
        score -= 10
        warnings.append(f"excessive whitespace ({whitespace:.0%})")

    if expected_chars and n < 0.3 * expected_chars:
        score -= 20
        warnings.append(f"much less text than expected ({n} of ~{expected_chars} chars)")

    score_i = int(max(0, min(100, round(score))))
    low_conf = ocr_confidence is not None and ocr_confidence < 50
    if low_conf:
        warnings.append(f"low OCR confidence ({ocr_confidence:.0f})")
    status = "FAILED" if score_i < 20 else "REVIEW_RECOMMENDED" if score_i < threshold or low_conf else "OK"
    metrics = {**{k: round(v, 4) for k, v in sig.items()}, "unexpected": round(unexpected, 4),
               "repeat": round(repeat, 4), "chars": n}
    return QualityResult(score=score_i, status=status, warnings=warnings, metrics=metrics)
