# NEPSE News Intelligence

Turns announcements from **NEPSE**, **NRB** (Nepal Rastra Bank), **SEBON** (Securities Board of Nepal), **DoED** (Department of Electricity Development) and **MoF** (Ministry of Finance) into structured, validated JSON. Each record is tagged with:

- relevance to the Nepalese stock market
- summary
- market impact
- sentiment
- affected sectors and symbols

## Pipeline

```
scrape -> extract (PDF text + OCR) -> clean -> dedup -> relevance (LLM) -> reject low/irrelevant
       -> analysis (LLM): summary, impact, sentiment, sectors/symbols -> validate -> store
```

Each stage reads and writes document state through `storage/database.py`. That means:

- any stage can run on its own;
- finished work is skipped on the next run;
- a failed stage is retried on the next run.

## Layout

| Path | What it is |
|---|---|
| `main.py` | CLI entry point |
| `config/settings.py` | paths, LLM provider and model, thresholds (set via env / `.env`) |
| `config/sources.py` | source to sections registry; rule-based `document_type` |
| `scrapers/` | `nepse.py` (headless Chrome: the site's JS issues the API token), `nrb.py`, `sebon.py`, `giwms.py` (DoED notices + MoF press releases, latest 18 each; requests), `nepsealpha_securities.py` (reference table; visible Chrome because of Cloudflare), `common.py` |
| `extraction/` | `pdf_extractor.py` (calls `../nepali-pdf-converter`: digital text + Tesseract nep+eng OCR), `ocr_extractor.py` (images to PDF), `html_extractor.py` (HTML, SEBON articles, .docx), `cleaner.py` |
| `pipeline/` | `documents.py` (raw items to unified documents), `dedup.py`, `analysis.py` (stage-2 request), `runner.py` (stages + state) |
| `classification/` | `relevance_classifier.py`, `impact_analyzer.py`, `sentiment_analyzer.py`, `sector_mapper.py`, `symbol_mapper.py` |
| `llm/` | `client.py` (Gemini and manual providers, retries, rate limiting, usage log), `prompts.py`, `structured_output.py` (JSON schemas and validation), `summarizer.py` |
| `storage/` | `database.py` (JSON repository; swap this file for PostgreSQL), `json_writer.py`, `validators.py` (final schema and business rules) |
| `tools/` | `verify_records.py` (independent check of stored records), `three_line_summary.py` (legacy) |
| `tests/` | pytest suite |

### Data folders

| Path | Contents |
|---|---|
| `data/raw/<source>/<section>/` | scraper output: `items.json`, `pdf/`, `image/`, `excel/`, `other/`, `output/` (converter markdown) |
| `data/reference/nepse_listed_securities.json` | listed symbols and sectors, a `Description` per row and `sector_profiles` (what moves each sector, such as fuel prices or interest rates). Read-only: the pipeline never writes it |
| `data/documents/<source>/<doc_id>.json` | extracted and cleaned text plus pipeline state. The original text is always kept |
| `data/relevant/YYYY/MM/news.json` | final records: high or medium relevance, validated |
| `data/rejected/YYYY/MM/rejected.json` | low or irrelevant documents, with the relevance reason |
| `data/failures/failures.jsonl` | LLM, validation and extraction failures |
| `data/llm_queue/{pending,responses}/<stage>/` | manual-provider request and answer files |
| `data/llm_usage.jsonl` | per-call usage and token counts |

## Setup

```bash
cd news_intelligence
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
cp .env.example .env    # add GEMINI_API_KEY
```

The PDF/OCR step needs the sibling project `../nepali-pdf-converter`, with its own `.venv`, and Tesseract with `nep`, `eng` and `osd` installed.

## Running

```bash
.venv/bin/python main.py --source all            # scrape + process everything new
.venv/bin/python main.py --source nrb            # one source
.venv/bin/python main.py --skip-scrape           # process already-scraped data only
.venv/bin/python main.py --stage classify --limit 5
.venv/bin/python main.py --status                # documents per state
.venv/bin/python main.py --rebuild-records       # re-validate stored records, no LLM calls
.venv/bin/python main.py --reprocess             # forget LLM results and classify again
.venv/bin/python tools/verify_records.py         # independent check of data/relevant
.venv/bin/python -m pytest
```

To run on a schedule, use cron. A lock file prevents overlapping runs:

```
*/30 * * * * cd "/path/to/Flash news/news_intelligence" && .venv/bin/python main.py --source all >> logs/cron.log 2>&1
```

## Frontend

`frontend/index.html` is a static page with no server and no build step:

- **News feed:** cards are coloured by overall sentiment.
- **Sector impact tiles:** clicking a news card highlights the sectors it affects, each with a bullish or bearish score and confidence. Company news is mapped to the company's sector and marked "via SYMBOL".
- **Detail panel:** relevance, sentiment by time horizon, symbols, reasoning and source links.
- **Filters:** click a sector tile to filter the feed; you can also filter by source or search.

Refresh its data after each pipeline run, then open the file in a browser:

```bash
.venv/bin/python tools/export_frontend.py      # writes frontend/data.js from data/relevant/
xdg-open frontend/index.html
```

## LLM providers

The provider is set with `LLM_PROVIDER` in `.env`, or `--provider` on the command line.

- **`gemini`** (default) calls the Generative Language REST API. Its features:
  - JSON-schema output (`responseJsonSchema`);
  - retries on 429 and 5xx errors with backoff;
  - pacing between calls (`LLM_MIN_INTERVAL`);
  - a stop when the quota is exhausted (unfinished work waits for the next run).
- **`manual`** writes each request (prompt and schema) to `data/llm_queue/pending/<stage>/<doc_id>.json`. It reads the answer from `data/llm_queue/responses/<stage>/<doc_id>.json` on the next run. This is how the first 319 documents were analysed (by Claude Code).

To add another provider, write a class with `provider`, `model` and `complete(stage, doc_id, prompt, schema) -> LLMResult` in `llm/client.py`, and register it in `get_client()`.

Every answer goes through the same checks, whichever provider produced it. It is validated against the stage schema and then against business rules:

- symbols must exist in the reference file;
- sectors must be in its taxonomy;
- each sentiment label must match its score;
- the scope must match the listed entities.

Failures are never stored as completed.

## Rules worth knowing

- **Duplicates:** a document is a duplicate when it has the same file URL, the same content hash, or near-identical title and content with the same numbers in the title and dates within 7 days. NRB's near-identical deposit-auction notices differ only in amounts, so they are kept separate. The canonical record lists its copies in `source.also_published`.
- **Symbols:** the LLM may only use symbols from a candidate list. The list is built from the source's symbol field, `[SYM]` / `(SYM)` patterns, symbol tokens and English company names. Each candidate carries its `Description`, and the prompt includes `sector_profiles`, so indirect effects (fuel prices, interest rates, rainfall) can be traced to sectors and companies. When a document matches no company (Nepali names, or indirect news that names none), the full reference list with descriptions is offered (about 110k characters of prompt). `company_name` and `sector` always come from the reference file.
- **Reference-file quirk:** listed mutual-fund schemes appear under their sponsor's name and sector (for example `SEF`: "Siddhartha Bank Limited", Commercial Banks).
- **Sentiment bands:** a score of +0.10 or more is bullish, -0.10 or less is bearish, and anything in between is neutral. Overall sentiment is a market-wide judgement, so company-specific news usually scores near 0 overall. Sentiment, impact strength and confidence are separate fields.
- **Figure check:** any number in a summary that cannot be found in the source text becomes a `processing.warnings` entry. These are usually OCR digits, or numbers written as Nepali words. Check them against the source.

## Known limits

- Excel attachments, mainly NRB macro tables, are not extracted. The English macro PDFs carry the same figures.
- Scraper coverage is NEPSE first page, NRB current fiscal year, SEBON first page, latest 18 DoED notices and MoF press releases. DoED/MoF dates are Bikram Sambat converted with `nepali-datetime` (may be off by a day at month ends). Historical backfill is not implemented.
- The `nepsealpha` reference table needs a person to pass the Cloudflare check. Refreshed snapshots go to `data/raw/nepsealpha/`. Copy one over the reference file only after reviewing it. Then run `tools/describe_securities.py` on it to add the descriptions back.
