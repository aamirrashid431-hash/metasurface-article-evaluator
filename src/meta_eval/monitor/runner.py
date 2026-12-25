"""Incremental weekly/recurring dual-band monitor runner and digest builder."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from meta_eval.cad import generate_cst_vba, generate_hfss_pyaedt, unit_cell_stub_from_report
from meta_eval.models import EvaluationReport, FrequencyBand, TriageTier
from meta_eval.monitor.state import WatchlistStore
from meta_eval.pipeline import evaluate_paper_record, save_reports
from meta_eval.harvester.crossref import CrossrefHarvester
from meta_eval.harvester.openalex import OpenAlexHarvester


@dataclass
class WatchRunSummary:
    total_harvested: int
    skipped_seen: int
    new_evaluated: int
    new_high_priority: int
    new_review: int
    cad_bundles_generated: int
    new_reports: list[EvaluationReport]
    digest_paths: dict[str, Path]


def run_incremental_watch(
    *,
    bands: Iterable[FrequencyBand] = (FrequencyBand.MICROWAVE, FrequencyBand.TERAHERTZ),
    source: str = "auto",
    from_year: int = 2024,
    to_year: int | None = None,
    max_per_band: int = 10,
    fetch_fulltext: bool = False,
    check_comments: bool = True,
    use_llm: bool = False,
    wos_only: bool = True,
    scie_only: bool = False,
    min_if: float = 0.0,
    state_path: Path = Path(".meta_eval_state.json"),
    out_dir: Path = Path("runs/watch_latest"),
    export_cad_for_flagged: bool = True,
    mailto: str | None = None,
    preharvested_reports: list[EvaluationReport] | None = None,
) -> WatchRunSummary:
    """Harvest microwave & THz papers, skip previously seen DOIs, evaluate new ones, and emit a digest."""
    import httpx

    store = WatchlistStore(state_path)
    band_list = list(bands)

    if preharvested_reports is not None:
        all_reports = list(preharvested_reports)
        total_harvested = len(all_reports)
    else:
        papers = []
        if source in ("auto", "openalex"):
            try:
                with OpenAlexHarvester(mailto=mailto) as oa:
                    papers = oa.harvest_bands(
                        bands=band_list,
                        from_year=from_year,
                        to_year=to_year,
                        open_access_only=True,
                        max_per_band=max_per_band,
                        check_comments=False,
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
                    check_comments=False,
                    wos_only=wos_only,
                    scie_only=scie_only,
                    min_if=min_if,
                )

        total_harvested = len(papers)
        # Filter unseen papers BEFORE expensive full-text / comment checks
        unseen_papers = [p for p in papers if not store.is_seen(p.paper_id, p.doi)]

        if check_comments and unseen_papers:
            with CrossrefHarvester(mailto=mailto) as cr:
                for p in unseen_papers:
                    c_dois = cr.check_existing_comments(p)
                    if c_dois:
                        p.has_existing_comment = True
                        p.existing_comment_dois = list(dict.fromkeys(p.existing_comment_dois + c_dois))

        all_reports = [
            evaluate_paper_record(p, fetch_fulltext=fetch_fulltext, use_llm=use_llm)
            for p in unseen_papers
        ]

    new_reports, already_recorded = store.record_reports(all_reports)
    skipped_seen = (total_harvested - len(all_reports)) + already_recorded
    new_reports.sort(key=lambda r: (-r.total_score, r.paper.title))

    date_tag = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    title = f"Metasurface Weekly Watch Digest ({date_tag})"
    digest_paths = save_reports(new_reports, out_dir, title=title)

    # Auto-generate CST/HFSS verification bundles for new HIGH_PRIORITY / REVIEW candidates
    cad_count = 0
    if export_cad_for_flagged:
        bundles_root = out_dir / "verify_bundles"
        for rep in new_reports:
            if rep.triage_tier not in (TriageTier.HIGH_PRIORITY, TriageTier.REVIEW) or rep.paper.has_existing_comment:
                continue
            stub = unit_cell_stub_from_report(rep)
            bdir = bundles_root / stub.name
            bdir.mkdir(parents=True, exist_ok=True)
            (bdir / "unit_cell_stub.json").write_text(
                json.dumps(stub.model_dump(mode="json"), indent=2), encoding="utf-8"
            )
            (bdir / f"{stub.name}_cst.bas").write_text(generate_cst_vba(stub), encoding="utf-8")
            (bdir / f"{stub.name}_hfss.py").write_text(generate_hfss_pyaedt(stub), encoding="utf-8")
            cad_count += 1

    return WatchRunSummary(
        total_harvested=total_harvested,
        skipped_seen=skipped_seen,
        new_evaluated=len(new_reports),
        new_high_priority=sum(1 for r in new_reports if r.triage_tier == TriageTier.HIGH_PRIORITY),
        new_review=sum(1 for r in new_reports if r.triage_tier == TriageTier.REVIEW),
        cad_bundles_generated=cad_count,
        new_reports=new_reports,
        digest_paths=digest_paths,
    )
