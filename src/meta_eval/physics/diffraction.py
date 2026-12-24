"""Rule PHYS-002: Grating lobe / higher-order Floquet mode onset check."""

from __future__ import annotations

import math

from meta_eval.models import ExtractedDesign, RuleFinding, Severity
from meta_eval.physics.constants import freq_ghz_to_wavelength_mm


def check_grating_lobes(design: ExtractedDesign) -> list[RuleFinding]:
    """Check whether periodicity P exceeds the diffraction (grating-lobe) threshold.

    At incidence angle theta, higher-order propagating Floquet modes appear when:
        P > lambda_min / (1 + sin(theta))
    If only the specular (0,0) mode is summed, power scattered into +/-1 grating lobes
    is falsely counted as absorption!
    """
    findings: list[RuleFinding] = []

    p_max = max(
        (p for p in (design.periodicity_x_mm, design.periodicity_y_mm) if p is not None),
        default=None,
    )
    all_freqs = [f for f in (design.freq_min_ghz, design.freq_max_ghz, *design.resonance_freqs_ghz) if f]
    if p_max is None or not all_freqs:
        return findings

    f_max_ghz = max(all_freqs)
    lam_min_mm = freq_ghz_to_wavelength_mm(f_max_ghz)

    # Normal incidence check: P > lambda_min
    normal_ratio = p_max / lam_min_mm
    if normal_ratio > 1.02:
        findings.append(
            RuleFinding(
                rule_id="PHYS-002",
                rule_name="Normal-Incidence Grating Lobe / Higher-Order Floquet Mode Onset",
                severity=Severity.HIGH,
                score_contribution=28.0,
                summary=(
                    f"Unit-cell period P = {p_max:.4g} mm exceeds minimum wavelength "
                    f"lambda_min = {lam_min_mm:.4g} mm at {f_max_ghz:.3g} GHz (P/lambda = {normal_ratio:.2f})."
                ),
                details=(
                    "When P > lambda_0 at normal incidence, higher-order propagating Floquet modes (TE/TM +/-1,0) "
                    "emerge. If the simulation sums only the fundamental (0,0) Floquet mode, energy scattered into "
                    "diffraction orders is erroneously counted as absorption."
                ),
                metrics={
                    "periodicity_mm": round(p_max, 5),
                    "lambda_min_mm": round(lam_min_mm, 5),
                    "f_max_ghz": f_max_ghz,
                    "p_over_lambda": round(normal_ratio, 3),
                },
                evidence=[v for k, v in design.evidence_snippets.items() if k in ("periodicity", "frequency_band")],
            )
        )
        return findings

    # Oblique incidence check: P > lambda_min / (1 + sin(theta_max))
    if design.claimed_angular_stability_deg is not None and design.claimed_angular_stability_deg > 5.0:
        theta_rad = math.radians(design.claimed_angular_stability_deg)
        p_crit_oblique = lam_min_mm / (1.0 + math.sin(theta_rad))
        oblique_ratio = p_max / p_crit_oblique
        if oblique_ratio > 1.05:
            findings.append(
                RuleFinding(
                    rule_id="PHYS-002",
                    rule_name="Oblique-Incidence Grating Lobe Violation",
                    severity=Severity.MEDIUM,
                    score_contribution=18.0,
                    summary=(
                        f"At claimed angle {design.claimed_angular_stability_deg:.0f} deg, P = {p_max:.4g} mm "
                        f"exceeds grating-lobe threshold lambda/(1+sin theta) = {p_crit_oblique:.4g} mm "
                        f"(ratio = {oblique_ratio:.2f})."
                    ),
                    details=(
                        "Propagating grating lobes appear at oblique incidence before P = lambda_0. "
                        "Verify whether higher-order Floquet modes were included when computing angularly stable absorption."
                    ),
                    metrics={
                        "periodicity_mm": round(p_max, 5),
                        "p_crit_oblique_mm": round(p_crit_oblique, 5),
                        "claimed_angle_deg": design.claimed_angular_stability_deg,
                        "oblique_grating_ratio": round(oblique_ratio, 3),
                    },
                    evidence=[
                        v
                        for k, v in design.evidence_snippets.items()
                        if k in ("periodicity", "angular_stability", "frequency_band")
                    ],
                )
            )

    return findings
