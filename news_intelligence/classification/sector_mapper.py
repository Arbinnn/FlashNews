"""Sector taxonomy, taken from the listed-securities reference file (never hardcoded)."""
from __future__ import annotations

from functools import lru_cache

from classification.symbol_mapper import lookup, reference_rows


@lru_cache(maxsize=1)
def sectors() -> tuple[str, ...]:
    """Sector names exactly as the reference file spells them, e.g. 'Commercial Banks'."""
    return tuple(sorted({r["Sector"] for r in reference_rows()}))


def is_valid_sector(name: str) -> bool:
    return name in sectors()


def sector_of(symbol: str) -> str | None:
    row = lookup(symbol)
    return row["Sector"] if row else None
