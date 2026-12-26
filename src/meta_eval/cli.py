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
    table.add_column("WoS / JIF", width=12)
    table.add_column("Year", justify="right", width=5)
    table.add_column("Title", max_width=46)
    table.add_column("Triggered Rules", max_width=24)

    for rep in reports:
        rules = ", ".join(sorted({f.rule_id for f in rep.findings})) or "—"
        tier_txt = f"[{TIER_STYLE[rep.triage_tier]}]{rep.triage_tier.value}[/{TIER_STYLE[rep.triage_tier]}]"
        if rep.paper.wos_indexed and rep.paper.impact_factor is not None:
            wos_txt = f"{rep.paper.wos_edition} {rep.paper.impact_factor:.1f}"
        elif rep.paper.wos_edition:
            wos_txt = rep.paper.wos_edition
        else:
            wos_txt = "—"
        table.add_row(
            tier_txt,
            f"{rep.total_score:.1f}",
            rep.design.band.value,
            wos_txt,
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
@click.option("--wos-only/--include-non-wos", default=True, show_default=True, help="Restrict to Web of Science (SCIE/ESCI) journals with official JIF.")
@click.option("--scie-only", is_flag=True, default=False, help="Require SCIE only (exclude ESCI journals).")
@click.option("--min-if", type=float, default=0.0, show_default=True, help="Minimum Clarivate Journal Impact Factor.")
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
    wos_only: bool,
    scie_only: bool,
    min_if: float,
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
        f"(from {from_year}, max {max_per_band}/band, wos_only={wos_only}, scie_only={scie_only})..."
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
        wos_only=wos_only,
        scie_only=scie_only,
        min_if=min_if,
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


def _load_unit_cell(preset: str | None, spec_file: Path | None):
    import json

    from meta_eval.simulator import UnitCellSpec, get_preset_unit_cell

    if spec_file is not None:
        return UnitCellSpec.model_validate(json.loads(spec_file.read_text(encoding="utf-8")))
    if preset:
        return get_preset_unit_cell(preset)
    raise click.UsageError("Provide either --preset <name> or --spec <file.json>.")


@main.command()
@click.option("--preset", type=str, default=None, help="Built-in preset (e.g. zhou_2019_wrcm, lu_2018_symmetry, diagonal_cutwire, salisbury_screen, symmetric_patch).")
@click.option("--spec", "spec_file", type=click.Path(exists=True, path_type=Path), default=None, help="Path to a UnitCellSpec JSON file.")
@click.option(
    "--backend",
    type=click.Choice(["auto", "metasurface_sim", "builtin"], case_sensitive=False),
    default="auto",
    show_default=True,
    help="EM solver backend ('auto' uses conformal metasurface-sim RWG EFIE-MoM when installed).",
)
@click.option("--grid", type=int, default=None, help="Override N x N rooftop grid resolution (builtin backend only).")
@click.option("--sweep-tand", is_flag=True, default=False, help="Run substrate tan_d sensitivity sweep (0, 0.01, 0.025, 0.05).")
@click.option("--export-cad", is_flag=True, default=False, help="Also export CST VBA (.bas) and HFSS PyAEDT (.py) verification scripts.")
@click.option("--out", type=click.Path(path_type=Path), default=Path("runs/simulation"), show_default=True)
def simulate(
    preset: str | None,
    spec_file: Path | None,
    backend: str,
    grid: int | None,
    sweep_tand: bool,
    export_cad: bool,
    out: Path,
) -> None:
    """Phase 2: Run full-wave EM verification & plot results (Conformal RWG EFIE-MoM or builtin rooftop SD-MoM)."""
    import json

    from meta_eval.cad import generate_cst_vba, generate_hfss_pyaedt
    from meta_eval.simulator import plot_verification_suite, run_loss_tangent_sweep, simulate_unit_cell

    spec = _load_unit_cell(preset, spec_file)
    console.print(
        f"[bold]Running full-wave verification ({backend}):[/bold] {spec.name} "
        f"({spec.freq_start_ghz}–{spec.freq_stop_ghz} GHz, {spec.num_freqs} pts)"
    )
    sim = simulate_unit_cell(spec, nx=grid, ny=grid, backend=backend.lower())

    sweep_res = None
    if sweep_tand:
        console.print("[bold]Running substrate tan_d sensitivity sweep...[/bold]")
        sweep_res = run_loss_tangent_sweep(spec, nx=grid, ny=grid, backend=backend.lower())

    out.mkdir(parents=True, exist_ok=True)
    sim_json = out / f"{spec.name}_simulation.json"
    sim_json.write_text(json.dumps(sim.model_dump(mode="json"), indent=2), encoding="utf-8")
    plot_path = plot_verification_suite(spec, sim, out / f"{spec.name}_verification.png", tan_d_sweep=sweep_res)

    console.print(f"[bold]Backend:[/bold] {sim.solver_backend} | [bold]Verdict:[/bold] {sim.verdict.value}")
    console.print(
        f"  Grid={sim.grid_nx}x{sim.grid_ny} | Max A_co={sim.max_a_co_only*100:.1f}% | "
        f"Max A_true={sim.max_a_true*100:.1f}% | Max PCR={sim.max_pcr*100:.1f}% | "
        f"Max Co-vs-True Gap={sim.max_absorption_gap*100:.1f}%"
    )
    console.print(f"  {sim.summary}")
    console.print(f"[green]Saved:[/green] {sim_json} | {plot_path}")

    if export_cad:
        cst_path = out / f"{spec.name}_cst.bas"
        hfss_path = out / f"{spec.name}_hfss.py"
        cst_path.write_text(generate_cst_vba(spec), encoding="utf-8")
        hfss_path.write_text(generate_hfss_pyaedt(spec), encoding="utf-8")
        console.print(f"[green]Exported CAD scripts:[/green] {cst_path} | {hfss_path}")


@main.command("export-cad")
@click.option("--preset", type=str, default=None, help="Built-in preset name.")
@click.option("--spec", "spec_file", type=click.Path(exists=True, path_type=Path), default=None, help="Path to UnitCellSpec JSON.")
@click.option("--target", type=click.Choice(["both", "cst", "hfss"], case_sensitive=False), default="both", show_default=True)
@click.option("--out", type=click.Path(path_type=Path), default=Path("runs/cad"), show_default=True)
def export_cad_cmd(preset: str | None, spec_file: Path | None, target: str, out: Path) -> None:
    """Export CST Studio Suite VBA (.bas) and/or ANSYS HFSS PyAEDT (.py) verification scripts."""
    from meta_eval.cad import generate_cst_vba, generate_hfss_pyaedt

    spec = _load_unit_cell(preset, spec_file)
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    if target.lower() in ("both", "cst"):
        p = out / f"{spec.name}_cst.bas"
        p.write_text(generate_cst_vba(spec), encoding="utf-8")
        written.append(p)
    if target.lower() in ("both", "hfss"):
        p = out / f"{spec.name}_hfss.py"
        p.write_text(generate_hfss_pyaedt(spec), encoding="utf-8")
        written.append(p)
    console.print("[green]Generated verification scripts:[/green] " + " | ".join(str(p) for p in written))


@main.command("verify-report")
@click.argument("report_json", type=click.Path(exists=True, path_type=Path))
@click.option(
    "--min-tier",
    type=click.Choice(["HIGH_PRIORITY", "REVIEW"], case_sensitive=False),
    default="REVIEW",
    show_default=True,
    help="Lowest triage tier to generate verification bundles for.",
)
@click.option("--out", type=click.Path(path_type=Path), default=Path("runs/verify_bundles"), show_default=True)
def verify_report_cmd(report_json: Path, min_tier: str, out: Path) -> None:
    """Generate editable UnitCellSpec + CST/HFSS verification scripts for flagged Phase 1 papers."""
    import json

    from meta_eval.cad import generate_cst_vba, generate_hfss_pyaedt, unit_cell_stub_from_report

    raw = json.loads(report_json.read_text(encoding="utf-8"))
    reports = [EvaluationReport.model_validate(item) for item in raw]
    allowed = {TriageTier.HIGH_PRIORITY} if min_tier.upper() == "HIGH_PRIORITY" else {TriageTier.HIGH_PRIORITY, TriageTier.REVIEW}

    out.mkdir(parents=True, exist_ok=True)
    count = 0
    for rep in reports:
        if rep.triage_tier not in allowed or rep.paper.has_existing_comment:
            continue
        stub = unit_cell_stub_from_report(rep)
        bundle_dir = out / stub.name
        bundle_dir.mkdir(parents=True, exist_ok=True)
        (bundle_dir / "unit_cell_stub.json").write_text(
            json.dumps(stub.model_dump(mode="json"), indent=2), encoding="utf-8"
        )
        (bundle_dir / f"{stub.name}_cst.bas").write_text(generate_cst_vba(stub), encoding="utf-8")
        (bundle_dir / f"{stub.name}_hfss.py").write_text(generate_hfss_pyaedt(stub), encoding="utf-8")
        count += 1
    console.print(f"[green]Generated {count} CST/HFSS verification bundle(s) in {out}[/green]")


@main.command("draft-comment")
@click.option("--report", "report_json", type=click.Path(exists=True, path_type=Path), required=True, help="Path to Phase 1 triage_report.json.")
@click.option("--doi", type=str, default=None, help="Select target paper by DOI (defaults to top-ranked paper in report).")
@click.option("--index", type=int, default=0, show_default=True, help="0-based index into triage_report.json when --doi is omitted.")
@click.option("--sim", "sim_json", type=click.Path(exists=True, path_type=Path), default=None, help="Optional Phase 2 simulation JSON to embed quantitative results.")
@click.option("--figure", "figure_path", type=click.Path(exists=True, path_type=Path), default=None, help="Optional verification PNG/PDF figure to include in the LaTeX draft.")
@click.option("--style", type=click.Choice(["auto", "mdpi", "ieee", "aip", "generic"], case_sensitive=False), default="auto", show_default=True)
@click.option("--authors", type=str, default="Aamir Rashid", show_default=True)
@click.option(
    "--affiliation",
    type=str,
    default="Department of Electronics Engineering, University of Engineering and Technology (UET), Taxila, Pakistan",
    show_default=True,
)
@click.option("--force", is_flag=True, default=False, help="Override editorial eligibility blockers (e.g. if already commented).")
@click.option("--out", type=click.Path(path_type=Path), default=Path("runs/comment_draft"), show_default=True)
def draft_comment_cmd(
    report_json: Path,
    doi: str | None,
    index: int,
    sim_json: Path | None,
    figure_path: Path | None,
    style: str,
    authors: str,
    affiliation: str,
    force: bool,
    out: Path,
) -> None:
    """Phase 3: Generate a collegial, journal-ready Comment manuscript (LaTeX + BibTeX + Cover Letter)."""
    import json

    from meta_eval.drafter import generate_comment_draft_bundle
    from meta_eval.harvester.crossref import normalize_doi
    from meta_eval.simulator import SimulationResult

    raw = json.loads(report_json.read_text(encoding="utf-8"))
    reports = [EvaluationReport.model_validate(item) for item in raw]
    if not reports:
        raise click.ClickException("Report JSON contains no articles.")

    target: EvaluationReport | None = None
    if doi:
        norm = normalize_doi(doi) or doi.strip().lower()
        target = next((r for r in reports if (r.paper.doi or "").lower() == norm or r.paper.paper_id.lower() == norm), None)
        if target is None:
            raise click.ClickException(f"DOI '{doi}' not found in {report_json}.")
    else:
        if not (0 <= index < len(reports)):
            raise click.ClickException(f"Index {index} out of range (0..{len(reports)-1}).")
        target = reports[index]

    sim = (
        SimulationResult.model_validate(json.loads(sim_json.read_text(encoding="utf-8")))
        if sim_json is not None
        else None
    )

    try:
        bundle = generate_comment_draft_bundle(
            target,
            out,
            sim=sim,
            figure_path=figure_path,
            style=None if style.lower() == "auto" else style.lower(),  # type: ignore[arg-type]
            authors=authors,
            affiliation=affiliation,
            force=force,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    console.print(f"[green]Generated Comment draft package in {out}:[/green]")
    console.print(f"  LaTeX:        {bundle.tex_path}")
    console.print(f"  BibTeX:       {bundle.bib_path}")
    console.print(f"  Cover Letter: {bundle.cover_letter_path}")
    console.print(f"  Checklist:    {bundle.checklist_path}")
    for w in bundle.editorial.warnings:
        console.print(f"  [yellow]Warning:[/yellow] {w}")


@main.command()
@click.option("--band", type=click.Choice(["both", "microwave", "terahertz"], case_sensitive=False), default="both", show_default=True)
@click.option("--source", type=click.Choice(["auto", "crossref", "openalex"], case_sensitive=False), default="auto", show_default=True)
@click.option("--from-year", type=int, default=2025, show_default=True)
@click.option("--to-year", type=int, default=None)
@click.option("--max-per-band", type=int, default=10, show_default=True)
@click.option("--wos-only/--include-non-wos", default=True, show_default=True, help="Restrict to Web of Science (SCIE/ESCI) journals with official JIF.")
@click.option("--scie-only", is_flag=True, default=False, help="Require SCIE only (exclude ESCI journals).")
@click.option("--min-if", type=float, default=0.0, show_default=True, help="Minimum Clarivate Journal Impact Factor.")
@click.option("--fulltext/--abstract-only", default=False, show_default=True)
@click.option("--check-comments/--no-check-comments", default=True, show_default=True)
@click.option("--use-llm", is_flag=True, default=False)
@click.option("--state", "state_path", type=click.Path(path_type=Path), default=Path(".meta_eval_state.json"), show_default=True)
@click.option("--out", type=click.Path(path_type=Path), default=Path("runs/watch_latest"), show_default=True)
@click.option("--mailto", type=str, default=None)
def watch(
    band: str,
    source: str,
    from_year: int,
    to_year: int | None,
    max_per_band: int,
    wos_only: bool,
    scie_only: bool,
    min_if: float,
    fulltext: bool,
    check_comments: bool,
    use_llm: bool,
    state_path: Path,
    out: Path,
    mailto: str | None,
) -> None:
    """Phase 3: Incremental recurring dual-band monitor (skips previously seen DOIs, emits digest + CAD stubs)."""
    from meta_eval.monitor import run_incremental_watch

    bands = (
        [FrequencyBand.MICROWAVE, FrequencyBand.TERAHERTZ]
        if band.lower() == "both"
        else [FrequencyBand(band.lower())]
    )
    summary = run_incremental_watch(
        bands=bands,
        source=source.lower(),
        from_year=from_year,
        to_year=to_year,
        max_per_band=max_per_band,
        fetch_fulltext=fulltext,
        check_comments=check_comments,
        use_llm=use_llm,
        wos_only=wos_only,
        scie_only=scie_only,
        min_if=min_if,
        state_path=state_path,
        out_dir=out,
        mailto=mailto,
    )
    console.print(
        f"[bold]Watch Complete:[/bold] harvested={summary.total_harvested} | "
        f"skipped_seen={summary.skipped_seen} | new={summary.new_evaluated} | "
        f"HIGH_PRIORITY={summary.new_high_priority} | REVIEW={summary.new_review} | "
        f"CAD bundles={summary.cad_bundles_generated}"
    )
    if summary.new_reports:
        _print_summary_table(summary.new_reports)
    console.print(
        f"[green]Digest saved:[/green] {summary.digest_paths['markdown']} | {summary.digest_paths['html']}"
    )


@main.command("watchlist")
@click.option("--state", "state_path", type=click.Path(path_type=Path), default=Path(".meta_eval_state.json"), show_default=True)
@click.option("--min-tier", type=click.Choice(["HIGH_PRIORITY", "REVIEW", "LOW_RISK", "PASS"], case_sensitive=False), default="REVIEW", show_default=True)
def watchlist_cmd(state_path: Path, min_tier: str) -> None:
    """Display tracked candidate articles and their workflow status from the persistent watchlist."""
    from meta_eval.monitor import WatchlistStore

    store = WatchlistStore(state_path)
    entries = store.list_entries(min_tier=TriageTier(min_tier.upper()))
    table = Table(title=f"Tracked Metasurface Candidates ({len(entries)} shown)", show_lines=True)
    table.add_column("Status", width=11)
    table.add_column("Tier", width=14)
    table.add_column("Score", justify="right", width=6)
    table.add_column("Band", width=10)
    table.add_column("DOI / ID", max_width=28)
    table.add_column("Title", max_width=48)
    for e in entries:
        table.add_row(e.status.value, e.triage_tier.value, f"{e.total_score:.1f}", e.band, e.doi or e.paper_id, e.title[:80])
    console.print(table)


@main.command("mark-status")
@click.argument("paper_id")
@click.argument("status", type=click.Choice(["NEW", "SIMULATING", "CONFIRMED", "DRAFTED", "SKIPPED", "PUBLISHED"], case_sensitive=False))
@click.option("--notes", type=str, default=None)
@click.option("--state", "state_path", type=click.Path(path_type=Path), default=Path(".meta_eval_state.json"), show_default=True)
def mark_status_cmd(paper_id: str, status: str, notes: str | None, state_path: Path) -> None:
    """Update a candidate paper's status in the persistent watchlist."""
    from meta_eval.monitor import WatchStatus, WatchlistStore

    store = WatchlistStore(state_path)
    try:
        entry = store.update_status(paper_id, WatchStatus(status.upper()), notes=notes)
    except KeyError as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(f"[green]Updated:[/green] {entry.doi or entry.paper_id} -> {entry.status.value}")


if __name__ == "__main__":
    main()
