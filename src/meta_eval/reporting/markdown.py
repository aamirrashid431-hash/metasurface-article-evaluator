"""Markdown triage report and per-article audit sheet generator."""

from __future__ import annotations

from meta_eval.models import EvaluationReport, TriageTier


def _fmt_band(report: EvaluationReport) -> str:
    d = report.design
    if d.freq_min_ghz and d.freq_max_ghz:
        if d.freq_max_ghz >= 500:
            return f"{d.freq_min_ghz/1000:.2f}–{d.freq_max_ghz/1000:.2f} THz"
        return f"{d.freq_min_ghz:.2f}–{d.freq_max_ghz:.2f} GHz"
    if d.resonance_freqs_ghz:
        vals = ", ".join(
            f"{f/1000:.2f} THz" if f >= 500 else f"{f:.2f} GHz" for f in d.resonance_freqs_ghz[:3]
        )
        return vals
    return d.band.value


def render_markdown_report(reports: list[EvaluationReport], title: str = "Metasurface Article Triage Report") -> str:
    """Render a prioritized Markdown leaderboard plus detailed audit sections."""
    sorted_reports = sorted(reports, key=lambda r: (-r.total_score, r.paper.title))
    counts = {tier: sum(1 for r in sorted_reports if r.triage_tier == tier) for tier in TriageTier}

    lines: list[str] = [
        f"# {title}",
        "",
        f"- **Total articles evaluated**: {len(sorted_reports)}",
        f"- **HIGH_PRIORITY**: {counts[TriageTier.HIGH_PRIORITY]} | "
        f"**REVIEW**: {counts[TriageTier.REVIEW]} | "
        f"**LOW_RISK**: {counts[TriageTier.LOW_RISK]} | "
        f"**PASS**: {counts[TriageTier.PASS]}",
        "",
        "> **Scientific integrity note:** Automated flags indicate *candidate physical or simulation discrepancies* "
        "requiring independent full-wave re-simulation (e.g., CST/HFSS with dual-mode Floquet ports and realistic "
        "material dispersion) before drawing conclusions or drafting a Comment manuscript.",
        "",
        "## Triage Leaderboard",
        "",
        "| Rank | Tier | Score | Band | Year | Journal | WoS / JIF | Title | Triggered Rules |",
        "|---:|---|---:|---|---:|---|---|---|---|",
    ]

    for idx, rep in enumerate(sorted_reports, start=1):
        rules = ", ".join(sorted({f.rule_id for f in rep.findings})) or "None"
        t_clean = rep.paper.title.replace("|", "\\|")
        j_clean = (rep.paper.journal or "—").replace("|", "\\|")
        if rep.paper.wos_indexed and rep.paper.impact_factor is not None:
            wos_cell = f"{rep.paper.wos_edition} · IF {rep.paper.impact_factor:.1f}"
        elif rep.paper.wos_edition:
            wos_cell = rep.paper.wos_edition
        else:
            wos_cell = "—"
        url = rep.paper.url or (f"https://doi.org/{rep.paper.doi}" if rep.paper.doi else "")
        title_md = f"[{t_clean}]({url})" if url else t_clean
        comment_tag = " *(already commented)*" if rep.paper.has_existing_comment else ""
        lines.append(
            f"| {idx} | **{rep.triage_tier.value}** | {rep.total_score:.1f} | "
            f"{_fmt_band(rep)} | {rep.paper.year or '—'} | {j_clean} | {wos_cell} | {title_md}{comment_tag} | `{rules}` |"
        )

    lines.extend(["", "## Detailed Audit Sheets", ""])
    for rep in sorted_reports:
        if rep.triage_tier == TriageTier.PASS and not rep.findings:
            continue
        p = rep.paper
        d = rep.design
        lines.append(f"### [{rep.triage_tier.value} · {rep.total_score:.1f}/100] {p.title}")
        lines.append("")
        meta_bits = []
        if p.doi:
            meta_bits.append(f"**DOI:** https://doi.org/{p.doi}")
        if p.journal:
            meta_bits.append(f"**Journal:** {p.journal} ({p.year or 'n.d.'})")
        if p.wos_indexed and p.impact_factor is not None:
            meta_bits.append(f"**WoS:** {p.wos_edition} (IF {p.impact_factor:.1f})")
        elif p.wos_edition:
            meta_bits.append(f"**WoS:** {p.wos_edition}")
        if p.journal_policy:
            win = (
                f"{p.journal_policy.comment_window_months} mo window"
                if p.journal_policy.comment_window_months
                else "no fixed window"
            )
            meta_bits.append(f"**Comment Policy:** {'Yes' if p.journal_policy.accepts_comments else 'Check'} ({win})")
        lines.append(" | ".join(meta_bits))
        lines.append("")
        lines.append(
            f"- **Extracted Parameters**: Band=`{d.band.value}`, Freq=`{_fmt_band(rep)}`, "
            f"Thickness=`{f'{d.total_thickness_mm:.4g} mm' if d.total_thickness_mm else 'n/a'}`, "
            f"Period=`{f'{d.periodicity_x_mm:.4g} mm' if d.periodicity_x_mm else 'n/a'}`, "
            f"Symmetry=`{d.symmetry_class.value}`, Substrate=`{d.substrate_material or 'n/a'}` "
            f"(tan_d=`{d.substrate_tan_d if d.substrate_tan_d is not None else 'n/a'}`), "
            f"Formula=`{d.absorptivity_formula.value}`, BCs=`{d.boundary_conditions.value}`"
        )
        lines.append("")
        for f in rep.findings:
            lines.append(
                f"- **[{f.severity.value.upper()}] `{f.rule_id}` — {f.rule_name}** (+{f.score_contribution:.0f} pts): {f.summary}"
            )
            if f.metrics:
                m_str = ", ".join(f"`{k}={v}`" for k, v in f.metrics.items())
                lines.append(f"  - Metrics: {m_str}")
        if rep.recommended_actions:
            lines.append("")
            lines.append("**Recommended Next Steps:**")
            for act in rep.recommended_actions:
                lines.append(f"1. {act}")
        lines.append("")

    return "\n".join(lines)
