# Metasurface Article Evaluator

Automated physics-based sanity checker and triage pipeline for published **microwave** and **terahertz (THz)** metasurface absorber and polarizer articles.

Motivated by published technical Comment articles documenting recurring simulation discrepancies in metasurface absorber literature—such as omitting cross-polarized reflection ($R_{xy}/R_{yx}$) in asymmetric single-layer designs ([Ullah & Rashid, *Symmetry* 2024](https://doi.org/10.3390/sym16040445); [Zafar, Masud, Rashid et al., *WRCM* 2021](https://doi.org/10.1080/17455030.2020.1869350)), using unrealistic lossless substrates (e.g., lossless FR-4 at THz), or violating causal thickness bounds.

> **Scientific Integrity Policy:** Automated flags highlight *candidate physical or simulation discrepancies* for independent full-wave re-simulation (e.g., CST/HFSS with periodic unit-cell boundaries, dual-mode Floquet ports, and realistic material dispersion). Never draft a Comment without verifying every finding through reproducible EM simulation.

---

## Phase 1 Architecture (Implemented)

1. **Stage 1 — Literature Harvester (`meta_eval.harvester`)**
   - Queries **OpenAlex** and **Crossref** across both **microwave** (GHz) and **terahertz** (THz) metasurface absorber literature.
   - Filters out existing Comment/Erratum articles and optionally checks whether a target paper has already been commented on.
   - Tags journals with Comment-submission policy metadata and fetches/caches clean full text (**JATS XML** for MDPI/PLOS, **PDF**, **HTML**, or abstract fallback).
2. **Stage 2 — Parser & Structured Extractor (`meta_eval.extractor`)**
   - Parses JATS XML, PDF, HTML, and plain text.
   - Normalizes all frequencies to GHz ($1\text{ THz} = 1000\text{ GHz}$) and dimensions to mm ($1\ \mu\text{m} = 10^{-3}\text{ mm}$).
   - Extracts operating bands, resonance frequencies, claimed absorption, periodicity, thickness, unit-cell symmetry class, substrate $\varepsilon_r$ and $\tan\delta$, resistive loading, absorptivity formula, solver, and boundary conditions.
   - Works **100% offline/keyless** via deterministic heuristics, with an optional `--use-llm` Gemini hybrid mode (`GEMINI_API_KEY`).
3. **Stage 3 — Deterministic EM Physics Rule Engine (`meta_eval.physics`)**
   - **`PHYS-001` — Rozanov Causal Thickness Bound:** Checks $d_{\min} = \frac{1}{2\pi^2 \mu_s}\left|\int \ln |R(\lambda)|\, d\lambda\right|$ (analytical band bound and exact curve integral).
   - **`SIM-001` — Cross-Polarization Omission:** Flags asymmetric/anisotropic absorbers computing $A(\omega)=1-|S_{11}|^2-|S_{21}|^2$ without $|R_{xy}|^2$.
   - **`SIM-002` — PEC/PMC Boundary Conditions on Asymmetric Cell:** Flags mirror-enforcing walls that mathematically suppress cross-pol reflection.
   - **`SIM-003` — Unexplained Broadband Single-Layer Absorption:** Flags single-layer metal-dielectric designs claiming $\text{FBW} \ge 35\%$ and $\ge 85\%$ absorption with no resistive/magnetic loss mechanism and no $R_{xy}$ verification.
   - **`MAT-001` — Lossless Absorber Paradox:** Flags $\tan\delta = 0$ + PEC (energy conservation violation) or ideal lossless commercial substrates.
   - **`MAT-002` — Out-of-Band Substrate Models:** Flags microwave laminates (e.g., FR-4) applied at THz frequencies or unphysically low $\tan\delta$.
   - **`MAT-003` — Ground-Plane Skin-Depth Check:** Flags metallic ground planes thinner than $1.5\delta$ while assuming $T(\omega)=0$.
   - **`PHYS-002` — Grating Lobe / Higher-Order Floquet Onset:** Checks $P > \lambda_{\min}/(1+\sin\theta_{\max})$ at normal and claimed oblique incidence.
   - **`DATA-001` — Passivity & Curve Forensics:** Checks $A \le 1$, $|R_{co}|^2+|R_{cr}|^2 \le 1$, and digitized $A(f)$ vs. $1-|S_{11}|^2$.
4. **Reporting & Triage Dashboard (`meta_eval.reporting`)**
   - Exports ranked **JSON**, **Markdown** audit sheets (with CST/HFSS verification checklists), and a self-contained filterable **HTML Triage Dashboard**.

---

## Phase 2 Architecture (Implemented)

5. **Tier 4a — Fast Full-Wave Periodic Pre-Simulator (`meta_eval.simulator`)**
   - **Spectral-Domain Rooftop Method of Moments (SD-MoM)** (`sd_mom.py`): Pure NumPy/SciPy full-wave periodic EFIE solver with overflow-safe multilayer dielectric Green's function and folded-FFT Toeplitz assembly.
   - Computes the full $2 \times 2$ Jones reflection matrix $(R_{xx}, R_{xy}, R_{yx}, R_{yy})$, all higher-order propagating Floquet grating-lobe powers, co-only vs. true absorption ($A_{\text{co}}$ vs. $A_{\text{true}}$), Polarization Conversion Ratio ($\text{PCR}$), and $\pm 45^\circ$ $u$-$v$ orthogonal axis magnitude/phase decomposition ($|R_{uu}|, |R_{vv}|, \Delta\phi_{uv}$).
   - Automated **substrate $\tan\delta$ sensitivity sweeps** and 4-panel Comment-style verification figures (`sweeps.py`).
   - Built-in presets (`geometry.py`): `salisbury_screen` (analytical 100% absorption), `symmetric_patch` (zero cross-pol control), `diagonal_cutwire`, `zhou_2019_wrcm`, and `lu_2018_symmetry`.
6. **Tier 4b — Commercial Solver Script Generators (`meta_eval.cad`)**
   - **CST Studio Suite VBA (`.bas`)** (`cst_macro.py`): Auto-generates periodic Unit-Cell boundaries, dual-mode (or 10-mode grating-lobe) Floquet ports (`TE00` + `TM00`), Frequency Domain Solver setup, and parametric `tan_d` sweeps.
   - **ANSYS HFSS PyAEDT (`.py`)** (`hfss_pyaedt.py`): Auto-generates Primary/Secondary lattice pairs, Floquet port setup, interpolating frequency sweep, and Touchstone export.
   - **Phase 1 → Phase 2 Bridge** (`from_report.py`): Converts flagged `triage_report.json` candidates directly into editable `UnitCellSpec` + CST/HFSS verification bundles.

---

## Phase 3 Architecture (Implemented)

7. **Stage 5 — Human-in-the-Loop Comment Manuscript Drafter (`meta_eval.drafter`)**
   - **Multi-Journal LaTeX Generator** (`latex.py`): Generates collegial, strictly technical Comment drafts (`comment_manuscript.tex`, `references.bib`, `cover_letter.txt`, `submission_checklist.md`) supporting `mdpi` (*Symmetry*, *Materials*, *Sensors*, *Photonics*), `ieee` (`IEEEtran`), `aip` (`revtex4-2`), and `generic` templates.
   - Automatically embeds quantitative SD-MoM verification tables, 4-panel figures, full absorptivity/PCR/$u$-$v$/Rozanov equations, and canonical references.
   - **Editorial Guardrails** (`editorial.py`): Blocks targets that already have a published Comment (unless `--force`), checks journal Comment windows, enforces collegial tone (flags accusatory terms), and emits a mandatory CST/HFSS pre-submission verification checklist.
8. **Recurring Incremental Monitoring (`meta_eval.monitor` & GitHub Actions)**
   - **Persistent Watchlist Store** (`state.py`): Deduplicates previously seen DOIs in `.meta_eval_state.json` and tracks workflow status (`NEW → SIMULATING → CONFIRMED → DRAFTED → PUBLISHED`).
   - **Incremental Runner** (`runner.py`): Evaluates only newly published microwave & THz articles, auto-exports CST/HFSS verification stubs for new `HIGH_PRIORITY`/`REVIEW` finds, and writes weekly Markdown + HTML digests.
   - **GitHub Actions Cron** (`.github/workflows/weekly-scan.yml`): Scheduled weekly Monday scan uploading digest and verification artifacts automatically.

---

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 1. Run all tests and Phase 1 benchmark validation
pytest -v
meta-eval benchmark

# 2. Scan recent microwave & THz metasurface absorber papers
meta-eval scan --band both --from-year 2024 --max-per-band 10 --check-comments --out runs/scan_latest

# 3. Evaluate a specific DOI or local PDF/XML paper
meta-eval evaluate-doi 10.3390/sym10070293 --out runs/lu_2018
meta-eval evaluate-file path/to/paper.pdf --out runs/local_paper

# 4. Phase 2: Full-wave SD-MoM pre-simulation + tan_d sweep + CST/HFSS export
meta-eval simulate --preset zhou_2019_wrcm --sweep-tand --export-cad --out runs/sim_zhou
meta-eval simulate --preset lu_2018_symmetry --sweep-tand --export-cad --out runs/sim_lu2018

# 5. Generate CST/HFSS verification bundles for flagged Phase 1 papers
meta-eval verify-report runs/scan_latest/triage_report.json --out runs/verify_bundles

# 6. Phase 3: Draft a Comment manuscript (LaTeX + BibTeX + Cover Letter + Checklist)
meta-eval draft-comment --report runs/scan_latest/triage_report.json --index 0 --out runs/draft_01

# 7. Phase 3: Run incremental weekly monitor & inspect watchlist
meta-eval watch --band both --from-year 2025 --max-per-band 10 --out runs/watch_latest
meta-eval watchlist
meta-eval mark-status 10.1063/5.0221030 SIMULATING --notes "Re-simulating in CST"
```

---

## Roadmap

- **Phase 1 (Complete):** Literature Harvester + XML/PDF/Heuristic/Hybrid Extractor + Deterministic EM Physics Rule Engine + Benchmark Suite + HTML Triage Dashboard.
- **Phase 2 (Complete):** Full-Wave Spectral-Domain Rooftop MoM Pre-Simulator + $\tan\delta$ Sweeps + Verification Figures + CST VBA & HFSS PyAEDT Generators.
- **Phase 3 (Complete):** Human-in-the-Loop Multi-Journal LaTeX Comment Drafter + Editorial Guardrails + Persistent Incremental Watchlist + GitHub Actions Weekly Cron Workflow.
