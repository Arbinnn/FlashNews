"""Summarize each converted PDF of a section in at most 3 English lines with Gemini.

Works for any section folder laid out as <section>/{items.json, output/*.md}
(NEPSE, NRB or SEBON). Writes <section>/summary/news_summary.md, newest first, and caches
results in <section>/summary/summaries.json so reruns only call Gemini for new files.
Needs GEMINI_API_KEY in .env next to this script. Standard library only.

Legacy 3-line summaries (superseded by main.py; kept for the existing summary/ folders).
Usage: python3 tools/three_line_summary.py [--no-llm] data/raw/nrb/notices [data/raw/nepse/news_and_alerts ...]
       --no-llm: only rebuild news_summary.md from summaries.json (no Gemini calls)
"""
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent.parent  # news_intelligence/ (holds .env)
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_CHARS = 60_000  # long reports: the start is enough for 3 lines, and keeps free-tier token use down
PACE = 4.0  # seconds between calls (free-tier requests-per-minute limit)

PROMPT = """Below is text (mostly Nepali, converted from a PDF and possibly with OCR errors) of a {org} document.
Title: {title}
Published: {date}

Summarize it in English in at most 3 short lines. Plain text, no bullets, no headings.
Say what was announced or decided, who it concerns (company/bank/security, with symbol if any),
and the key dates, numbers or deadlines.
Keep names, symbols and numbers as written; write digits as 0-9 and label Bikram Sambat dates "BS"
(the document is from around {bs_year} BS). OCR often garbles digits: leave out any date or number that
looks garbled (month 00, mixed scripts, a year far from {bs_year}) instead of copying it.
If something is unreadable, leave it out. Do not guess or add facts.

Text:
{text}"""


class QuotaExhausted(RuntimeError):
    pass


def load_env(path: pathlib.Path) -> dict[str, str]:
    env = {}
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def file_key(file_path: str) -> str:
    """File name the NEPSE scraper saved a PDF under."""
    return re.sub(r"[^\w.-]", "_", urllib.parse.unquote(file_path).rsplit("/", 1)[-1].split("?")[0])


def item_stem(item: dict) -> str | None:
    if item.get("file"):  # NRB items.json
        return pathlib.Path(item["file"]).stem
    if item.get("filePath"):  # NEPSE items.json
        return pathlib.Path(file_key(item["filePath"])).stem
    return None


def bs_year(iso_date: str) -> int:
    """Bikram Sambat year (approximate): BS new year falls around April 14."""
    y, m, d = (int(x) for x in iso_date[:10].split("-"))
    return y + 57 if (m, d) >= (4, 14) else y + 56


def gemini(prompt: str, key: str, model: str) -> str:
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0.2}}).encode()
    req = urllib.request.Request(API.format(model=model), data=body, method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < 4:  # free tier: rate limit / overload, retry
                time.sleep(10 * 2 ** attempt)
                continue
            msg = json.loads(e.read() or b"{}").get("error", {}).get("message", "")
            if e.code == 429:
                raise QuotaExhausted(f"Gemini quota exhausted: {msg[:200]}") from None
            raise RuntimeError(f"Gemini HTTP {e.code}: {msg[:200]}") from None
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()


def three_lines(text: str) -> str:
    lines = [ln.strip(" -*•") for ln in text.splitlines() if ln.strip(" -*•")]
    return "\n".join(lines[:3])  # hard cap, whatever the model returns


def summarize_section(section: pathlib.Path, key: str | None, model: str) -> bool:
    """Returns False if the Gemini quota ran out (stop calling it)."""
    parts = section.resolve().parts
    org = ("Nepal Rastra Bank (NRB)" if "nrb" in parts else "Securities Board of Nepal (SEBON)"
           if "sebon" in parts else "Nepal Stock Exchange (NEPSE)")
    out_dir = section / "summary"
    out_dir.mkdir(exist_ok=True)
    cache_file = out_dir / "summaries.json"
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    items = {stem: i for i in json.loads((section / "items.json").read_text()) if (stem := item_stem(i))}

    entries, calls, quota_ok = [], 0, key is not None
    for md in sorted((section / "output").glob("*.md")):
        item = items.get(md.stem, {})
        title = (item.get("title") or item.get("messageTitle") or md.stem).strip()
        date = (item.get("date") or item.get("addedDate") or "")[:10]
        if md.name not in cache and quota_ok:
            text = re.sub(r"<!-- PAGE \d+ -->", "", md.read_text(encoding="utf-8")).strip()[:MAX_CHARS]
            if calls:
                time.sleep(PACE)
            calls += 1
            try:
                cache[md.name] = three_lines(gemini(
                    PROMPT.format(org=org, title=title, date=date, text=text,
                                  bs_year=bs_year(date) if date else 2083), key, model))
                print(f"ok  {md.name}")
            except QuotaExhausted as e:
                print(f"STOP {e}")
                quota_ok = False
            except Exception as e:  # one failure must not stop the rest; not cached, so retried next run
                print(f"ERR {md.name}: {e}")
            cache_file.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
        src = pathlib.Path(item["file"]).name if item.get("file") else f"{md.stem}.pdf"
        entries.append((date, title, src, cache.get(md.name, "(not summarized yet: rerun to fill in)")))

    entries.sort(reverse=True)  # newest first
    name = section.name.replace("_", " ").title()
    out = [f"# {org} - {name} - Summary", ""]
    for date, title, src, summary in entries:
        out += [f"## {date} - {title}", f"*Source: {src}*", "", summary.replace("\n", "  \n"), ""]
    (out_dir / "news_summary.md").write_text("\n".join(out), encoding="utf-8")
    done = sum(1 for e in entries if not e[3].startswith("(not summarized"))
    print(f"Wrote {out_dir / 'news_summary.md'}: {done}/{len(entries)} summarized, {calls} Gemini calls")
    return quota_ok or key is None  # --no-llm never "runs out"


def main() -> None:
    env = load_env(HERE / ".env")
    key, model = env.get("GEMINI_API_KEY"), env.get("GEMINI_MODEL") or "gemini-flash-latest"
    no_llm = "--no-llm" in sys.argv
    sections = [a for a in sys.argv[1:] if a != "--no-llm"]
    if no_llm:
        key = None
    elif not key:
        raise SystemExit(f"Paste your key into {HERE / '.env'} (GEMINI_API_KEY=...)")
    if not sections:
        raise SystemExit(__doc__)
    for section in sections:
        if not summarize_section(pathlib.Path(section), key, model):
            raise SystemExit("Gemini quota exhausted; rerun later to summarize the rest (done ones are cached).")


if __name__ == "__main__":
    assert three_lines("- a\n\n* b\nc\nd") == "a\nb\nc"
    assert file_key("x/2026-12-18/SLBBL Pdf_1.pdf") == "SLBBL_Pdf_1.pdf"
    assert item_stem({"file": "pdf/a_b.pdf"}) == "a_b" and item_stem({"filePath": "x/A b.pdf"}) == "A_b"
    assert bs_year("2026-12-18") == 2083 and bs_year("2027-02-01") == 2083 and bs_year("2026-07-20") == 2083
    main()
