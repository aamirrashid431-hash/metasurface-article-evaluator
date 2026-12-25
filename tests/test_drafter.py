"""Unit tests for Stage 5 Comment manuscript LaTeX drafter, BibTeX, and editorial guardrails."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from meta_eval.drafter import (
    audit_collegial_tone,
    build_bibtex,
    check_comment_eligibility,
    generate_comment_draft_bundle,
    infer_template_from_journal,
    render_comment_latex,
)
from meta_eval.pipeline import run_benchmark_file
from meta_eval.simulator import get_preset_unit_cell, simulate_unit_cell

BENCHMARK_PATH = Path(__file__).resolve().parent.parent / "benchmarks" / "papers.json"


def _get_benchmark_report(label: str):
    results = run_benchmark_file(BENCHMARK_PATH)
    return next(rep for entry, rep in results if entry["label"] == label)


def test_template_inference_and_editorial_guardrails():
    assert infer_template_from_journal("Symmetry") == "mdpi"
    assert infer_template_from_journal("IEEE Access") == "ieee"
    assert infer_template_from_journal("Journal of Applied Physics") == "aip"
    assert infer_template_from_journal("Waves in Random and Complex Media") == "generic"

    # Existing-comment paper must be blocked by default
    lu_rep = _get_benchmark_report("flawed_thz_lu_symmetry_2018")
    check = check_comment_eligibility(lu_rep)
    assert check.eligible is False
    assert any("already has a published Comment" in b for b in check.blockers)

    # Non-collegial tone auditor catches accusatory words
    assert audit_collegial_tone("This study reports a discrepancy in R_xy.") == []
    assert "faked" in audit_collegial_tone("The authors faked their data.")


def test_all_latex_templates_balanced_and_collegial():
    roz_rep = _get_benchmark_report("flawed_mw_rozanov_violation")
    bib = build_bibtex(roz_rep)
    assert "@article{target_paper" in bib
    assert "@article{rozanov2000ultimate" in bib
    assert "@article{ullah2024comment" in bib

    for style in ("mdpi", "ieee", "aip", "generic"):
        tex = render_comment_latex(roz_rep, style=style)
        begins = re.findall(r"\\begin\{([^}]+)\}", tex)
        ends = re.findall(r"\\end\{([^}]+)\}", tex)
        assert sorted(begins) == sorted(ends), f"Unbalanced LaTeX environments in style={style}"
        assert r"\label{eq:rozanov}" in tex
        assert audit_collegial_tone(tex) == []


def test_draft_bundle_blocks_already_commented_unless_forced(tmp_path: Path):
    zhou_rep = _get_benchmark_report("flawed_mw_zhou_wrcm")
    with pytest.raises(ValueError, match="already has a published Comment"):
        generate_comment_draft_bundle(zhou_rep, tmp_path / "blocked")

    # Force override with attached Phase 2 simulation + figure
    sim = simulate_unit_cell(get_preset_unit_cell("zhou_2019_wrcm"), nx=16, ny=16)
    dummy_fig = tmp_path / "verify_fig.png"
    dummy_fig.write_bytes(b"\x89PNG\r\n\x1a\n")

    bundle = generate_comment_draft_bundle(
        zhou_rep,
        tmp_path / "forced_draft",
        sim=sim,
        figure_path=dummy_fig,
        style="generic",
        force=True,
    )
    assert bundle.tex_path.exists()
    assert bundle.bib_path.exists()
    assert bundle.cover_letter_path.exists()
    assert bundle.checklist_path.exists()
    assert bundle.figure_copied is not None and bundle.figure_copied.exists()
    tex = bundle.tex_path.read_text(encoding="utf-8")
    assert "CONFIRMED\\_CROSS\\_POLARIZER" in tex
    assert r"\includegraphics[width=0.95\linewidth]{verify_fig.png}" in tex
