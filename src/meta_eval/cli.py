"""Rich command-line interface for the Metasurface Article Evaluator."""

from __future__ import annotations

from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from meta_eval.models import EvaluationReport, FrequencyBand, TriageTier
from meta_eval.pipeline import (
    evaluate_doi,
    evaluate_local_file,
    run_benchmark_file,
    save_reports,
    scan_and_evaluate,
)

console = Console()

TIER_STYLE = {
    TriageTier.HIGH_PRIORITY: "bold red",
    TriageTier.REVIEW: "bold yellow",
    TriageTier.LOW_RISK: "cyan",
    TriageTier.PASS: "green",
}


def _print_summary_table(reports: list[EvaluationReport]) -> None:
    table = Table(title="Metasurface Evaluation Triage Summary", show_lines=True)
    table.add_column("Tier", width=14)
    table.add_column("Score", justify="right", width=6)
    table.add_column("Band", width=10)
    table.add_column("Year", justify="right", width=5)
    table.add_column("Title", max_width=52)
    table.add_column("Triggered Rules", max_width=28)

    for rep in reports:
        rules = ", ".join(sorted({f.rule_id for f in rep.findings})) or "—"
        tier_txt = f"[{TIER_STYLE[rep.triage_tier]}]{rep.triage_tier.value}[/{TIER_STYLE[rep.triage_tier]}]"
        table.add_row(
            tier_txt,
            f"{rep.total_score:.1f}",
            rep.design.band.value,
            str(rep.paper.year or "—"),
            rep.paper.title[:90],
            rules,
        )
    console.print(table)


@click.group()
@click.version_option(version="0.1.0")
def main() -> None:
    """Automated physics-based sanity checker for microwave & THz metasurface articles."""


@main.command()
@click.option(
    "--band",
    type=click.Choice(["both", "microwave", "terahertz"], case_sensitive=False),
    default="both",
    show_default=True,
    help="Target frequency band(s) to scan.",
)
@click.option(
    "--source",
    type=click.Choice(["auto", "crossref", "openalex"], case_sensitive=False),
    default="auto",
    show_default=True,
    help="Metadata source ('auto' tries OpenAlex then falls back to Crossref).",
)
@click.option("--from-year", type=int, default=2022, show_default=True, help="Earliest publication year.")
@click.option("--to-year", type=int, default=None, help="Latest publication year.")
@click.option("--max-per-band", type=int, default=10, show_default=True, help="Max articles harvested per band.")
@click.option("--oa-only/--all-access", default=True, show_default=True, help="Restrict to open-access articles (OpenAlex).")
@click.option("--fulltext/--abstract-only", default=True, show_default=True, help="Fetch full-text XML/PDF/HTML.")
@click.option("--check-comments", is_flag=True, default=False, help="Check for existing Comment articles.")
@click.option("--use-llm", is_flag=True, default=False, help="Augment extraction with Gemini (requires GEMINI_API_KEY).")
@click.option("--out", type=click.Path(path_type=Path), default=Path("runs/latest"), show_default=True)
@click.option("--mailto", type=str, default=None, help="Contact email for polite API pools.")
def scan(
    band: str,
    source: str,
    from_year: int,
    to_year: int | None,
    max_per_band: int,
    oa_only: bool,
    fulltext: bool,
    check_comments: bool,
    use_llm: bool,
    out: Path,
    mailto: str | None,
) -> None:
    """Harvest microwave and/or THz metasurface articles and run physics triage."""
    bands = (
        [FrequencyBand.MICROWAVE, FrequencyBand.TERAHERTZ]
        if band.lower() == "both"
        else [FrequencyBand(band.lower())]
    )
    console.print(
        f"[bold]Scanning ({source})[/bold] for bands={[b.value for b in bands]} "
        f"(from {from_year}, max {max_per_band}/band)..."
    )
    reports = scan_and_evaluate(
        bands=bands,
        source=source.lower(),
        from_year=from_year,
        to_year=to_year,
        max_per_band=max_per_band,
        open_access_only=oa_only,
        fetch_fulltext=fulltext,
        check_comments=check_comments,
        use_llm=use_llm,
        mailto=mailto,
    )
    _print_summary_table(reports)
    paths = save_reports(reports, out)
    console.print(f"\n[green]Saved reports:[/green] {paths['markdown']} | {paths['html']} | {paths['json']}")


