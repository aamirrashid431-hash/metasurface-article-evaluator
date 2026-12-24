"""Unit tests for every deterministic EM physics sanity rule."""

from __future__ import annotations

import math

import pytest

from meta_eval.models import (
    AbsorptivityFormulaType,
    BoundaryConditionType,
    CurvePoint,
    DeviceType,
    ExtractedDesign,
    FrequencyBand,
    PaperRecord,
    Severity,
    SymmetryClass,
    TriageTier,
)
from meta_eval.physics.constants import freq_ghz_to_wavelength_mm, skin_depth_mm
from meta_eval.physics.engine import evaluate_design
from meta_eval.physics.rozanov import (
    rozanov_min_thickness_band_mm,
    rozanov_min_thickness_integral_mm,
)


def _dummy_paper(title: str = "Test Paper") -> PaperRecord:
    return PaperRecord(paper_id="test:1", title=title)


def test_wavelength_and_skin_depth_units():
    # 10 GHz -> ~29.979 mm; 1 THz (1000 GHz) -> ~0.2998 mm
    assert math.isclose(freq_ghz_to_wavelength_mm(10.0), 29.9792458, rel_tol=1e-6)
    assert math.isclose(freq_ghz_to_wavelength_mm(1000.0), 0.299792458, rel_tol=1e-6)
    # Copper (5.8e7 S/m) at 10 GHz -> skin depth ~ 0.66 um = 0.00066 mm
    delta_10ghz = skin_depth_mm(10.0, 5.8e7)
    assert 0.00060 < delta_10ghz < 0.00072


def test_rozanov_analytical_and_integral_bounds():
    # 4 to 18 GHz, 90% absorption (|R| <= 0.3162):
    # lambda_max = 74.95 mm, lambda_min = 16.66 mm, delta_lam = 58.29 mm
    # d_min = |ln(sqrt(0.1))| * 58.29 / (2*pi^2) = 3.40 mm
    d_min = rozanov_min_thickness_band_mm(4.0, 18.0, 0.90)
    assert math.isclose(d_min, 3.40, abs_tol=0.02)

    # Integral on constant -10 dB curve over 4..18 GHz should match analytical bound
    freqs = [4.0 + i * 0.5 for i in range(29)]
    r_mag = [10.0 ** (-10.0 / 20.0)] * len(freqs)
    d_int = rozanov_min_thickness_integral_mm(freqs, r_mag)
    assert math.isclose(d_int, d_min, rel_tol=1e-3)


def test_rozanov_violation_flags_critical():
    design = ExtractedDesign(
        device_type=DeviceType.ABSORBER,
        band=FrequencyBand.MICROWAVE,
        freq_min_ghz=4.0,
        freq_max_ghz=18.0,
        claimed_absorption_min=0.90,
        total_thickness_mm=1.2,  # 2.8x thinner than 3.40 mm bound!
        symmetry_class=SymmetryClass.C4_OR_ISOTROPIC,
        mentions_cross_pol=True,
        absorptivity_formula=AbsorptivityFormulaType.FULL_CO_AND_CROSS,
    )
    report = evaluate_design(_dummy_paper(), design)
    assert report.triage_tier == TriageTier.HIGH_PRIORITY
    assert any(f.rule_id == "PHYS-001" and f.severity == Severity.CRITICAL for f in report.findings)


def test_cross_pol_omission_and_pec_pmc_flags():
    design = ExtractedDesign(
        device_type=DeviceType.ABSORBER,
        band=FrequencyBand.MICROWAVE,
        freq_min_ghz=11.0,
        freq_max_ghz=23.0,
        claimed_absorption_min=0.90,
        total_thickness_mm=1.6,
        layer_count=1,
        symmetry_class=SymmetryClass.ASYMMETRIC_ANISOTROPIC,
        boundary_conditions=BoundaryConditionType.PEC_PMC_WAVEGUIDE,
        absorptivity_formula=AbsorptivityFormulaType.CO_ONLY_S11,
        mentions_cross_pol=False,
    )
    report = evaluate_design(_dummy_paper(), design)
    rule_ids = {f.rule_id for f in report.findings}
    assert {"SIM-001", "SIM-002", "SIM-003"}.issubset(rule_ids)
    assert report.triage_tier == TriageTier.HIGH_PRIORITY


