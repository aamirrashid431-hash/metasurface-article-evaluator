"""Convert Phase 1 EvaluationReports into editable UnitCellSpec stubs for CST/HFSS verification."""

from __future__ import annotations

import re

from meta_eval.models import EvaluationReport, FrequencyBand, SymmetryClass
from meta_eval.simulator.geometry import DielectricLayer, ShapePrimitive, UnitCellSpec


def _slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()[:40] or "candidate"


def unit_cell_stub_from_report(report: EvaluationReport) -> UnitCellSpec:
    """Create a pre-populated UnitCellSpec verification stub from an EvaluationReport.

    Uses extracted frequency bounds, periodicity, substrate thickness, er, tan_d, and
    places a representative starter resonator shape that the researcher refines from Fig. 1.
    """
    d = report.design
    p = report.paper
    is_thz = d.band == FrequencyBand.TERAHERTZ or (
        d.freq_max_ghz is not None and d.freq_max_ghz >= 500.0
    )

    # Frequency bounds (with sensible band defaults if only resonances were extracted)
    if d.freq_min_ghz and d.freq_max_ghz and d.freq_max_ghz > d.freq_min_ghz:
        f_start, f_stop = d.freq_min_ghz, d.freq_max_ghz
    elif d.resonance_freqs_ghz:
        f_lo = min(d.resonance_freqs_ghz)
        f_hi = max(d.resonance_freqs_ghz)
        f_start = max(0.1, f_lo * 0.8)
        f_stop = f_hi * 1.2
    else:
        f_start, f_stop = (1000.0, 5000.0) if is_thz else (8.0, 18.0)

    px = d.periodicity_x_mm or (0.040 if is_thz else 10.0)
    py = d.periodicity_y_mm or px
    thick = d.total_thickness_mm or (0.008 if is_thz else 1.6)
    er = d.substrate_er or 4.3
    tan_d = d.substrate_tan_d if d.substrate_tan_d is not None else 0.025
    t_metal = d.ground_thickness_mm or (0.0002 if is_thz else 0.035)

    # Starter resonator primitive (asymmetric diagonal strip if asymmetric, else square patch)
    if d.symmetry_class == SymmetryClass.ASYMMETRIC_ANISOTROPIC:
        shapes = [
            ShapePrimitive(
                kind="rect",
                operation="add",
                cx_mm=0.0,
                cy_mm=0.0,
                wx_mm=0.8 * px,
                wy_mm=0.18 * py,
                angle_deg=45.0,
                label="placeholder_asymmetric_resonator",
            )
        ]
    else:
        shapes = [
            ShapePrimitive(
                kind="rect",
                operation="add",
                cx_mm=0.0,
                cy_mm=0.0,
                wx_mm=0.65 * px,
                wy_mm=0.65 * py,
                angle_deg=0.0,
                label="placeholder_resonator",
            )
        ]

    rules_str = ", ".join(sorted({f.rule_id for f in report.findings}))
    return UnitCellSpec(
        name=_slug(p.doi or p.title),
        description=f"{p.title} | Flagged rules: {rules_str or 'none'} (refine shapes from Figure 1 before running)",
        doi=p.doi,
        period_x_mm=px,
        period_y_mm=py,
        layers=[
            DielectricLayer(
                name=d.substrate_material or "Substrate",
                thickness_mm=thick,
                er=er,
                tan_d=tan_d,
                mu_r=d.substrate_mu_r,
            )
        ],
        has_ground_plane=True if d.has_metal_ground_plane is None else d.has_metal_ground_plane,
        ground_thickness_mm=t_metal,
        metal_name=d.metal_material or "Copper",
        metal_thickness_mm=t_metal,
        metal_conductivity_s_m=None if d.metal_is_pec else (d.metal_conductivity_s_m or 5.8e7),
        shapes=shapes,
        freq_start_ghz=round(f_start, 4),
        freq_stop_ghz=round(f_stop, 4),
        num_freqs=25,
        theta_deg=0.0,
        claimed_absorption=d.claimed_absorption_min or d.claimed_peak_absorption,
    )
