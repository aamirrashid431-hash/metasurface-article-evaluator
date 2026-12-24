"""Rules SIM-001, SIM-002, SIM-003: Cross-polarization omission & boundary-condition errors."""

from __future__ import annotations

from meta_eval.models import (
    AbsorptivityFormulaType,
    BoundaryConditionType,
    DeviceType,
    ExtractedDesign,
    RuleFinding,
    Severity,
    SymmetryClass,
)


def check_cross_polarization_errors(design: ExtractedDesign) -> list[RuleFinding]:
    """Detect the classic 'cross-polarizer misreported as absorber' simulation errors."""
    findings: list[RuleFinding] = []

    if design.device_type != DeviceType.ABSORBER:
        return findings

    has_explicit_lossy_element = (
        design.has_lumped_resistors or design.has_resistive_sheet or design.uses_magnetic_absorber
    )
    omits_cross_pol = (
        not design.mentions_cross_pol
        or design.absorptivity_formula == AbsorptivityFormulaType.CO_ONLY_S11
    )

    # SIM-001: Asymmetric / anisotropic unit cell + absorber claim + cross-pol omitted
    if design.symmetry_class == SymmetryClass.ASYMMETRIC_ANISOTROPIC and omits_cross_pol:
        is_single_no_res = (design.layer_count in (None, 1)) and not has_explicit_lossy_element
        score = 44.0 if is_single_no_res else 34.0
        findings.append(
            RuleFinding(
                rule_id="SIM-001",
                rule_name="Omitted Cross-Polarization Reflection in Asymmetric Absorber",
                severity=Severity.HIGH,
                score_contribution=score,
                summary=(
                    "Asymmetric/anisotropic absorber computes absorption without cross-polarized "
                    "reflection (R_xy / R_yx) — high risk of cross-polarizer misidentification."
                ),
                details=(
                    "For unit cells lacking C4 or x/y mirror symmetry (e.g., L-shaped, offset split-ring, "
                    "diagonal, or chiral resonators), an incident linearly polarized wave strongly couples into "
                    "the orthogonal polarization (R_xy / R_yx). True absorptivity must be computed as "
                    "A(w) = 1 - |R_yy|^2 - |R_xy|^2 - |T_yy|^2 - |T_xy|^2. Omitting |R_xy|^2 causes "
                    "efficient cross-polarization converters (high PCR) to appear as near-perfect absorbers."
                ),
                metrics={
                    "symmetry_class": design.symmetry_class.value,
                    "geometry_keywords": design.geometry_keywords,
                    "absorptivity_formula": design.absorptivity_formula.value,
                    "mentions_cross_pol": design.mentions_cross_pol,
                    "has_resistive_or_magnetic_loss": has_explicit_lossy_element,
                },
                evidence=[
                    v
                    for k, v in design.evidence_snippets.items()
                    if k in ("symmetry", "absorptivity_formula")
                ],
            )
        )

    # SIM-002: PEC/PMC boundary conditions used on asymmetric structure (artificially zeroes R_xy)
    if design.boundary_conditions == BoundaryConditionType.PEC_PMC_WAVEGUIDE:
        if design.symmetry_class == SymmetryClass.ASYMMETRIC_ANISOTROPIC:
            findings.append(
                RuleFinding(
                    rule_id="SIM-002",
                    rule_name="PEC/PMC Boundary Conditions on Asymmetric Unit Cell",
                    severity=Severity.CRITICAL,
                    score_contribution=40.0,
                    summary=(
                        "PEC/PMC waveguide boundaries applied to an asymmetric unit cell mathematically "
                        "suppress cross-polarized reflection modes."
                    ),
                    details=(
                        "Imposing PEC walls along one axis and PMC walls along the orthogonal axis enforces "
                        "mirror symmetry that does not exist in an asymmetric resonator, forcing R_xy = 0 "
                        "in CST/HFSS. Periodic unit-cell boundaries with dual-polarization Floquet ports "
                        "(TE00 and TM00) must be used instead."
                    ),
                    metrics={"boundary_conditions": design.boundary_conditions.value},
                    evidence=[
                        v
                        for k, v in design.evidence_snippets.items()
                        if k in ("boundary_conditions", "symmetry")
                    ],
                )
            )
        elif omits_cross_pol:
            findings.append(
                RuleFinding(
                    rule_id="SIM-002",
                    rule_name="PEC/PMC Boundaries Without Cross-Polarization Verification",
                    severity=Severity.MEDIUM,
                    score_contribution=18.0,
                    summary=(
                        "Uses PEC/PMC boundaries instead of Floquet unit-cell ports without checking R_xy."
                    ),
                    details=(
                        "PEC/PMC waveguide boundaries are valid only for strictly x/y mirror-symmetric unit cells "
                        "at normal incidence. Confirm unit-cell symmetry in Figure 1 or re-simulate with Floquet ports."
                    ),
                    metrics={"boundary_conditions": design.boundary_conditions.value},
                    evidence=[
                        v for k, v in design.evidence_snippets.items() if k == "boundary_conditions"
                    ],
                )
            )

    # SIM-003: Broadband single-layer metallic absorber without resistive loss mechanism
    if (
        design.freq_min_ghz is not None
        and design.freq_max_ghz is not None
        and design.freq_max_ghz > design.freq_min_ghz
    ):
        fbw = (
            2.0
            * (design.freq_max_ghz - design.freq_min_ghz)
            / (design.freq_max_ghz + design.freq_min_ghz)
        )
        claimed_a = design.claimed_absorption_min or design.claimed_peak_absorption or 0.0
        low_loss_substrate = design.substrate_tan_d is None or design.substrate_tan_d <= 0.035

        if (
            fbw >= 0.35
            and claimed_a >= 0.85
            and not has_explicit_lossy_element
            and low_loss_substrate
            and design.layer_count in (None, 1)
            and omits_cross_pol
        ):
            findings.append(
                RuleFinding(
                    rule_id="SIM-003",
                    rule_name="Unexplained Broadband Single-Layer Absorption Without Resistive Loading",
                    severity=Severity.HIGH,
                    score_contribution=28.0,
                    summary=(
                        f"Claims >={claimed_a*100:.0f}% broadband absorption (FBW = {fbw*100:.1f}%) "
                        "in a single-layer metallic structure without lumped resistors, resistive ink/ITO, or R_xy check."
                    ),
                    details=(
                        "Single-layer resonant metal-dielectric metasurfaces on standard low-loss substrates "
                        "(e.g., FR-4, Rogers, F4B, polyimide) are inherently narrowband absorbers unless loaded "
                        "with ohmic dissipation (lumped resistors, ITO/resistive sheets, graphene, magnetic loss) "
                        "or stacked multi-resonator layers. Broadband >85% dips in co-polarized |S11| without "
                        "cross-polarization verification are a primary indicator of broadband polarization conversion."
                    ),
                    metrics={
                        "fractional_bandwidth_pct": round(fbw * 100.0, 1),
                        "freq_min_ghz": design.freq_min_ghz,
                        "freq_max_ghz": design.freq_max_ghz,
                        "claimed_absorption": claimed_a,
                        "layer_count": design.layer_count,
                    },
                    evidence=[
                        v
                        for k, v in design.evidence_snippets.items()
                        if k in ("frequency_band", "claimed_absorption_min", "substrate")
                    ],
                )
            )

    return findings