def test_lossless_fr4_at_thz_flags_mat001_and_mat002():
    design = ExtractedDesign(
        device_type=DeviceType.ABSORBER,
        band=FrequencyBand.TERAHERTZ,
        resonance_freqs_ghz=[4480.0, 4760.0],
        claimed_peak_absorption=0.986,
        substrate_material="FR-4",
        substrate_tan_d=0.0,
        metal_material="Copper",
        metal_is_pec=False,
        symmetry_class=SymmetryClass.ASYMMETRIC_ANISOTROPIC,
        mentions_cross_pol=False,
        absorptivity_formula=AbsorptivityFormulaType.CO_ONLY_S11,
    )
    report = evaluate_design(_dummy_paper(), design)
    rule_ids = {f.rule_id for f in report.findings}
    assert {"SIM-001", "MAT-001", "MAT-002"}.issubset(rule_ids)
    assert report.triage_tier == TriageTier.HIGH_PRIORITY


def test_lossless_pec_paradox_is_critical():
    design = ExtractedDesign(
        device_type=DeviceType.ABSORBER,
        band=FrequencyBand.MICROWAVE,
        resonance_freqs_ghz=[10.0],
        claimed_peak_absorption=0.99,
        substrate_tan_d=0.0,
        metal_is_pec=True,
        symmetry_class=SymmetryClass.C4_OR_ISOTROPIC,
        mentions_cross_pol=True,
    )
    report = evaluate_design(_dummy_paper(), design)
    assert any(f.rule_id == "MAT-001" and f.severity == Severity.CRITICAL for f in report.findings)


def test_grating_lobe_normal_and_oblique():
    # At 18 GHz, lambda_min = 16.66 mm; P = 18 mm > lambda_min -> normal grating lobe violation
    design_normal = ExtractedDesign(
        device_type=DeviceType.ABSORBER,
        freq_min_ghz=10.0,
        freq_max_ghz=18.0,
        periodicity_x_mm=18.0,
        symmetry_class=SymmetryClass.C4_OR_ISOTROPIC,
        mentions_cross_pol=True,
    )
    rep_n = evaluate_design(_dummy_paper(), design_normal)
    assert any(f.rule_id == "PHYS-002" and f.severity == Severity.HIGH for f in rep_n.findings)

    # At 18 GHz & 60 deg, P_crit = 16.66 / (1 + 0.866) = 8.93 mm; P = 12 mm triggers oblique grating lobe
    design_oblique = ExtractedDesign(
        device_type=DeviceType.ABSORBER,
        freq_min_ghz=10.0,
        freq_max_ghz=18.0,
        periodicity_x_mm=12.0,
        claimed_angular_stability_deg=60.0,
        symmetry_class=SymmetryClass.C4_OR_ISOTROPIC,
        mentions_cross_pol=True,
    )
    rep_o = evaluate_design(_dummy_paper(), design_oblique)
    assert any(f.rule_id == "PHYS-002" and f.severity == Severity.MEDIUM for f in rep_o.findings)


def test_ground_plane_skin_depth_violation():
    # At 1 GHz, Cu skin depth is ~2.09 um; a 0.5 um ground plane cannot block transmission!
    design = ExtractedDesign(
        device_type=DeviceType.ABSORBER,
        freq_min_ghz=1.0,
        freq_max_ghz=2.0,
        has_metal_ground_plane=True,
        ground_thickness_mm=0.0005,  # 0.5 um
        metal_conductivity_s_m=5.8e7,
        metal_is_pec=False,
        symmetry_class=SymmetryClass.C4_OR_ISOTROPIC,
        mentions_cross_pol=True,
    )
    rep = evaluate_design(_dummy_paper(), design)
    assert any(f.rule_id == "MAT-003" for f in rep.findings)


def test_curve_forensics_detects_missing_crosspol_and_passivity():
    s11_pts = [CurvePoint(freq_ghz=f, value=-15.0) for f in (12.0, 14.0, 16.0, 18.0)]
    a_pts = [CurvePoint(freq_ghz=f, value=1.0 - 10.0 ** (-1.5)) for f in (12.0, 14.0, 16.0, 18.0)]
    design = ExtractedDesign(
        device_type=DeviceType.ABSORBER,
        symmetry_class=SymmetryClass.ASYMMETRIC_ANISOTROPIC,
        s11_db_curve=s11_pts,
        absorption_curve=a_pts,
        mentions_cross_pol=True,
    )
    rep = evaluate_design(_dummy_paper(), design)
    assert any(f.rule_id == "DATA-001" for f in rep.findings)
