"""End-to-end validation test against real commented (flawed) and valid metasurface benchmarks."""

from __future__ import annotations

from pathlib import Path

from meta_eval.models import TriageTier
from meta_eval.pipeline import run_benchmark_file

BENCHMARK_PATH = Path(__file__).resolve().parent.parent / "benchmarks" / "papers.json"


def test_benchmark_precision_and_recall():
    results = run_benchmark_file(BENCHMARK_PATH)
    assert len(results) >= 9

    for entry, report in results:
        label = entry["label"]
        expected_flagged = bool(entry["expected_flagged"])
        expected_rules = set(entry.get("expected_rules") or [])
        triggered_rules = {f.rule_id for f in report.findings}
        predicted_flagged = report.triage_tier in (TriageTier.HIGH_PRIORITY, TriageTier.REVIEW)

        assert predicted_flagged == expected_flagged, (
            f"Benchmark '{label}' misclassified: expected_flagged={expected_flagged}, "
            f"got tier={report.triage_tier.value} (score={report.total_score}, rules={triggered_rules})"
        )
        for rule in expected_rules:
            assert rule in triggered_rules, (
                f"Benchmark '{label}' missing expected rule {rule}; got {triggered_rules}"
            )
