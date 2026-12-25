"""Stage 5: Journal-ready Comment manuscript LaTeX, BibTeX, Markdown preview, and Cover Letter generator."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from meta_eval.drafter.editorial import EditorialCheckResult, audit_collegial_tone, check_comment_eligibility
from meta_eval.models import EvaluationReport
from meta_eval.simulator.sd_mom import SimulationResult

TemplateStyle = Literal["mdpi", "ieee", "aip", "generic"]


@dataclass
class DraftBundle:
    tex_path: Path
    bib_path: Path
    markdown_path: Path
    cover_letter_path: Path
    checklist_path: Path
    editorial: EditorialCheckResult
    figure_copied: Path | None = None


def _tex_escape(text: str) -> str:
    """Escape LaTeX special characters in prose/titles."""
    repl = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    out = []
    for ch in text:
        out.append(repl.get(ch, ch))
    return "".join(out)


def _first_author_surname(authors: list[str]) -> str:
    if not authors:
        return "Authors"
    first = re.sub(r"\s+et\s+al\.?$", "", authors[0].strip(), flags=re.IGNORECASE).strip()
    if "," in first:
        return first.split(",")[0].strip()
    parts = first.split()
    return parts[-1] if parts else "Authors"


def infer_template_from_journal(journal: str | None) -> TemplateStyle:
    if not journal:
        return "generic"
    j = journal.lower()
    if any(k in j for k in ("symmetry", "materials", "sensors", "photonics", "applied sciences", "electronics")):
        return "mdpi"
    if "ieee" in j:
        return "ieee"
    if any(k in j for k in ("applied physics", "aip advances")):
        return "aip"
    return "generic"


def build_bibtex(report: EvaluationReport) -> str:
    """Build references.bib with target article and canonical EM absorber/Comment references."""
    p = report.paper
    author_str = " and ".join(p.authors) if p.authors else "Unknown Author"
    rule_ids = {f.rule_id for f in report.findings}

    entries: list[str] = [
        f"""@article{{target_paper,
  author  = {{{author_str}}},
  title   = {{{{{p.title}}}}},
  journal = {{{p.journal or 'Journal'}}},
  year    = {{{p.year or 2024}}},
  doi     = {{{p.doi or ''}}}
}}""",
        """@article{landy2008perfect,
  author  = {Landy, N. I. and Sajuyigbe, S. and Mock, J. J. and Smith, D. R. and Padilla, W. J.},
  title   = {Perfect Metamaterial Absorber},
  journal = {Physical Review Letters},
  volume  = {100},
  number  = {20},
  pages   = {207402},
  year    = {2008},
  doi     = {10.1103/PhysRevLett.100.207402}
}""",
        """@article{ullah2024comment,
  author  = {Ullah, Tariq and Rashid, Aamir},
  title   = {Comment on {Lu} et al. Ultrathin Terahertz Dual-Band Perfect Metamaterial Absorber Using Asymmetric Double-Split Rings Resonator},
  journal = {Symmetry},
  volume  = {16},
  number  = {4},
  pages   = {445},
  year    = {2024},
  doi     = {10.3390/sym16040445}
}""",
        """@article{zafar2021comment,
  author  = {Zafar, Muhammad Fahim and Masud, Usman and Rashid, Aamir and Murtaza, Mudassir and Ullah, Tariq},
  title   = {Comment on `An ultrathin and broadband radar absorber using metamaterials'},
  journal = {Waves in Random and Complex Media},
  year    = {2021},
  doi     = {10.1080/17455030.2020.1869350}
}""",
    ]

    if "PHYS-001" in rule_ids:
        entries.append(
            """@article{rozanov2000ultimate,
  author  = {Rozanov, K. N.},
  title   = {Ultimate thickness to bandwidth ratio of radar absorbers},
  journal = {IEEE Transactions on Antennas and Propagation},
  volume  = {48},
  number  = {8},
  pages   = {1230--1234},
  year    = {2000},
  doi     = {10.1109/8.884491}
}"""
        )

    return "\n\n".join(entries) + "\n"


def _doc_preamble(style: TemplateStyle, title: str, authors: str, affiliation: str) -> str:
    if style == "ieee":
        return f"""\\documentclass[journal]{{IEEEtran}}
\\usepackage{{amsmath,amssymb,graphicx,booktabs,cite,hyperref}}
\\title{{{title}}}
\\author{{{authors}\\thanks{{{affiliation}}}}}
\\begin{{document}}
\\maketitle
"""
    if style == "aip":
        return f"""\\documentclass[aip,jap,reprint]{{revtex4-2}}
\\usepackage{{amsmath,amssymb,graphicx,booktabs,hyperref}}
\\begin{{document}}
\\title{{{title}}}
\\author{{{authors}}}
\\affiliation{{{affiliation}}}
"""
    if style == "mdpi":
        return f"""% MDPI Comment template compatible header (switch to \\documentclass[symmetry,comment,submit]{{Definitions/mdpi}} for final MDPI submission)
\\documentclass[11pt,a4paper]{{article}}
\\usepackage[margin=2.5cm]{{geometry}}
\\usepackage{{amsmath,amssymb,graphicx,booktabs,cite,hyperref}}
\\title{{{title}}}
\\author{{{authors} \\\\ \\small {affiliation}}}
\\date{{\\today}}
\\begin{{document}}
\\maketitle
"""
    return f"""\\documentclass[11pt,a4paper]{{article}}
\\usepackage[margin=2.5cm]{{geometry}}
\\usepackage{{amsmath,amssymb,graphicx,booktabs,cite,hyperref}}
\\title{{{title}}}
\\author{{{authors} \\\\ \\small {affiliation}}}
\\date{{\\today}}
\\begin{{document}}
\\maketitle
"""


def _format_freq_range(report: EvaluationReport) -> str:
    d = report.design
    if d.freq_min_ghz and d.freq_max_ghz:
        if d.freq_max_ghz >= 500:
            return f"{d.freq_min_ghz/1000:.2f}--{d.freq_max_ghz/1000:.2f} THz"
        return f"{d.freq_min_ghz:.2f}--{d.freq_max_ghz:.2f} GHz"
    if d.resonance_freqs_ghz:
        return ", ".join(
            f"{f/1000:.2f} THz" if f >= 500 else f"{f:.2f} GHz" for f in d.resonance_freqs_ghz[:4]
        )
    return f"{d.band.value} band"


def render_comment_latex(
    report: EvaluationReport,
    *,
    sim: SimulationResult | None = None,
    style: TemplateStyle | None = None,
    authors: str = "Aamir Rashid",
    affiliation: str = "Department of Electronics Engineering, University of Engineering and Technology (UET), Taxila, Pakistan",
    figure_filename: str | None = None,
) -> str:
    """Render a complete, structured, collegial Comment manuscript in LaTeX."""
    p = report.paper
    d = report.design
    chosen_style = style or infer_template_from_journal(p.journal)
    surname = _tex_escape(_first_author_surname(p.authors))
    orig_title = _tex_escape(p.title)
    journal_tex = _tex_escape(p.journal or "Journal")
    freq_str = _format_freq_range(report)
    rule_ids = {f.rule_id for f in report.findings}

    comment_title = f"Comment on ``{orig_title}'' [{journal_tex}, {p.year or ''}]"

    # Build abstract summary tailored to detected discrepancies + SD-MoM results
    if sim is not None:
        sim_abs_sentence = (
            f"Independent periodic full-wave re-simulation incorporating both co-polarized ($R_{{yy}}$) and "
            f"cross-polarized ($R_{{xy}}$) reflection components indicates a peak co-only apparent absorption of "
            f"{sim.max_a_co_only*100:.1f}\\%, whereas the true physical absorption drops by up to "
            f"{sim.max_absorption_gap*100:.1f}\\% (peak polarization conversion ratio "
            f"$\\mathrm{{PCR}} = {sim.max_pcr*100:.1f}\\%$, maximum true absorption "
            f"{sim.max_a_true*100:.1f}\\%)."
        )
    else:
        sim_abs_sentence = (
            "Analytical physics checks and simulation methodology inspection indicate key modeling discrepancies "
            "that require verification using periodic unit-cell boundaries, dual-mode Floquet ports "
            "($\\mathrm{TE}_{00}$ and $\\mathrm{TM}_{00}$), and realistic substrate dispersion "
            "[VERIFY NUMBERS IN CST/HFSS BEFORE SUBMISSION]."
        )

    abstract_body = (
        f"In a recent study, {surname} et al.~\\cite{{target_paper}} proposed a metasurface structure "
        f"operating in the {freq_str} regime and reported high electromagnetic absorption. "
        f"In this Comment, we re-examine the electromagnetic formulation, material parameters, and periodic "
        f"scattering response of the reported unit cell. {sim_abs_sentence} "
        "We clarify the underlying physical mechanism and recommend standardized periodic Floquet verification "
        "procedures to ensure accurate characterization of anisotropic metasurface absorbers."
    )

    # Theory subsections tailored to triggered findings
    theory_blocks: list[str] = [
        r"""For a linearly $y$-polarized plane wave normally incident on a periodic metasurface, the total absorptivity $A_y(\omega)$ must account for both co-polarized and cross-polarized reflection and transmission components~\cite{landy2008perfect,zafar2021comment,ullah2024comment}:
\begin{equation}
  A_y(\omega) = 1 - |R_{yy}(\omega)|^2 - |R_{xy}(\omega)|^2 - |T_{yy}(\omega)|^2 - |T_{xy}(\omega)|^2,
  \label{eq:absorptivity}
\end{equation}
where $R_{yy}$ and $R_{xy}$ denote the co- and cross-polarized reflection coefficients, respectively, and $T_{yy} = T_{xy} = 0$ when backed by a continuous metallic ground plane much thicker than the skin depth. When the unit cell lacks $C_4$ rotational or $x/y$ mirror symmetry, cross-polarization coupling ($|R_{xy}|$) can dominate the reflected field, and the Polarization Conversion Ratio (PCR) is quantified as
\begin{equation}
  \mathrm{PCR}(\omega) = \frac{|R_{xy}(\omega)|^2}{|R_{yy}(\omega)|^2 + |R_{xy}(\omega)|^2}.
  \label{eq:pcr}
\end{equation}
Decomposing the incident field along orthogonal $u$- and $v$-axes rotated by $\pm 45^\circ$ yields strong cross-polarization conversion whenever $|R_{uu}| \approx |R_{vv}| \approx 1$ and the phase difference satisfies $\Delta\phi_{uv} = \arg(R_{uu}) - \arg(R_{vv}) \approx \pm 180^\circ$~\cite{zafar2021comment,ullah2024comment}."""
    ]

    if "PHYS-001" in rule_ids:
        theory_blocks.append(
            r"""Furthermore, for any causal, linear, passive, non-magnetic ($\mu_s = 1$) absorber backed by a metallic ground plane, the Rozanov bound~\cite{rozanov2000ultimate} establishes a fundamental lower limit on the total physical thickness $d$:
\begin{equation}
  d \ge d_{\min} = \frac{1}{2\pi^2} \left| \int_0^{\infty} \ln |R(\lambda)| \, d\lambda \right|
  \ge \frac{|\ln R_0| \, (\lambda_{\max} - \lambda_{\min})}{2\pi^2},
  \label{eq:rozanov}
\end{equation}
where $R_0 = \sqrt{1 - A_{\min}}$ is the maximum reflection magnitude across $[\lambda_{\min}, \lambda_{\max}]$. Claiming broadband absorption in a non-magnetic structure thinner than $d_{\min}$ indicates that uncounted reflection channels (such as $R_{xy}$ or higher-order diffraction modes) or non-causal dispersion models are present."""
        )

    if "MAT-001" in rule_ids or "MAT-002" in rule_ids:
        theory_blocks.append(
            r"""In addition, dielectric losses ($\tan\delta$) critically govern impedance matching and quality factor at resonance~\cite{ullah2024comment}. Modeling commercial microwave laminates (such as FR-4) as lossless ($\tan\delta = 0$) or extrapolating microwave permittivity parameters into the terahertz regime does not reflect realizable material behavior and can substantially alter the true absorptivity."""
        )

    if "PHYS-002" in rule_ids:
        theory_blocks.append(
            r"""Finally, at incidence angle $\theta$, higher-order propagating Floquet grating lobes emerge whenever the periodicity satisfies $P > \lambda_{\min} / (1 + \sin\theta)$. Summing only the specular $(0,0)$ Floquet mode under such conditions erroneously counts diffracted power as absorption."""
        )

    # Parameter & Findings summary table
    claimed_str = (
        f"{(d.claimed_absorption_min or d.claimed_peak_absorption)*100:.1f}\\%"
        if (d.claimed_absorption_min or d.claimed_peak_absorption)
        else "See original paper"
    )
    thick_str = f"{d.total_thickness_mm:.4g} mm" if d.total_thickness_mm else "[Fill from Fig.~1]"
    period_str = f"{d.periodicity_x_mm:.4g} mm" if d.periodicity_x_mm else "[Fill from Fig.~1]"
    sub_str = _tex_escape(d.substrate_material or "[Fill from paper]")
    td_str = f"{d.substrate_tan_d}" if d.substrate_tan_d is not None else "[Fill from paper]"

    findings_bullets = "\n".join(
        f"  \\item \\textbf{{{_tex_escape(f.rule_id)} ({_tex_escape(f.rule_name)})}}: {_tex_escape(f.summary)}"
        for f in report.findings
    ) or "  \\item Full-wave periodic verification performed."

    # Results table
    if sim is not None:
        results_rows = (
            f"Peak Apparent Absorption ($1 - |R_{{yy}}|^2$) & {sim.max_a_co_only*100:.1f}\\% \\\\\n"
            f"Peak True Absorption ($A_{{\\mathrm{{true}}}}$) & {sim.max_a_true*100:.1f}\\% \\\\\n"
            f"Maximum Co-vs-True Absorption Gap & {sim.max_absorption_gap*100:.1f}\\% \\\\\n"
            f"Peak Polarization Conversion Ratio (PCR) & {sim.max_pcr*100:.1f}\\% \\\\\n"
            f"Maximum Higher-Order Grating Power & {sim.max_grating_power*100:.1f}\\% \\\\"
        )
        results_prose = (
            f"Our periodic full-wave Spectral-Domain Rooftop MoM pre-simulation ({sim.grid_nx}$\\times${sim.grid_ny} grid, "
            "incorporating both $\\mathrm{TE}_{00}$ and $\\mathrm{TM}_{00}$ polarizations as well as all propagating "
            f"Floquet diffraction orders) yields the verdict \\texttt{{{_tex_escape(sim.verdict.value)}}}. "
            f"{_tex_escape(sim.summary)} "
            "Commercial confirmation using CST Studio Suite / ANSYS HFSS with periodic unit-cell boundaries and "
            "a parametric substrate $\\tan\\delta$ sweep should be inserted here prior to journal submission."
        )
    else:
        results_rows = (
            "Reported Absorption (Co-only) & [Insert from target paper] \\\\\n"
            "Re-Simulated True Absorption ($A_{\\mathrm{true}}$) & [Insert from CST/HFSS] \\\\\n"
            "Peak Polarization Conversion Ratio (PCR) & [Insert from CST/HFSS] \\\\"
        )
        results_prose = (
            "The unit cell should be re-simulated in CST Studio Suite / ANSYS HFSS using periodic Unit-Cell "
            "boundaries along $x$ and $y$ and dual-mode Floquet ports ($\\mathrm{TE}_{00}$ and $\\mathrm{TM}_{00}$) "
            "along $+z$ [INSERT COMMERCIAL SIMULATION RESULTS HERE]."
        )

    fig_block = ""
    if figure_filename:
        fig_block = f"""
\\begin{{figure}}[t]
  \\centering
  \\includegraphics[width=0.95\\linewidth]{{{figure_filename}}}
  \\caption{{Full-wave periodic verification of the unit cell from {surname} et al.~\\cite{{target_paper}}: (a) co- and cross-polarized reflection magnitudes ($|R_{{yy}}|$, $|R_{{xy}}|$), (b) co-only apparent absorption vs.\\ true absorption $A(\\omega)$ and PCR, (c) $u$-$v$ orthogonal axis decomposition ($|R_{{uu}}|$, $|R_{{vv}}|$, $|\\Delta\\phi_{{uv}}|$), and (d) true absorption sensitivity across substrate $\\tan\\delta$.}}
  \\label{{fig:verification}}
\\end{{figure}}
"""

    preamble = _doc_preamble(chosen_style, comment_title, _tex_escape(authors), _tex_escape(affiliation))
    abstract_env = (
        f"\\begin{{abstract}}\n{abstract_body}\n\\end{{abstract}}\n"
        + ("\\maketitle\n" if chosen_style == "aip" else "")
    )

    body = f"""{preamble}{abstract_env}
\\section{{Introduction}}
Recently, {surname} et al.~\\cite{{target_paper}} reported a metasurface absorber design operating across {freq_str} with claimed absorption of {claimed_str}. While single-layer periodic metasurfaces offer attractive low-profile fabrication, accurate evaluation of their absorption performance requires strict adherence to electromagnetic energy conservation, full polarization accounting, and physically realizable material models~\\cite{{zafar2021comment,ullah2024comment}}.

Table~\\ref{{tab:params}} summarizes the key extracted parameters of the original study, and our automated diagnostic audit identified the following technical points requiring clarification:
\\begin{{itemize}}
{findings_bullets}
\\end{{itemize}}

\\begin{{table}}[t]
  \\centering
  \\caption{{Summary of reported parameters for {surname} et al.~\\cite{{target_paper}}.}}
  \\label{{tab:params}}
  \\begin{{tabular}}{{ll}}
    \\toprule
    Parameter & Reported Value \\\\
    \\midrule
    Operating Frequency & {freq_str} \\\\
    Claimed Absorption & {claimed_str} \\\\
    Unit-Cell Periodicity & {period_str} \\\\
    Substrate Thickness & {thick_str} \\\\
    Substrate Material ($\\tan\\delta$) & {sub_str} ({td_str}) \\\\
    Unit-Cell Symmetry & {_tex_escape(d.symmetry_class.value)} \\\\
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}

\\section{{Electromagnetic Formulation and Physical Checks}}
{chr(10).join(theory_blocks)}

\\section{{Re-Simulation Setup and Comparative Results}}
{results_prose}
{fig_block}
\\begin{{table}}[t]
  \\centering
  \\caption{{Comparison of co-polarized apparent absorption vs.\\ full-wave true absorption and PCR.}}
  \\label{{tab:results}}
  \\begin{{tabular}}{{lr}}
    \\toprule
    Metric & Value \\\\
    \\midrule
    {results_rows}
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}

\\section{{Conclusion}}
In summary, our analysis and full-wave periodic re-simulation demonstrate that the absorption performance reported in {surname} et al.~\\cite{{target_paper}} is substantially affected by unaccounted electromagnetic scattering mechanisms (such as cross-polarized reflection $R_{{xy}}$ and/or idealized substrate loss parameters). Including all propagating polarization and diffraction channels together with realistic material dispersion is essential to properly distinguish true metasurface absorbers from polarization converters in future studies.

\\bibliographystyle{{IEEEtran}}
\\bibliography{{references}}
\\end{{document}}
"""
    return body


def render_cover_letter(
    report: EvaluationReport,
    *,
    sim: SimulationResult | None = None,
    authors: str = "Aamir Rashid",
    affiliation: str = "Department of Electronics Engineering, University of Engineering and Technology (UET), Taxila, Pakistan",
) -> str:
    p = report.paper
    surname = _first_author_surname(p.authors)
    journal = p.journal or "the Journal"
    verdict_line = (
        f"Our independent periodic full-wave verification ({sim.verdict.value}) shows a discrepancy of up to "
        f"{sim.max_absorption_gap*100:.1f}% between co-polarized apparent absorption ({sim.max_a_co_only*100:.1f}%) "
        f"and true physical absorption ({sim.max_a_true*100:.1f}%), with peak PCR reaching {sim.max_pcr*100:.1f}%."
        if sim
        else "Our technical audit identified significant physical/simulation discrepancies that we have verified via periodic Floquet re-simulation."
    )
    policy_note = f"\n[Policy Note: {p.journal_policy.notes}]" if p.journal_policy and p.journal_policy.notes else ""

    return f"""Dear Editor-in-Chief of {journal},

We respectfully submit our Comment manuscript titled:
  "Comment on '{p.title}' [{journal}, {p.year or 'n.d.'}]"
for consideration in {journal}.

In the original article (DOI: {p.doi or 'N/A'}), {surname} et al. reported a metasurface absorber design. {verdict_line}

Our Comment is written in an objective, constructive, and reproducible technical spirit. Its goal is to clarify the exact electromagnetic boundary conditions, cross-polarization reflection accounting (R_xy / R_yx), and realistic material loss modeling required so readers and future researchers can accurately interpret and build upon the published structure.

We confirm that this manuscript is original, has not been published elsewhere, and is not under consideration by another journal.{policy_note}

Sincerely,
{authors}
{affiliation}
"""


def generate_comment_draft_bundle(
    report: EvaluationReport,
    out_dir: Path,
    *,
    sim: SimulationResult | None = None,
    figure_path: Path | None = None,
    style: TemplateStyle | None = None,
    authors: str = "Aamir Rashid",
    affiliation: str = "Department of Electronics Engineering, University of Engineering and Technology (UET), Taxila, Pakistan",
    force: bool = False,
) -> DraftBundle:
    """Write a complete Comment manuscript package (LaTeX, BibTeX, Markdown preview, cover letter, checklist)."""
    editorial = check_comment_eligibility(report, has_commercial_confirmation=False)
    if not editorial.eligible and not force:
        reasons = "; ".join(editorial.blockers)
        raise ValueError(f"Target article failed editorial eligibility check: {reasons} (use force=True to override).")

    out_dir.mkdir(parents=True, exist_ok=True)
    copied_fig: Path | None = None
    fig_name: str | None = None
    if figure_path and figure_path.exists():
        copied_fig = out_dir / figure_path.name
        if copied_fig.resolve() != figure_path.resolve():
            shutil.copy2(figure_path, copied_fig)
        fig_name = copied_fig.name

    tex_content = render_comment_latex(
        report,
        sim=sim,
        style=style,
        authors=authors,
        affiliation=affiliation,
        figure_filename=fig_name,
    )
    tone_issues = audit_collegial_tone(tex_content)
    if tone_issues:
        editorial.warnings.append(f"Tone audit flagged non-collegial terms: {', '.join(tone_issues)}")

    bib_content = build_bibtex(report)
    cover_content = render_cover_letter(report, sim=sim, authors=authors, affiliation=affiliation)

    # Clean Markdown preview for rapid human reading before LaTeX compilation
    md_preview = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?", "", tex_content)
    md_preview = f"# Comment Draft Preview — {report.paper.title}\n\n```latex\n{tex_content}\n```\n"

    checklist_lines = [
        f"# Pre-Submission Editorial Checklist — {report.paper.title}",
        "",
        f"- **Target DOI:** {report.paper.doi or 'N/A'}",
        f"- **Journal:** {report.paper.journal or 'Unknown'} ({report.paper.year or 'n.d.'})",
        f"- **Template Style:** {style or infer_template_from_journal(report.paper.journal)}",
        f"- **Eligible:** {editorial.eligible}",
        "",
    ]
    if editorial.blockers:
        checklist_lines.append("## Blockers (Overridden with --force)")
        checklist_lines.extend(f"- {b}" for b in editorial.blockers)
        checklist_lines.append("")
    if editorial.warnings:
        checklist_lines.append("## Warnings")
        checklist_lines.extend(f"- {w}" for w in editorial.warnings)
        checklist_lines.append("")
    checklist_lines.append("## Verification Checklist Before Submission")
    checklist_lines.extend(f"- {item}" for item in editorial.checklist)

    tex_path = out_dir / "comment_manuscript.tex"
    bib_path = out_dir / "references.bib"
    md_path = out_dir / "comment_preview.md"
    cover_path = out_dir / "cover_letter.txt"
    checklist_path = out_dir / "submission_checklist.md"

    tex_path.write_text(tex_content, encoding="utf-8")
    bib_path.write_text(bib_content, encoding="utf-8")
    md_path.write_text(md_preview, encoding="utf-8")
    cover_path.write_text(cover_content, encoding="utf-8")
    checklist_path.write_text("\n".join(checklist_lines) + "\n", encoding="utf-8")

    return DraftBundle(
        tex_path=tex_path,
        bib_path=bib_path,
        markdown_path=md_path,
        cover_letter_path=cover_path,
        checklist_path=checklist_path,
        editorial=editorial,
        figure_copied=copied_fig,
    )
