"""Drop-in high-fidelity Conformal Periodic RWG EFIE-MoM backend via `metasurface-sim`.

Translates `meta_eval.simulator.geometry.UnitCellSpec` directly into a conformal
`metasurface_sim.MetasurfaceStack` (eliminating rectangular-grid staircasing on
rotated strips, circular rings, and narrow split-ring gaps) and returns the exact
`meta_eval.simulator.sd_mom.SimulationResult` expected by all downstream reports,
sweeps, and LaTeX Comment drafters.
"""

from __future__ import annotations

import math

import numpy as np

from meta_eval.simulator.geometry import UnitCellSpec

try:
    import metasurface_sim as msim

    HAS_METASURFACE_SIM = True
except ImportError:  # pragma: no cover - optional high-fidelity backend
    msim = None  # type: ignore[assignment]
    HAS_METASURFACE_SIM = False


def unit_cell_spec_to_stack(spec: UnitCellSpec):
    """Convert a meta_eval UnitCellSpec into a conformal metasurface_sim.MetasurfaceStack."""
    if not HAS_METASURFACE_SIM:  # pragma: no cover
        raise ImportError(
            "metasurface-sim is not installed. Install it to enable the Conformal Periodic RWG EFIE-MoM backend."
        )

    from shapely.geometry import Polygon

    geom = Polygon()
    for sh in spec.shapes:
        if sh.kind == "rect":
            prim = msim.rect(
                msim.mm(sh.cx_mm),
                msim.mm(sh.cy_mm),
                msim.mm(sh.wx_mm),
                msim.mm(sh.wy_mm),
                angle_deg=sh.angle_deg,
            )
        else:
            prim = msim.circle(
                msim.mm(sh.cx_mm),
                msim.mm(sh.cy_mm),
                0.5 * msim.mm(sh.wx_mm),
                n_seg=36,
            )
        if sh.operation == "add":
            geom = prim if geom.is_empty else geom.union(prim)
        else:
            if not geom.is_empty:
                geom = geom.difference(prim)

    diel_layers = [
        msim.DielectricLayerSpec(
            material=msim.ConstantDielectric(
                name=lay.name,
                er=lay.er,
                tan_d=lay.tan_d,
                mu=lay.mu_r,
            ),
            thickness_m=msim.mm(lay.thickness_mm),
        )
        for lay in spec.layers
    ]

    if spec.sheet_resistance_ohm_sq is not None:
        cond = msim.ResistiveSheet(name=spec.metal_name, r_sheet_ohm_sq=spec.sheet_resistance_ohm_sq)
    elif spec.metal_conductivity_s_m is None:
        cond = msim.PEC()
    else:
        cond = msim.LossyMetal(name=spec.metal_name, conductivity_s_m=spec.metal_conductivity_s_m)

    planes = (
        [
            msim.PatternedPlane(
                geometry=geom,
                conductor=cond,
                thickness_m=msim.mm(spec.metal_thickness_mm),
                label=spec.metal_name,
            )
        ]
        if not geom.is_empty
        else []
    )

    gnd_cond = (
        msim.PEC()
        if spec.metal_conductivity_s_m is None or spec.sheet_resistance_ohm_sq is not None
        else msim.LossyMetal(name="Ground", conductivity_s_m=spec.metal_conductivity_s_m)
    )

    return msim.MetasurfaceStack(
        name=spec.name,
        period_x_m=msim.mm(spec.period_x_mm),
        period_y_m=msim.mm(spec.period_y_mm),
        dielectric_layers=diel_layers,
        planes=planes,
        has_ground_plane=spec.has_ground_plane,
        ground_conductor=gnd_cond,
        description=spec.description,
        doi=spec.doi,
    )


