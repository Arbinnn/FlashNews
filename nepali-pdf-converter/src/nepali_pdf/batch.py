"""Convert one PDF (convert_file) or a folder of PDFs (convert_folder)."""
from __future__ import annotations

import json
import logging
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pymupdf
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn

from . import formatter
from .config import Settings
from .detector import analyze
from .extractors.mixed import process_page
from .report import ConversionReport, build_report, write_report

log = logging.getLogger("nepali_pdf")


def output_paths(md: Path) -> dict[str, Path]:
    return {"md": md, "report": md.with_name(f"{md.stem}_report.json"), "raw": md.with_name(f"{md.stem}_raw"),
            "corrected": md.with_name(f"{md.stem}.corrected.md")}


def convert_file(pdf: Path, out_md: Path | None = None, s: Settings | None = None) -> ConversionReport:
    """PDF -> Markdown + raw per-page text + JSON report. The PDF is only read."""
    s = s or Settings()
    pdf = Path(pdf)
    paths = output_paths(Path(out_md) if out_md else pdf.with_suffix(".md"))
    if paths["md"].exists() and not s.overwrite:
        raise FileExistsError(f"{paths['md']} exists (use --overwrite to replace it)")
    paths["md"].parent.mkdir(parents=True, exist_ok=True)

    start = time.monotonic()
    analysis = analyze(pdf, s)
    results, errors = [], []
    with pymupdf.open(pdf) as doc:
        last = len(doc) - 1
        for info in analysis.pages:  # one page at a time: large PDFs are never held as images
            results.append(process_page(doc, info, s, first=info.page == 1, last=info.page - 1 == last))

    pages_md = formatter.strip_repeated([r.markdown for r in results])
    numbers = [r.page for r in results]
    paths["md"].write_text(formatter.assemble(list(zip(numbers, pages_md)), s.page_separators), encoding="utf-8")

    if s.write_raw:
        paths["raw"].mkdir(exist_ok=True)
        for r in results:
            (paths["raw"] / f"page_{r.page:03d}.txt").write_text(r.raw_text, encoding="utf-8")

    if s.llm:
        from .llm.corrector import correct_pages, get_corrector

        try:
            corrector = get_corrector(s.llm_provider)
        except Exception as e:  # missing SDK/credentials: keep the uncorrected output
            errors.append(f"LLM correction skipped: {e}")
        else:
            corrected, llm_errors = correct_pages(pages_md, corrector)
            errors += llm_errors
            paths["corrected"].write_text(formatter.assemble(list(zip(numbers, corrected)), s.page_separators),
                                          encoding="utf-8")

    warnings = [f"page {r.page}: {r.quality.status}" for r in results if r.quality.status != "OK"]
    report = build_report(analysis, results, s, paths["md"], time.monotonic() - start, warnings, errors)
    if s.write_report:
        write_report(report, paths["report"])
    return report


def _worker_init() -> None:
    os.environ["OMP_THREAD_LIMIT"] = "1"  # one Tesseract thread per worker process


def _convert_one(pdf: Path, out_md: Path, s: Settings) -> dict:
    if out_md.exists() and not s.overwrite:
        return {"file": str(pdf), "status": "skipped", "reason": "output exists"}
    try:
        r = convert_file(pdf, out_md, s)
        return {"file": str(pdf), "status": "ok", "output": str(out_md), "pages": r.total_pages,
                "review_pages": r.pages_needing_review, "seconds": r.duration_seconds}
    except Exception as e:  # one bad PDF must not stop the batch
        return {"file": str(pdf), "status": "failed", "error": f"{type(e).__name__}: {e}"}


def convert_folder(input_dir: Path, output_dir: Path, s: Settings | None = None, *,
                   recursive: bool = False, workers: int = 2) -> dict:
    s = s or Settings()
    input_dir, output_dir = Path(input_dir), Path(output_dir)
    pattern = "**/*" if recursive else "*"
    pdfs = sorted(p for p in input_dir.glob(pattern) if p.is_file() and p.suffix.lower() == ".pdf")
    output_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=output_dir / "batch.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", force=True)

    results = []
    progress = Progress(TextColumn("[bold]{task.description}"), BarColumn(), MofNCompleteColumn(),
                        TimeElapsedColumn(), TextColumn("{task.fields[current]}"))
    with progress, ProcessPoolExecutor(max_workers=max(1, workers), initializer=_worker_init) as pool:
        task = progress.add_task("Converting", total=len(pdfs), current="")
        futures = {pool.submit(_convert_one, p, output_dir / p.relative_to(input_dir).with_suffix(".md"), s): p
                   for p in pdfs}
        for fut in as_completed(futures):
            res = fut.result()
            results.append(res)
            level = logging.ERROR if res["status"] == "failed" else logging.INFO
            log.log(level, json.dumps(res, ensure_ascii=False))
            progress.update(task, advance=1, current=futures[fut].name)

    summary = {
        "input": str(input_dir), "output": str(output_dir), "total": len(pdfs),
        "ok": sum(r["status"] == "ok" for r in results),
        "skipped": sum(r["status"] == "skipped" for r in results),
        "failed": sum(r["status"] == "failed" for r in results),
        "results": sorted(results, key=lambda r: r["file"]),
    }
    (output_dir / "batch_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary
