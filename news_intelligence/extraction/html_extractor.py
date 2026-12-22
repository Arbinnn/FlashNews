"""Readable text from HTML fragments, SEBON article pages and .docx files."""
from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path

BLOCK_TAGS = r"p|li|h[1-6]|tr|div|br"


def text_of(fragment: str) -> str:
    """One line of plain text from an HTML fragment (tags dropped, entities decoded)."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def html_to_text(fragment: str | None) -> str:
    """Multi-line text from an HTML body (NEPSE newsBody / messageBody): block tags become line breaks."""
    if not fragment:
        return ""
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", fragment, flags=re.S | re.I)
    s = re.sub(rf"</?(?:{BLOCK_TAGS})\b[^>]*>", "\n", s, flags=re.I)
    lines = (text_of(line) for line in s.split("\n"))
    return "\n".join(line for line in lines if line)


def article_text(page: str) -> tuple[str, list[str]]:
    """Markdown text of a SEBON news article page, and any upload links inside it."""
    i = page.find('class="singel-page"')  # sic: the site's class name
    sec = page[i:page.find("</section>", i)]
    title = text_of(m.group(1)) if (m := re.search(r"<h1[^>]*>(.*?)</h1>", sec, re.S)) else ""
    paras = [t for p in re.findall(r"<(?:p|li|h[2-6])[^>]*>(.*?)</(?:p|li|h[2-6])>", sec, re.S) if (t := text_of(p))]
    files = [html.unescape(u) for u in re.findall(r'href="([^"]*/uploads/[^"]+)"', sec)]
    return "\n\n".join([f"# {title}"] + paras) + "\n", files


def docx_text(path: Path) -> str:
    """Paragraph text of a .docx (stdlib only)."""
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8")
    xml = re.sub(r"<w:instrText[^>]*>.*?</w:instrText>", "", xml, flags=re.S)  # field codes, not text
    paras = [text_of(p) for p in re.findall(r"<w:p[ >].*?</w:p>", xml, re.S)]
    return "\n\n".join(p for p in paras if p) + "\n"
