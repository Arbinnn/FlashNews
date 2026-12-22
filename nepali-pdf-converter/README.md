# Nepali PDF to Markdown

Converts Nepali (Devanagari) and English PDFs to Markdown on your own machine. It handles digital, scanned and mixed PDFs. Each page is classified separately and gets its own extraction method:

| Page type | What happens |
|---|---|
| `DIGITAL`: real, visible Unicode text | PyMuPDF4LLM extracts it directly, with no OCR. If the result fails the quality check, the page is OCRed too and the better result is kept. |
| `SCANNED`: a page image with (almost) no text | The page is rendered at 300 DPI, cleaned up with OpenCV and read by Tesseract `nep+eng`. |
| `MIXED`: real text plus large images | The digital text is extracted, and only the image regions with no text layer are OCRed. Results are merged in reading order. |
| `UNCERTAIN`: legacy fonts (Preeti, Kantipur...), garbled text, or little text with no page-sized image | The page is extracted both ways and the higher-scoring result is kept. |

What the converter handles automatically:
- **Hidden text layers are ignored.** Scanner apps often add an invisible OCR layer, which is junk for Nepali.
- **Rotated scans are turned upright.** Pages scanned sideways or upside down are detected with Tesseract OSD.
- **Legacy-font pages are never passed off as Unicode.** Their digital text is capped at a score of 30, so they are flagged or OCRed instead.

No API key or internet connection is needed. LLM correction is an optional extra stage.

## Install (Linux Mint / Ubuntu)

```bash
sudo apt install tesseract-ocr tesseract-ocr-nep tesseract-ocr-eng python3-venv
cd nepali-pdf-converter
python3 -m venv .venv
.venv/bin/pip install -e .            # add ".[llm]" for the optional LLM stage, ".[dev]" for tests
source .venv/bin/activate
tesseract --list-langs                # must list nep and eng
```

## Use

```bash
nepali-pdf analyze document.pdf                    # classify pages, no conversion
nepali-pdf convert document.pdf                    # writes document.md next to the PDF
nepali-pdf convert document.pdf --output out/doc.md
nepali-pdf convert document.pdf --preprocessing none --dpi 400 --language nep+eng --psm 6
nepali-pdf convert document.pdf --no-page-separators --overwrite
nepali-pdf convert-folder ./pdfs ./markdown --recursive --workers 4
```

For `document.pdf` the converter writes:

```text
document.md             Markdown (<!-- PAGE n --> separators unless --no-page-separators)
document_report.json    per page: type, method, quality score, OCR confidence, status, warnings
document_raw/           page_001.txt ... raw extraction / raw OCR text, never discarded
document.corrected.md   only with --llm
```

`convert-folder` also writes `batch_summary.json` and `batch.log` in the output folder. Existing outputs are skipped unless you pass `--overwrite`. A PDF that fails is logged, and the batch goes on.

**Preprocessing modes** (`--preprocessing`):
- `light`: upscale low-resolution images only.
- `standard`: `light`, plus denoise, deskew and contrast (CLAHE).
- `aggressive`: `standard`, plus adaptive thresholding.
- `none`: no preprocessing.
- `auto` (the default): picks `light` for clean images and `standard` for noisy ones. If OCR confidence comes out below 70, it also tries the other mode and keeps the better result. This matters because contrast boosting can make watermarks worse.

**Quality.** The report holds three separate numbers:
- `quality_score` (0–100) is a heuristic text check, not a probability. It looks for replacement characters, legacy-font patterns, Devanagari words that start with a vowel sign, odd characters, repetition and whitespace.
- `ocr_confidence` is Tesseract's mean word confidence.
- `classification_confidence` is how sure the page classification is.

A page with a score below `--review-threshold` (default 60), or OCR confidence below 50, gets the status `REVIEW_RECOMMENDED`. All other thresholds are in [config.py](src/nepali_pdf/config.py).

## Optional LLM correction

The `--llm` option sends each page's Markdown to an LLM. The LLM fixes obvious OCR errors and Markdown structure. It is told to keep names, dates, figures and Nepali digits unchanged, and never to translate, summarize or guess. The uncorrected `document.md` is always kept. If a page fails, that page keeps its uncorrected text.

```bash
.venv/bin/pip install -e ".[llm]"
cp .env.example .env
```

- **Anthropic** (the default; model `claude-opus-5-5`, which you can change with `ANTHROPIC_MODEL`): run `ant auth login`, or set `ANTHROPIC_API_KEY` in `.env`. Then run `nepali-pdf convert doc.pdf --llm`.
- **OpenAI**: set `OPENAI_API_KEY` and `OPENAI_MODEL` in `.env`. Then run `nepali-pdf convert doc.pdf --llm --llm-provider openai`.

To add another provider, write a class with a `correct(page_markdown) -> str` method in [corrector.py](src/nepali_pdf/llm/corrector.py) and register it in `PROVIDERS`.

## Tests

```bash
.venv/bin/pip install -e ".[dev]" && .venv/bin/pytest
```

The tests build their PDFs on the fly. The OCR tests need Tesseract and the Noto Sans Devanagari font (`fonts-noto-core`). They cover:
- a digital Nepali PDF (no OCR runs);
- a scanned Nepali PDF;
- a document with digital and scanned pages, plus a page with a digital header over a scanned body;
- mixed Nepali and English text;
- a poor-quality noisy scan;
- a legacy-font PDF;
- an invisible OCR text layer;
- an upside-down scan;
- a batch where one PDF fails.

## Limits

- **No OCR tables.** Tables are kept as Markdown tables only on digital pages, through PyMuPDF4LLM. OCR text is left as paragraphs and lists.
- **No legacy-font conversion.** Preeti and similar text is not converted to Unicode; those pages are OCRed instead.
- **Overlapping images are double-counted** in the `image_coverage` number, which is then capped at 100%.
- **OCRmyPDF and tqdm are not used.** Tesseract runs page by page through pytesseract, so no OCR layer is added to the PDF, and Rich shows progress.