@main.command("evaluate-doi")
@click.argument("doi")
@click.option("--fulltext/--abstract-only", default=True, show_default=True)
@click.option("--use-llm", is_flag=True, default=False)
@click.option("--out", type=click.Path(path_type=Path), default=Path("runs/single_doi"), show_default=True)
def evaluate_doi_cmd(doi: str, fulltext: bool, use_llm: bool, out: Path) -> None:
    """Evaluate a single published article by DOI."""
    console.print(f"[bold]Resolving and evaluating DOI:[/bold] {doi}")
    report = evaluate_doi(doi, fetch_fulltext=fulltext, use_llm=use_llm)
    _print_summary_table([report])
    for f in report.findings:
        console.print(f"  - [{f.severity.value.upper()}] {f.rule_id} ({f.rule_name}): {f.summary}")
    paths = save_reports([report], out, title=f"Audit: {report.paper.title}")
    console.print(f"\n[green]Saved reports:[/green] {paths['markdown']} | {paths['html']}")


@main.command("evaluate-file")
@click.argument("path", type=click.Path(exists=True, path_type=Path))
@click.option("--title", type=str, default=None, help="Optional override for article title.")
@click.option("--use-llm", is_flag=True, default=False)
@click.option("--out", type=click.Path(path_type=Path), default=Path("runs/local_file"), show_default=True)
def evaluate_file_cmd(path: Path, title: str | None, use_llm: bool, out: Path) -> None:
    """Evaluate a local PDF, JATS XML, HTML, or text article."""
    report = evaluate_local_file(path, title=title, use_llm=use_llm)
    _print_summary_table([report])
    for f in report.findings:
        console.print(f"  - [{f.severity.value.upper()}] {f.rule_id} ({f.rule_name}): {f.summary}")
    paths = save_reports([report], out, title=f"Audit: {report.paper.title}")
    console.print(f"\n[green]Saved reports:[/green] {paths['markdown']} | {paths['html']}")


@main.command()
@click.option(
    "--file",
    "benchmark_file",
    type=click.Path(exists=True, path_type=Path),
    default=Path("benchmarks/papers.json"),
    show_default=True,
)
@click.option("--out", type=click.Path(path_type=Path), default=Path("runs/benchmark"), show_default=True)
def benchmark(benchmark_file: Path, out: Path) -> None:
    """Run validation benchmark against known commented (flawed) and valid metasurface papers."""
    results = run_benchmark_file(benchmark_file)
    reports = [rep for _, rep in results]
    _print_summary_table(reports)

    tp = fp = tn = fn = 0
    for entry, rep in results:
        expected_flagged = bool(entry["expected_flagged"])
        predicted_flagged = rep.triage_tier in (TriageTier.HIGH_PRIORITY, TriageTier.REVIEW)
        if expected_flagged and predicted_flagged:
            tp += 1
        elif not expected_flagged and predicted_flagged:
            fp += 1
        elif not expected_flagged and not predicted_flagged:
            tn += 1
        else:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    console.print(
        f"\n[bold]Benchmark Metrics:[/bold] TP={tp} FP={fp} TN={tn} FN={fn} | "
        f"Precision={precision*100:.1f}% | Recall={recall*100:.1f}%"
    )
    paths = save_reports(reports, out, title="Metasurface Evaluator — Benchmark Validation")
    console.print(f"[green]Saved benchmark dashboard:[/green] {paths['html']}")


if __name__ == "__main__":
    main()
