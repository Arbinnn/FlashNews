"""Markdown assembly. Digital pages arrive as Markdown from PyMuPDF4LLM; OCR
pages are formatted here from Tesseract's line/paragraph layout, without
rewording, translating or inventing structure."""
from __future__ import annotations

import re
from collections import Counter

from .extractors.ocr import OcrLine

# Bullets, "1." "१)" "(क)" "a." style markers
LIST_ITEM = re.compile(r"^(?:[-•*●▪◦➢]\s+|\(?[0-9०-९]{1,3}[.)]\s+|\([a-zA-Z\u0915-\u0939]\)\s*|[a-zA-Z\u0915-\u0939][.)]\s+)")
MD_LIST = re.compile(r"^(?:[-*+]|[0-9]{1,3}[.)])\s")  # ASCII digits only: \d matches ०-९
HEADING_MAX_WORDS = 12


def ocr_to_markdown(lines: list[OcrLine]) -> str:
    """Lines of one Tesseract paragraph are joined; list items keep their own line;
    a lone, clearly taller line becomes a heading. Text itself is not changed."""
    if not lines:
        return ""
    heights = sorted(ln.height for ln in lines)
    median = heights[len(heights) // 2] or 1
    lines_per_par = Counter((ln.block, ln.par) for ln in lines)

    parts: list[tuple[str, str]] = []  # (kind, markdown)
    para: list[str] = []

    def flush() -> None:
        if para:
            parts.append(("p", " ".join(para)))
            para.clear()

    prev = None
    for ln in lines:
        key = (ln.block, ln.par)
        if key != prev:
            flush()
        prev = key
        text = ln.text.strip()
        if LIST_ITEM.match(text):
            flush()
            # markdown only treats "-"/"1." as list markers; keep the original marker after it
            parts.append(("li", text if MD_LIST.match(text) else f"- {text}"))
        elif (lines_per_par[key] == 1 and ln.height >= 1.5 * median
              and len(text.split()) <= HEADING_MAX_WORDS and not text.endswith((",", ":"))):
            flush()
            parts.append(("h", f"## {text}"))
        else:
            para.append(text)
    flush()

    out = ""
    for i, (kind, md) in enumerate(parts):
        if i:
            out += "\n" if kind == "li" and parts[i - 1][0] == "li" else "\n\n"
        out += md
    return out


def _norm(line: str) -> str:
    return re.sub(r"[0-9०-९]+", "#", line.strip().lower())


def strip_repeated(pages: list[str], edge_lines: int = 2, min_share: float = 0.6) -> list[str]:
    """Drop running headers/footers: edge lines (page numbers normalized) that recur
    on most pages are kept on the first page only. Needs 3+ pages to be sure."""
    if len(pages) < 3:
        return pages
    edges = []
    for md in pages:
        ls = [ln for ln in md.splitlines() if ln.strip()]
        edges.append({_norm(ln) for ln in ls[:edge_lines] + ls[-edge_lines:]})
    counts = Counter(n for e in edges for n in e)
    repeated = {n for n, c in counts.items() if c / len(pages) >= min_share}
    if not repeated:
        return pages
    out, seen = [], set()
    for md, edge in zip(pages, edges):
        keep = []
        for ln in md.splitlines():
            n = _norm(ln)
            if n in repeated and n in edge and n in seen:
                continue
            if n in repeated:
                seen.add(n)
            keep.append(ln)
        out.append("\n".join(keep).strip())
    return out


def assemble(pages: list[tuple[int, str]], separators: bool = True) -> str:
    if separators:
        return "\n\n".join(f"<!-- PAGE {n} -->\n\n{md}".rstrip() for n, md in pages) + "\n"
    return "\n\n".join(md for _, md in pages if md).strip() + "\n"
