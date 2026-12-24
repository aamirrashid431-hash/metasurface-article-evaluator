"""Rules MAT-001, MAT-002, MAT-003: Unphysical material models, lossless paradox, and skin depth."""

from __future__ import annotations

from meta_eval.models import DeviceType, ExtractedDesign, FrequencyBand, RuleFinding, Severity
from meta_eval.physics.constants import SUBSTRATE_SPECS, skin_depth_mm


def check_material_sanity(design: ExtractedDesign) -> list[RuleFinding]:
    """Validate substrate loss tangent, frequency validity regime, and ground-plane skin depth."""
    findings: list[RuleFinding] = []

    has_lossy_element = (
        design.has_lumped_resistors or design.has_resistive_sheet or design.uses_magnetic_absorber
    )
    claimed_a = design.claimed_peak_absorption or design.claimed_absorption_min or 0.0

    # MAT-001: Lossless substrate paradox
    if design.device_type == DeviceType.ABSORBER and design.substrate_tan_d == 0.0 and not has_lossy_element:
        if design.metal_is_pec is True and claimed_a >= 0.50:
            findings.append(
                RuleFinding(
                    rule_id="MAT-001",
                    rule_name="Lossless Absorber Paradox (Energy Conservation Violation)",
                    severity=Severity.CRITICAL,
                    score_contribution=45.0,
                    summary=(
                        "Claims high electromagnetic absorption using a lossless dielectric (tan_d = 0) "
                        "and PEC metal with no resistive elements."
                    ),
                    details=(
                        "By Poynting's theorem, a passive structure composed exclusively of lossless dielectrics "
                        "(tan_d = 0) and Perfect Electric Conductors (PEC) cannot dissipate electromagnetic energy. "
                        "Any reported absorption A > 0 in such a model is a simulation artifact (omitted R_xy, "
                        "unterminated Floquet modes, or non-converged mesh)."
                    ),
                    metrics={"substrate_tan_d": 0.0, "metal_is_pec": True, "claimed_absorption": claimed_a},
                    evidence=[v for k, v in design.evidence_snippets.items() if k in ("loss_tangent", "substrate")],
                )
            )
        elif claimed_a >= 0.85:
            findings.append(
                RuleFinding(
                    rule_id="MAT-001",
                    rule_name="Unrealistic Lossless Dielectric Substrate in Absorber Simulation",
                    severity=Severity.HIGH,
                    score_contribution=30.0,
                    summary=(
                        f"Simulates an ideal lossless substrate ({design.substrate_material or 'dielectric'}, "
                        "tan_d = 0) to claim near-perfect absorption."
                    ),
                    details=(
                        "Commercial substrates (e.g., FR-4, polyimide) exhibit significant dielectric loss that "
                        "strongly shifts impedance matching and Q-factor at resonance. As demonstrated in "
                        "Ullah & Rashid (Symmetry 2024), switching from ideal lossless FR-4 to lossy FR-4 can "
                        "collapse claimed ~98% resonance absorption down to ~60%."
                    ),
                    metrics={
                        "substrate_material": design.substrate_material,
                        "substrate_tan_d": 0.0,
                        "claimed_absorption": claimed_a,
                    },
                    evidence=[v for k, v in design.evidence_snippets.items() if k in ("loss_tangent", "substrate")],
                )
            )

    # Determine characteristic operating frequency (max frequency)
    all_freqs = [f for f in (design.freq_min_ghz, design.freq_max_ghz, *design.resonance_freqs_ghz) if f]
    max_freq_ghz = max(all_freqs) if all_freqs else None
    min_freq_ghz = min(all_freqs) if all_freqs else None

    # MAT-002: Out-of-band / unphysical substrate regime (e.g., FR-4 at THz!)
    if design.substrate_material and design.substrate_material in SUBSTRATE_SPECS:
        max_valid_ghz, typical_td_min, spec_note = SUBSTRATE_SPECS[design.substrate_material]
        if (max_freq_ghz is not None and max_freq_ghz > max_valid_ghz) or (
            design.band == FrequencyBand.TERAHERTZ and max_valid_ghz < 200.0
        ):
            freq_desc = f"{max_freq_ghz/1000.0:.2f} THz" if max_freq_ghz and max_freq_ghz >= 1000 else f"{max_freq_ghz} GHz"
            findings.append(
                RuleFinding(
                    rule_id="MAT-002",
                    rule_name="Out-of-Band Substrate Material Model",
                    severity=Severity.HIGH,
                    score_contribution=28.0,
                    summary=(
                        f"{design.substrate_material} used at {freq_desc if max_freq_ghz else 'THz frequencies'} "
                        f"(beyond its valid microwave characterization limit of ~{max_valid_ghz:.0f} GHz)."
                    ),
                    details=spec_note,
                    metrics={
                        "substrate_material": design.substrate_material,
                        "max_freq_ghz": max_freq_ghz,
                        "valid_limit_ghz": max_valid_ghz,
                    },
                    evidence=[v for k, v in design.evidence_snippets.items() if k in ("substrate", "frequency_band")],
                )
            )
        elif (
            design.substrate_tan_d is not None
            and 0.0 < design.substrate_tan_d < typical_td_min * 0.25
        ):
            findings.append(
                RuleFinding(
                    rule_id="MAT-002",
                    rule_name="Unrealistically Low Substrate Loss Tangent",
                    severity=Severity.MEDIUM,
                    score_contribution=15.0,
                    summary=(
                        f"Reported tan_d = {design.substrate_tan_d} for {design.substrate_material} is far below "
                        f"its physical value (~{typical_td_min})."
                    ),
                    details=spec_note,
                    metrics={
                        "substrate_material": design.substrate_material,
                        "reported_tan_d": design.substrate_tan_d,
                        "typical_tan_d_min": typical_td_min,
                    },
                    evidence=[v for k, v in design.evidence_snippets.items() if k in ("loss_tangent", "substrate")],
                )
            )

    # MAT-003: Ground-plane skin-depth transparency check
    if (
        design.has_metal_ground_plane is True
        and design.ground_thickness_mm is not None
        and min_freq_ghz is not None
        and design.metal_conductivity_s_m is not None
        and not design.metal_is_pec
    ):
        delta_mm = skin_depth_mm(min_freq_ghz, design.metal_conductivity_s_m)
        ratio = design.ground_thickness_mm / delta_mm
        if ratio < 1.5:
            findings.append(
                RuleFinding(
                    rule_id="MAT-003",
                    rule_name="Metal Ground Plane Thinner Than Skin-Depth Blocking Requirement",
                    severity=Severity.HIGH if ratio < 0.8 else Severity.MEDIUM,
                    score_contribution=24.0 if ratio < 0.8 else 14.0,
                    summary=(
                        f"Ground plane thickness ({design.ground_thickness_mm*1e3:.3g} um) is only {ratio:.2f}x "
                        f"the skin depth ({delta_mm*1e3:.3g} um) at {min_freq_ghz:.3g} GHz."
                    ),
                    details=(
                        "Assuming zero transmission T(w) = 0 requires a continuous metal backing much thicker than "
                        "the electromagnetic skin depth (typically t_g >= 3–5 delta). When t_g <= 1.5 delta, "
                        "non-negligible transmitted power leaks through the ground plane and inflates apparent absorption."
                    ),
                    metrics={
                        "ground_thickness_um": round(design.ground_thickness_mm * 1e3, 4),
                        "skin_depth_um": round(delta_mm * 1e3, 4),
                        "thickness_over_skin_depth": round(ratio, 3),
                        "freq_min_ghz": min_freq_ghz,
                    },
                    evidence=[v for k, v in design.evidence_snippets.items() if k == "ground_thickness"],
                )
            )

    return findings
