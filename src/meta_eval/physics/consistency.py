"""Rules DATA-001, METH-001, METH-002: Passivity, curve consistency, and methodology modifiers."""

from __future__ import annotations

import numpy as np

from meta_eval.models import DeviceType, ExtractedDesign, RuleFinding, Severity, SymmetryClass


def check_consistency_and_methodology(
    design: ExtractedDesign,
    prior_physics_score: float,
) -> list[RuleFinding]:
    """Run passivity/curve consistency checks and reproducibility/simulation-only checks."""
    findings: list[RuleFinding] = []

    # DATA-001a: Impossible absorption (> 100%)
    for label, val in (
        ("claimed_absorption_min", design.claimed_absorption_min),
        ("claimed_peak_absorption", design.claimed_peak_absorption),
    ):
        if val is not None and val > 1.005:
            findings.append(
                RuleFinding(
                    rule_id="DATA-001",
                    rule_name="Passivity Violation (Absorption > 100%)",
                    severity=Severity.CRITICAL,
                    score_contribution=45.0,
                    summary=f"Reported {label} = {val*100:.2f}% exceeds passive upper limit of 100%.",
                    details="A passive structure cannot exhibit absorptivity exceeding unity.",
                    metrics={label: val},
                )
            )
            break

    # DATA-001b: Digitized S11 vs Absorption curve cross-check
    if (
        len(design.s11_db_curve) >= 3
        and len(design.absorption_curve) >= 3
        and len(design.s11_db_curve) == len(design.absorption_curve)
    ):
        a_from_s11 = np.array([1.0 - 10.0 ** (pt.value / 10.0) for pt in design.s11_db_curve])
        a_reported = np.array([pt.value for pt in design.absorption_curve])
        mae = float(np.mean(np.abs(a_from_s11 - a_reported)))
        if mae < 0.02 and design.symmetry_class == SymmetryClass.ASYMMETRIC_ANISOTROPIC:
            findings.append(
                RuleFinding(
                    rule_id="DATA-001",
                    rule_name="Curve Forensics Confirm Cross-Polarization Omission",
                    severity=Severity.HIGH,
                    score_contribution=25.0,
                    summary=(
                        f"Plotted A(f) matches 1 - |S11|^2 to within MAE = {mae*100:.2f}% "
                        "despite an asymmetric unit cell."
                    ),
                    details=(
                        "Digitized reflection and absorption curves satisfy A(f) == 1 - 10^(S11_dB/10) "
                        "identically, confirming that |R_xy|^2 was excluded from the reported absorption."
                    ),
                    metrics={"mae_a_vs_1_minus_s11sq": round(mae, 5)},
                )
            )

    # DATA-001c: Digitized R_co & R_cross passivity check
    if (
        len(design.r_co_curve) >= 3
        and len(design.r_cross_curve) >= 3
        and len(design.r_co_curve) == len(design.r_cross_curve)
    ):
        r_co = np.array([pt.value for pt in design.r_co_curve])
        r_cr = np.array([pt.value for pt in design.r_cross_curve])
        total_ref_power = r_co**2 + r_cr**2
        max_power = float(np.max(total_ref_power))
        if max_power > 1.03:
            findings.append(
                RuleFinding(
                    rule_id="DATA-001",
                    rule_name="Reflection Passivity Violation (|R_co|^2 + |R_cr|^2 > 1)",
                    severity=Severity.CRITICAL,
                    score_contribution=45.0,
                    summary=f"Max reflected power |R_co|^2 + |R_cr|^2 = {max_power:.3f} > 1.0.",
                    details="Passive metasurface reflection power cannot exceed incident power.",
                    metrics={"max_total_reflection_power": round(max_power, 4)},
                )
            )

    # METH-001: Simulation-only risk amplifier (only triggers if a physical/simulation flaw already fired)
    if prior_physics_score >= 20.0 and design.has_experimental_measurement is False:
        findings.append(
            RuleFinding(
                rule_id="METH-001",
                rule_name="Simulation-Only Study With Unverified Discrepancy Signals",
                severity=Severity.LOW,
                score_contribution=8.0,
                summary="No fabricated prototype or VNA/THz-TDS measurement reported to independently verify absorption.",
                details=(
                    "Simulation-only metasurface papers lack experimental cross-checks (e.g., orthogonal horn "
                    "measurements), making boundary-condition or cross-polarization omissions much more likely to persist."
                ),
                metrics={"has_experimental_measurement": False},
            )
        )

    # METH-002: Missing essential reproducibility dimensions (only for absorber papers with full text)
    if design.device_type == DeviceType.ABSORBER and design.extraction_confidence >= 0.45:
        missing: list[str] = []
        if design.total_thickness_mm is None:
            missing.append("substrate_thickness")
        if design.periodicity_x_mm is None:
            missing.append("unit_cell_periodicity")
        if design.substrate_material is None:
            missing.append("substrate_material")
        if len(missing) >= 2:
            findings.append(
                RuleFinding(
                    rule_id="METH-002",
                    rule_name="Incomplete Reproducibility Parameters",
                    severity=Severity.LOW,
                    score_contribution=5.0,
                    summary=f"Could not locate key geometric/material parameters: {', '.join(missing)}.",
                    details=(
                        "Check full-text PDF tables/figures manually before attempting CST/HFSS re-simulation."
                    ),
                    metrics={"missing_parameters": missing},
                )
            )

    return findings
