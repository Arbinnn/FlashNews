"""nepali-pdf command line: analyze, convert, convert-folder."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Optional

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from .config import Preprocessing, Settings
from .detector import RECOMMENDED, analyze as analyze_pdf
from .extractors.ocr import check_tesseract

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Convert Nepali PDFs to Markdown.")
console = Console()

LanguageOpt = Annotated[str, typer.Option("--language", "-l", help="Tesseract languages")]
DpiOpt = Annotated[int, typer.Option(help="Render resolution for OCR")]
PsmOpt = Annotated[int, typer.Option(help="Tesseract page segmentation mode")]
PreOpt = Annotated[Preprocessing, typer.Option("--preprocessing", "-p", case_sensitive=False)]
LlmOpt = Annotated[bool, typer.Option("--llm", help="Also write an LLM-corrected .corrected.md")]
ProviderOpt = Annotated[str, typer.Option(help="anthropic or openai")]
SepOpt = Annotated[bool, typer.Option("--page-separators/--no-page-separators")]
ReportOpt = Annotated[bool, typer.Option("--report/--no-report", help="Write _report.json and _raw/")]
OverwriteOpt = Annotated[bool, typer.Option("--overwrite", help="Replace existing Markdown outputs")]
ThresholdOpt = Annotated[int, typer.Option(help="Quality score below which pages are flagged for review")]


def _settings(language: str, dpi: int, psm: int, preprocessing: Preprocessing, llm: bool, llm_provider: str,
              page_separators: bool, report: bool, overwrite: bool, review_threshold: int) -> Settings:
    try:
        check_tesseract(language)
    except RuntimeError as e:
        console.print(str(e), style="red", markup=False)
        raise typer.Exit(2)
    if llm:
        load_dotenv()
    return Settings(language=language, dpi=dpi, psm=psm, preprocessing=preprocessing, llm=llm,
                    llm_provider=llm_provider, page_separators=page_separators, write_report=report,
                    write_raw=report, overwrite=overwrite, review_threshold=review_threshold)


@app.command()
def analyze(pdf: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
            json_output: Annotated[bool, typer.Option("--json", help="Print JSON")] = False) -> None:
    """Classify every page without converting."""
    a = analyze_pdf(pdf)
    if json_output:
        print(a.model_dump_json(indent=2))
        return
    console.print(f"[bold]{a.file}[/bold]: {a.total_pages} pages - {a.digital_pages} digital, "
                  f"{a.scanned_pages} scanned, {a.mixed_pages} mixed, {a.uncertain_pages} uncertain")
    t = Table("Page", "Type", "Conf.", "Chars", "Images", "Recommended method", "Why")
    for p in a.pages:
        t.add_row(str(p.page), p.type.value, f"{p.classification_confidence:.2f}", str(p.text_length),
                  f"{p.image_coverage:.0%}", RECOMMENDED[p.type], "; ".join(p.reasons))
    console.print(t)


@app.command()
def convert(
    pdf: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output: Annotated[Optional[Path], typer.Option("--output", "-o", help="Markdown path (default: next to PDF)")] = None,
    language: LanguageOpt = "nep+eng", dpi: DpiOpt = 300, psm: PsmOpt = 3,
    preprocessing: PreOpt = Preprocessing.AUTO, llm: LlmOpt = False, llm_provider: ProviderOpt = "anthropic",
    page_separators: SepOpt = True, report: ReportOpt = True, overwrite: OverwriteOpt = False,
    review_threshold: ThresholdOpt = 60,
) -> None:
    """Convert one PDF to Markdown."""
    from .batch import convert_file

    s = _settings(language, dpi, psm, preprocessing, llm, llm_provider, page_separators, report, overwrite,
                  review_threshold)
    try:
        with console.status(f"Converting {pdf.name}..."):
            r = convert_file(pdf, output, s)
    except FileExistsError as e:
        console.print(str(e), style="yellow", markup=False)
        raise typer.Exit(1)
    t = Table("Page", "Type", "Method", "Quality", "OCR conf.", "Status")
    for p in r.pages:
        style = "green" if p.status == "OK" else "yellow" if p.status == "REVIEW_RECOMMENDED" else "red"
        t.add_row(str(p.page), p.type, p.method, str(p.quality_score),
                  "-" if p.ocr_confidence is None else f"{p.ocr_confidence:.0f}", f"[{style}]{p.status}[/{style}]")
    console.print(t)
    console.print(f"[bold green]Wrote[/bold green] {r.output} in {r.duration_seconds:.1f}s")
    for e in r.errors:
        console.print(e, style="red", markup=False)


@app.command("convert-folder")
def convert_folder(
    input_dir: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    output_dir: Annotated[Path, typer.Argument(file_okay=False)],
    recursive: Annotated[bool, typer.Option("--recursive", "-r")] = False,
    workers: Annotated[int, typer.Option(min=1, help="PDFs processed in parallel")] = 2,
    language: LanguageOpt = "nep+eng", dpi: DpiOpt = 300, psm: PsmOpt = 3,
    preprocessing: PreOpt = Preprocessing.AUTO, llm: LlmOpt = False, llm_provider: ProviderOpt = "anthropic",
    page_separators: SepOpt = True, report: ReportOpt = True, overwrite: OverwriteOpt = False,
    review_threshold: ThresholdOpt = 60,
) -> None:
    """Convert every PDF in a folder."""
    from .batch import convert_folder as run

    s = _settings(language, dpi, psm, preprocessing, llm, llm_provider, page_separators, report, overwrite,
                  review_threshold)
    summary = run(input_dir, output_dir, s, recursive=recursive, workers=workers)
    console.print(f"[bold]{summary['total']} PDFs[/bold]: [green]{summary['ok']} converted[/green], "
                  f"{summary['skipped']} skipped (output exists), [red]{summary['failed']} failed[/red]")
    for r in summary["results"]:
        if r["status"] == "failed":
            console.print(f"FAILED {r['file']}: {r['error']}", style="red", markup=False)
        elif r["status"] == "ok" and r["review_pages"]:
            console.print(f"[yellow]review[/yellow] {Path(r['file']).name}: pages {r['review_pages']}")
    console.print(f"Summary: {output_dir / 'batch_summary.json'}")


if __name__ == "__main__":
    app()
