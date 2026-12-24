"""Physics accuracy and discrepancy-verification unit tests for the Phase 2 SD-MoM solver."""

from __future__ import annotations

from pathlib import Path

from meta_eval.simulator import (
    DielectricLayer,
    ShapePrimitive,
    UnitCellSpec,
    VerificationVerdict,
    get_preset_unit_cell,
    plot_verification_suite,
    run_loss_tangent_sweep,
    simulate_unit_cell,
)


def test_bare_pec_mirror_unit_reflection():
    spec = UnitCellSpec(
        name="bare_pec",
        period_x_mm=10.0,
        period_y_mm=10.0,
        layers=[DielectricLayer(name="Air", thickness_mm=2.0, er=1.0, tan_d=0.0)],
        has_ground_plane=True,
        shapes=[],
        freq_start_ghz=8.0,
        freq_stop_ghz=12.0,
        num_freqs=5,
    )
    res = simulate_unit_cell(spec, nx=12, ny=12)
    for pt in res.points:
        assert abs(pt.a_true_y) < 1e-4
        assert abs(pt.a_co_only_y) < 1e-4
        assert pt.pcr_y < 1e-6


def test_salisbury_screen_exact_analytical_absorption():
    spec = get_preset_unit_cell("salisbury_screen")
    res = simulate_unit_cell(spec, nx=12, ny=12)
    # 10 GHz is exact lambda/4 point -> A_true == 1.0000
    pt_10ghz = min(res.points, key=lambda p: abs(p.freq_ghz - 10.0))
    assert pt_10ghz.a_true_y > 0.999
    assert pt_10ghz.pcr_y < 1e-6
    assert res.verdict == VerificationVerdict.CONSISTENT


def test_lossless_pec_asymmetric_energy_conservation_and_fake_absorption():
    """A PEC asymmetric pattern on a lossless dielectric MUST have A_true == 0 everywhere,
    while co-only A_co falsely spikes due to cross-polarization conversion!"""
    spec = UnitCellSpec(
        name="lossless_pec_cutwire",
        period_x_mm=10.0,
        period_y_mm=10.0,
        layers=[DielectricLayer(name="Lossless", thickness_mm=2.4, er=4.3, tan_d=0.0)],
        has_ground_plane=True,
        metal_conductivity_s_m=None,  # Pure PEC (Z_s = 0)
        shapes=[
            ShapePrimitive(kind="rect", operation="add", cx_mm=0.0, cy_mm=0.0, wx_mm=9.2, wy_mm=1.8, angle_deg=45.0)
        ],
        freq_start_ghz=8.0,
        freq_stop_ghz=18.0,
        num_freqs=15,
    )
    res = simulate_unit_cell(spec, nx=18, ny=18)
    for pt in res.points:
        # Exact passivity & energy conservation: lossless system cannot absorb energy!
        assert abs(pt.a_true_y) < 1e-3, f"Lossless PEC absorbed energy: {pt.a_true_y} at {pt.freq_ghz} GHz"
    assert res.max_a_co_only > 0.55
    assert res.max_pcr > 0.55
    assert res.verdict == VerificationVerdict.CONFIRMED_CROSS_POLARIZER


def test_c4_symmetric_patch_has_zero_cross_polarization():
    spec = get_preset_unit_cell("symmetric_patch")
    res = simulate_unit_cell(spec, nx=16, ny=16)
    assert res.max_pcr < 1e-6
    assert res.max_absorption_gap < 1e-4
    assert res.verdict == VerificationVerdict.CONSISTENT


def test_zhou_2019_and_lu_2018_confirm_cross_polarization_discrepancy():
    zhou = get_preset_unit_cell("zhou_2019_wrcm")
    res_zhou = simulate_unit_cell(zhou, nx=20, ny=20)
    assert res_zhou.verdict == VerificationVerdict.CONFIRMED_CROSS_POLARIZER
    assert res_zhou.max_pcr > 0.80
    assert res_zhou.max_absorption_gap > 0.50

    lu = get_preset_unit_cell("lu_2018_symmetry")
    res_lu = simulate_unit_cell(lu, nx=40, ny=40)
    assert res_lu.verdict == VerificationVerdict.CONFIRMED_CROSS_POLARIZER
    assert res_lu.max_pcr > 0.45
    assert res_lu.max_absorption_gap > 0.20


def test_grating_lobe_power_detected_when_period_exceeds_wavelength():
    # At 18 GHz, lambda = 16.66 mm; P = 22 mm > lambda -> propagating (+/-1, 0) grating lobes!
    spec = UnitCellSpec(
        name="grating_lobe_cell",
        period_x_mm=22.0,
        period_y_mm=22.0,
        layers=[DielectricLayer(name="Lossless", thickness_mm=2.0, er=2.2, tan_d=0.0)],
        has_ground_plane=True,
        metal_conductivity_s_m=None,
        shapes=[ShapePrimitive(kind="rect", operation="add", cx_mm=0.0, cy_mm=0.0, wx_mm=12.0, wy_mm=12.0)],
        freq_start_ghz=16.0,
        freq_stop_ghz=19.0,
        num_freqs=5,
    )
    res = simulate_unit_cell(spec, nx=16, ny=16)
    assert res.max_grating_power > 0.05
    # Even with grating lobes, lossless PEC total energy (specular + grating) is conserved -> A_true == 0!
    for pt in res.points:
        assert abs(pt.a_true_y) < 1e-3


def test_loss_tangent_sweep_and_plot_output(tmp_path: Path):
    spec = get_preset_unit_cell("diagonal_cutwire")
    spec.num_freqs = 8
    sim = simulate_unit_cell(spec, nx=16, ny=16)
    sweep = run_loss_tangent_sweep(spec, tan_d_values=(0.0, 0.025), nx=16, ny=16)
    assert set(sweep.keys()) == {0.0, 0.025}
    assert sweep[0.025].max_a_true > sweep[0.0].max_a_true

    out_png = plot_verification_suite(spec, sim, tmp_path / "verify.png", tan_d_sweep=sweep)
    assert out_png.exists() and out_png.stat().st_size > 10_000