def simulate_with_metasurface_sim(
    spec: UnitCellSpec,
    *,
    h_max_mm: float | None = None,
    n_harmonics: int | None = None,
):
    """Run Conformal Periodic RWG EFIE-MoM via metasurface-sim and pack a meta_eval SimulationResult."""
    from meta_eval.simulator.sd_mom import FrequencyPointResult, SimulationResult, VerificationVerdict

    stack = unit_cell_spec_to_stack(spec)
    freqs = np.linspace(spec.freq_start_ghz, spec.freq_stop_ghz, spec.num_freqs)
    p_max_mm = max(spec.period_x_mm, spec.period_y_mm)
    h_max = msim.mm(h_max_mm) if h_max_mm is not None else msim.mm(p_max_mm / 10.0)

    res = msim.solve_rwg_mom(
        stack,
        freqs,
        theta_deg=spec.theta_deg,
        phi_deg=spec.phi_deg,
        n_harmonics=n_harmonics,
        h_max=h_max,
    )

    points: list[FrequencyPointResult] = []
    for i, f_ghz in enumerate(res.freqs_ghz):
        r_xx = complex(res.r_xx[i])
        r_xy = complex(res.r_xy[i])
        r_yx = complex(res.r_yx[i])
        r_yy = complex(res.r_yy[i])
        r_co_y_db = 20.0 * math.log10(max(abs(r_yy), 1e-6))
        r_cr_y_db = 20.0 * math.log10(max(abs(r_xy), 1e-6))

        points.append(
            FrequencyPointResult(
                freq_ghz=round(float(f_ghz), 5),
                r_xx_re=r_xx.real,
                r_xx_im=r_xx.imag,
                r_xy_re=r_xy.real,
                r_xy_im=r_xy.imag,
                r_yx_re=r_yx.real,
                r_yx_im=r_yx.imag,
                r_yy_re=r_yy.real,
                r_yy_im=r_yy.imag,
                r_co_y_db=round(r_co_y_db, 3),
                r_cross_y_db=round(r_cr_y_db, 3),
                a_co_only_y=round(float(np.clip(res.a_co_y[i], -0.05, 1.0)), 5),
                a_true_y=round(float(np.clip(res.a_true_y[i], -0.05, 1.0)), 5),
                a_co_only_x=round(float(np.clip(res.a_co_x[i], -0.05, 1.0)), 5),
                a_true_x=round(float(np.clip(res.a_true_x[i], -0.05, 1.0)), 5),
                pcr_y=round(float(res.pcr_y[i]), 5),
                pcr_x=round(float(res.pcr_x[i]), 5),
                grating_power_y=round(float(res.p_grating_ref_y[i] + res.p_grating_trans_y[i]), 5),
                r_uu_mag=round(float(abs(res.r_uu[i])), 5),
                r_vv_mag=round(float(abs(res.r_vv[i])), 5),
                delta_phi_uv_deg=round(float(res.phase_diff_uv_deg[i]), 2),
            )
        )

    max_a_co = max(max(p.a_co_only_y, p.a_co_only_x) for p in points)
    max_a_true = max(max(p.a_true_y, p.a_true_x) for p in points)
    max_pcr = max(max(p.pcr_y, p.pcr_x) for p in points)
    max_gap = max(max(p.a_co_only_y - p.a_true_y, p.a_co_only_x - p.a_true_x) for p in points)
    max_grating = max(p.grating_power_y for p in points)

    if max_pcr >= 0.45 and max_gap >= 0.20:
        verdict = VerificationVerdict.CONFIRMED_CROSS_POLARIZER
        summary = (
            f"[metasurface-sim RWG-MoM] Confirmed cross-polarization discrepancy: peak co-only absorption reaches "
            f"{max_a_co*100:.1f}%, but including R_xy reduces absorption by up to {max_gap*100:.1f}% "
            f"(peak PCR = {max_pcr*100:.1f}%, max true absorption = {max_a_true*100:.1f}%)."
        )
    elif max_grating >= 0.15 and max_gap >= 0.15:
        verdict = VerificationVerdict.CONFIRMED_GRATING_LOBE
        summary = (
            f"[metasurface-sim RWG-MoM] Confirmed grating-lobe leakage: up to {max_grating*100:.1f}% of incident power "
            f"scatters into higher-order Floquet modes, inflating apparent (0,0)-mode absorption by {max_gap*100:.1f}%."
        )
    elif spec.claimed_absorption is not None and (spec.claimed_absorption - max_a_true) >= 0.25:
        verdict = VerificationVerdict.CONFIRMED_DISCREPANCY
        summary = (
            f"[metasurface-sim RWG-MoM] Simulated true peak absorption ({max_a_true*100:.1f}%) falls well below "
            f"claimed absorption ({spec.claimed_absorption*100:.1f}%)."
        )
    else:
        verdict = VerificationVerdict.CONSISTENT
        summary = (
            f"[metasurface-sim RWG-MoM] Consistent response: peak true absorption = {max_a_true*100:.1f}%, "
            f"peak PCR = {max_pcr*100:.1f}%, max co-vs-true gap = {max_gap*100:.1f}%."
        )

    return SimulationResult(
        spec_name=spec.name,
        grid_nx=res.num_triangles,
        grid_ny=res.num_edges,
        solver_backend="metasurface_sim_rwg_mom",
        points=points,
        max_a_co_only=round(max_a_co, 4),
        max_a_true=round(max_a_true, 4),
        max_pcr=round(max_pcr, 4),
        max_absorption_gap=round(max_gap, 4),
        max_grating_power=round(max_grating, 4),
        verdict=verdict,
        summary=summary,
    )
