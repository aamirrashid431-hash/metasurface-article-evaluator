"""Loss-tangent (tan_d) sensitivity sweeps and publication-grade verification plots."""

from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from meta_eval.simulator.geometry import UnitCellSpec, rasterize_unit_cell
from meta_eval.simulator.sd_mom import SimulationResult, simulate_unit_cell


def run_loss_tangent_sweep(
    spec: UnitCellSpec,
    tan_d_values: list[float] | tuple[float, ...] = (0.0, 0.01, 0.025, 0.05),
    *,
    nx: int | None = None,
    ny: int | None = None,
    backend: str = "auto",
) -> dict[float, SimulationResult]:
    """Re-simulate the unit cell across multiple substrate tan_d values (as in Ullah & Rashid 2024 Fig. 6)."""
    results: dict[float, SimulationResult] = {}
    for td in tan_d_values:
        mod = spec.model_copy(deep=True)
        for layer in mod.layers:
            layer.tan_d = float(td)
        mod.name = f"{spec.name}_tand_{td:.3f}"
        results[float(td)] = simulate_unit_cell(mod, nx=nx, ny=ny, backend=backend)
    return results


def plot_verification_suite(
    spec: UnitCellSpec,
    sim: SimulationResult,
    out_path: Path,
    *,
    tan_d_sweep: dict[float, SimulationResult] | None = None,
) -> Path:
    """Generate a 4-panel Comment-style verification figure:
      (a) Unit-cell mask & |R_yy|, |R_xy| (dB)
      (b) Reported (Co-only) vs. True Absorption & PCR
      (c) u-v Orthogonal Axis Decomposition (|R_uu|, |R_vv|, and Delta phi)
      (d) Loss-tangent (tan_d) Sensitivity Sweep (or Unit-Cell Mask if no sweep provided)
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    freqs_ghz = np.array([p.freq_ghz for p in sim.points])
    is_thz = float(np.max(freqs_ghz)) >= 500.0
    x_freq = freqs_ghz / 1000.0 if is_thz else freqs_ghz
    x_label = "Frequency (THz)" if is_thz else "Frequency (GHz)"

    r_co_db = np.array([p.r_co_y_db for p in sim.points])
    r_cr_db = np.array([p.r_cross_y_db for p in sim.points])
    a_co = np.array([p.a_co_only_y for p in sim.points]) * 100.0
    a_true = np.array([p.a_true_y for p in sim.points]) * 100.0
    pcr = np.array([p.pcr_y for p in sim.points]) * 100.0
    r_uu = np.array([p.r_uu_mag for p in sim.points])
    r_vv = np.array([p.r_vv_mag for p in sim.points])
    dphi = np.array([p.delta_phi_uv_deg for p in sim.points])

    fig, axes = plt.subplots(2, 2, figsize=(13, 9), dpi=150)
    fig.suptitle(
        f"Full-Wave EM Verification ({sim.solver_backend}): {spec.name} [{sim.verdict.value}]",
        fontsize=13,
        fontweight="bold",
    )

    # Panel (a): Co- and Cross-polarized Reflection (dB)
    ax = axes[0, 0]
    ax.plot(x_freq, r_co_db, lw=2.0, label=r"$|R_{yy}|$ (co-pol)")
    ax.plot(x_freq, r_cr_db, lw=2.0, ls="--", label=r"$|R_{xy}|$ (cross-pol)")
    ax.axhline(-10.0, color="gray", ls=":", lw=1.0, label="-10 dB")
    ax.set_title("(a) Co- and Cross-Polarized Reflection (y-inc)")
    ax.set_xlabel(x_label)
    ax.set_ylabel("Magnitude (dB)")
    ax.set_ylim(-35, 2)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8.5)

    # Panel (b): Reported Co-Only Absorption vs True Absorption & PCR
    ax = axes[0, 1]
    ax.plot(x_freq, a_co, lw=2.0, ls="--", color="#ef4444", label=r"Co-only $1 - |R_{yy}|^2$ (reported)")
    ax.plot(x_freq, a_true, lw=2.2, color="#16a34a", label=r"True $A(\omega)$ (incl. $R_{xy}$ & grating)")
    ax.plot(x_freq, pcr, lw=2.0, ls="-.", color="#2563eb", label="PCR (%)")
    ax.set_title("(b) Reported vs. True Absorption & PCR")
    ax.set_xlabel(x_label)
    ax.set_ylabel("Percentage (%)")
    ax.set_ylim(-5, 105)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8.5)

    # Panel (c): u-v Decomposition (Magnitude & Phase Difference)
    ax = axes[1, 0]
    ax.plot(x_freq, r_uu, lw=2.0, color="#0f766e", label=r"$|R_{uu}|$")
    ax.plot(x_freq, r_vv, lw=2.0, ls="--", color="#7c3aed", label=r"$|R_{vv}|$")
    ax.set_title(r"(c) $u$-$v$ Axis Decomposition ($|R_{uu}|, |R_{vv}|$ & $\Delta\phi$)")
    ax.set_xlabel(x_label)
    ax.set_ylabel("Reflection Magnitude")
    ax.set_ylim(0.0, 1.15)
    ax.grid(True, alpha=0.3)
    ax2 = ax.twinx()
    ax2.plot(x_freq, np.abs(dphi), lw=1.6, ls=":", color="#ea580c", label=r"$|\Delta\phi_{uv}|$ (deg)")
    ax2.axhline(180.0, color="#ea580c", ls="--", lw=0.8, alpha=0.5)
    ax2.set_ylabel(r"$|\Delta\phi_{uv}|$ (deg)", color="#ea580c")
    ax2.set_ylim(0, 200)
    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, fontsize=8, loc="lower left")

    # Panel (d): Loss-tangent sweep or Rasterized Unit Cell Mask
    ax = axes[1, 1]
    if tan_d_sweep:
        for td, res in sorted(tan_d_sweep.items()):
            f_s = np.array([p.freq_ghz for p in res.points])
            xf_s = f_s / 1000.0 if is_thz else f_s
            at_s = np.array([p.a_true_y for p in res.points]) * 100.0
            ax.plot(xf_s, at_s, lw=1.8, label=rf"$\tan\delta = {td:g}$")
        ax.set_title(r"(d) True Absorption Sensitivity vs. Substrate $\tan\delta$")
        ax.set_xlabel(x_label)
        ax.set_ylabel("True Absorption (%)")
        ax.set_ylim(-5, 105)
        ax.grid(True, alpha=0.3)
        ax.legend(fontsize=8.5)
    else:
        vis_n = 64 if sim.solver_backend != "builtin_rooftop" else sim.grid_nx
        vis_ny = 64 if sim.solver_backend != "builtin_rooftop" else sim.grid_ny
        mask = rasterize_unit_cell(spec, nx=vis_n, ny=vis_ny)
        ax.imshow(
            mask.T,
            origin="lower",
            cmap="copper",
            extent=[-spec.period_x_mm / 2, spec.period_x_mm / 2, -spec.period_y_mm / 2, spec.period_y_mm / 2],
        )
        title_str = (
            f"(d) Unit Cell ({sim.grid_nx} tris / {sim.grid_ny} RWG edges)"
            if sim.solver_backend != "builtin_rooftop"
            else f"(d) Rasterized Unit Cell ({sim.grid_nx}x{sim.grid_ny})"
        )
        ax.set_title(title_str)
        ax.set_xlabel("x (mm)")
        ax.set_ylabel("y (mm)")

    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(out_path)
    plt.close(fig)
    return out_path
