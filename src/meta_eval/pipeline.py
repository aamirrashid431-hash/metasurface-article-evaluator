"""End-to-end Phase 1 pipeline connecting Harvester -> Parser/Extractor -> Physics Engine -> Reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from meta_eval.extractor.heuristics import extract_design_heuristics
from meta_eval.extractor.llm_extractor import extract_design_with_llm
from meta_eval.extractor.parser import parse_document, parse_file
from meta_eval.harvester.crossref import CrossrefHarvester, fetch_crossref_paper
from meta_eval.harvester.fulltext import fetch_full_text
from meta_eval.harvester.openalex import OpenAlexHarvester
from meta_eval.models import EvaluationReport, ExtractedDesign, FrequencyBand, PaperRecord
from meta_eval.physics.engine import evaluate_design
from meta_eval.reporting.dashboard import render_html_dashboard
from meta_eval.reporting.markdown import render_markdown_report


def evaluate_paper_record(
    paper: PaperRecord,
    *,
    fetch_fulltext: bool = True,
    use_llm: bool = False,
    cache_dir: Path | None = None,
) -> EvaluationReport:
    """Fetch full text (if requested), extract EM parameters, and evaluate with the physics engine."""
    if fetch_fulltext:
        ft = fetch_full_text(paper, cache_dir=cache_dir)
        doc = parse_document(ft, fallback_title=paper.title, fallback_abstract=paper.abstract or "")
    else:
        from meta_eval.extractor.parser import ParsedDocument

        doc = ParsedDocument(
            title=paper.title,
            abstract=paper.abstract or "",
            full_text=f"{paper.title}\n\n{paper.abstract or ''}".strip(),
            source_format="abstract_only",
        )

    design = extract_design_with_llm(doc) if use_llm else extract_design_heuristics(doc)
    if design.band == FrequencyBand.UNKNOWN and paper.band_hint != FrequencyBand.UNKNOWN:
        design.band = paper.band_hint
    return evaluate_design(paper, design)


def evaluate_doi(
    doi: str,
    *,
    fetch_fulltext: bool = True,
    use_llm: bool = False,
    check_comments: bool = True,
    cache_dir: Path | None = Path(".meta_eval_cache"),
) -> EvaluationReport:
    """Resolve a DOI via Crossref, check for existing Comments, and evaluate."""
    paper = fetch_crossref_paper(doi)
    if check_comments:
        comments: list[str] = []
        with OpenAlexHarvester() as oa:
            comments.extend(oa.check_existing_comments(paper))
        if not comments:
            with CrossrefHarvester() as cr:
                comments.extend(cr.check_existing_comments(paper))
        if comments:
            paper.has_existing_comment = True
            paper.existing_comment_dois = list(dict.fromkeys(paper.existing_comment_dois + comments))
    return evaluate_paper_record(paper, fetch_fulltext=fetch_fulltext, use_llm=use_llm, cache_dir=cache_dir)


def evaluate_local_file(
    file_path: Path,
    *,
    title: str | None = None,
    use_llm: bool = False,
) -> EvaluationReport:
    """Parse and evaluate a local PDF, JATS XML, HTML, or text article."""
    doc = parse_file(file_path)
    paper = PaperRecord(
        paper_id=file_path.stem,
        title=title or doc.title or file_path.stem,
        abstract=doc.abstract or None,
        source="local_file",
    )
    design = extract_design_with_llm(doc) if use_llm else extract_design_heuristics(doc)
    return evaluate_design(paper, design)


def scan_and_evaluate(
    bands: Iterable[FrequencyBand] = (FrequencyBand.MICROWAVE, FrequencyBand.TERAHERTZ),
    *,
    source: str = "auto",
    from_year: int = 2021,
    to_year: int | None = None,
    max_per_band: int = 15,
    open_access_only: bool = True,
    fetch_fulltext: bool = True,
    check_comments: bool = False,
    use_llm: bool = False,
    wos_only: bool = True,
    scie_only: bool = False,
    min_if: float = 0.0,
    cache_dir: Path | None = Path(".meta_eval_cache"),
    mailto: str | None = None,
) -> list[EvaluationReport]:
    """Systematically harvest microwave & THz papers and evaluate each one.

    source='auto' tries OpenAlex first and seamlessly falls back to Crossref on HTTP 429 / errors.
    """
    import httpx

    band_list = list(bands)
    papers: list[PaperRecord] = []

    if source in ("auto", "openalex"):
        try:
            with OpenAlexHarvester(mailto=mailto) as harvester:
                papers = harvester.harvest_bands(
                    bands=band_list,
                    from_year=from_year,
                    to_year=to_year,
                    open_access_only=open_access_only,
                    max_per_band=max_per_band,
                    check_comments=check_comments,
                    wos_only=wos_only,
                    scie_only=scie_only,
                    min_if=min_if,
                )
        except httpx.HTTPError:
            if source == "openalex":
                raise
            papers = []

    if not papers and source in ("auto", "crossref"):
        with CrossrefHarvester(mailto=mailto) as cr:
            papers = cr.harvest_bands(
                bands=band_list,
                from_year=from_year,
                to_year=to_year,
                max_per_band=max_per_band,
                check_comments=check_comments,
                wos_only=wos_only,
                scie_only=scie_only,
                min_if=min_if,
            )

    reports: list[EvaluationReport] = []
    for paper in papers:
        reports.append(
            evaluate_paper_record(
                paper,
                fetch_fulltext=fetch_fulltext,
                use_llm=use_llm,
                cache_dir=cache_dir,
            )
        )
    reports.sort(key=lambda r: (-r.total_score, r.paper.title))
    return reports


def run_benchmark_file(benchmark_path: Path) -> list[tuple[dict, EvaluationReport]]:
    """Evaluate a curated JSON benchmark dataset of known flawed and valid papers."""
    entries = json.loads(benchmark_path.read_text(encoding="utf-8"))
    results: list[tuple[dict, EvaluationReport]] = []
    for entry in entries:
        paper = PaperRecord.model_validate(entry["paper"])
        if "design" in entry and entry["design"]:
            design = ExtractedDesign.model_validate(entry["design"])
        else:
            from meta_eval.extractor.parser import ParsedDocument

            doc = ParsedDocument(
                title=paper.title,
                abstract=paper.abstract or "",
                full_text=entry.get("full_text") or f"{paper.title}\n\n{paper.abstract or ''}",
            )
            design = extract_design_heuristics(doc)
        report = evaluate_design(paper, design)
        results.append((entry, report))
    return results


def save_reports(reports: list[EvaluationReport], out_dir: Path, title: str = "Metasurface Article Triage Report") -> dict[str, Path]:
    """Write JSON, Markdown, and interactive HTML dashboard outputs to out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "triage_report.json"
    md_path = out_dir / "triage_report.md"
    html_path = out_dir / "triage_dashboard.html"

    json_path.write_text(
        json.dumps([r.model_dump(mode="json") for r in reports], indent=2),
        encoding="utf-8",
    )
    md_path.write_text(render_markdown_report(reports, title=title), encoding="utf-8")
    html_path.write_text(render_html_dashboard(reports, title=title), encoding="utf-8")
    return {"json": json_path, "markdown": md_path, "html": html_path}
