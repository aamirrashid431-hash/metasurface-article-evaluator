"""Unit tests for persistent watchlist state store and incremental monitor deduplication."""

from __future__ import annotations

from pathlib import Path

from meta_eval.models import TriageTier
from meta_eval.monitor import WatchStatus, WatchlistStore, run_incremental_watch
from meta_eval.pipeline import run_benchmark_file

BENCHMARK_PATH = Path(__file__).resolve().parent.parent / "benchmarks" / "papers.json"


def test_incremental_watch_deduplicates_across_runs_and_tracks_status(tmp_path: Path):
    reports = [rep for _, rep in run_benchmark_file(BENCHMARK_PATH)]
    state_file = tmp_path / "state.json"

    # Run 1: all benchmark papers are new; flagged ones without existing comments get CAD bundles
    run1 = run_incremental_watch(
        state_path=state_file,
        out_dir=tmp_path / "run1",
        preharvested_reports=reports,
    )
    assert run1.total_harvested == len(reports)
    assert run1.skipped_seen == 0
    assert run1.new_evaluated == len(reports)
    assert run1.new_high_priority == 5
    # 5 flawed benchmark papers: 3 have existing comments, 2 synthetic ones do not -> 2 CAD bundles!
    assert run1.cad_bundles_generated == 2
    assert run1.digest_paths["markdown"].exists()
    assert run1.digest_paths["html"].exists()

    # Run 2 with same papers: all must be skipped as already seen!
    run2 = run_incremental_watch(
        state_path=state_file,
        out_dir=tmp_path / "run2",
        preharvested_reports=reports,
    )
    assert run2.skipped_seen == len(reports)
    assert run2.new_evaluated == 0
    assert run2.cad_bundles_generated == 0

    # Watchlist status tracking
    store = WatchlistStore(state_file)
    high_entries = store.list_entries(min_tier=TriageTier.HIGH_PRIORITY)
    assert len(high_entries) == 5

    updated = store.update_status("benchmark:rozanov_violation_mw", WatchStatus.CONFIRMED, notes="Verified in CST")
    assert updated.status == WatchStatus.CONFIRMED
    assert updated.notes == "Verified in CST"
