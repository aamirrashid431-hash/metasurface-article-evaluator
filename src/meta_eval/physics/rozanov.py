"""Rule PHYS-001: Rozanov causal thickness bound for PEC-backed metamaterial absorbers."""

from __future__ import annotations

import math

import numpy as np

from meta_eval.models import DeviceType, ExtractedDesign, RuleFinding, Severity
from meta_eval.physics.constants import freq_ghz_to_wavelength_mm


def rozanov_min_thickness_band_mm(
    freq_min_ghz: float,
    freq_max_ghz: float,
    absorption_min: float,
    mu_r_static: float = 1.0,
) -> float:
    """Compute the analytical Rozanov lower bound on total thickness d_min (in mm).

    For a causal, linear, passive, PEC-backed absorber with static permeability mu_s:
        d_min >= |ln(R_0)| * (lambda_max - lambda_min) / (2 * pi^2 * mu_s)
    where R_0 = sqrt(1 - A_min) is the maximum reflection magnitude across [f_min, f_max].
    """
    if freq_min_ghz <= 0 or freq_max_ghz <= freq_min_ghz:
        raise ValueError("Requires 0 < freq_min_ghz < freq_max_ghz.")
    if not (0.0 < absorption_min < 1.0):
        raise ValueError("absorption_min must lie in (0, 1).")

    lam_max_mm = freq_ghz_to_wavelength_mm(freq_min_ghz)
    lam_min_mm = freq_ghz_to_wavelength_mm(freq_max_ghz)
    r0 = math.sqrt(max(1e-12, 1.0 - absorption_min))
    return abs(math.log(r0)) * (lam_max_mm - lam_min_mm) / (2.0 * math.pi**2 * mu_r_static)


def rozanov_min_thickness_integral_mm(
    freqs_ghz: list[float],
    reflection_mag: list[float],
    mu_r_static: float = 1.0,
) -> float:
    """Exact numerical Rozanov integral: d_min = (1 / (2*pi^2*mu_s)) * |int ln|R(lambda)| d(lambda)|."""
    if len(freqs_ghz) < 2 or len(freqs_ghz) != len(reflection_mag):
        raise ValueError("Need at least 2 matching (freq, |R|) points.")
    lam = np.array([freq_ghz_to_wavelength_mm(f) for f in freqs_ghz], dtype=float)
    r = np.clip(np.array(reflection_mag, dtype=float), 1e-6, 1.0)
    order = np.argsort(lam)
    lam = lam[order]
    r = r[order]
    integrand = np.abs(np.log(r))
    area = float(np.trapezoid(integrand, lam))
    return area / (2.0 * math.pi**2 * mu_r_static)


def check_rozanov_limit(design: ExtractedDesign) -> list[RuleFinding]:
    """Check whether a claimed broadband PEC-backed absorber violates the Rozanov thickness limit."""
    findings: list[RuleFinding] = []

    if design.device_type != DeviceType.ABSORBER:
        return findings
    if design.has_metal_ground_plane is False:
        return findings
    if design.total_thickness_mm is None:
        return findings

    mu_s = max(1.0, design.substrate_mu_r)
    d_actual = design.total_thickness_mm
    d_min: float | None = None
    method = ""

    # Prefer exact integral if digitized curve exists
    if len(design.s11_db_curve) >= 5:
        freqs = [pt.freq_ghz for pt in design.s11_db_curve]
        r_mag = [10.0 ** (pt.value / 20.0) for pt in design.s11_db_curve]
        d_min = rozanov_min_thickness_integral_mm(freqs, r_mag, mu_r_static=mu_s)
        method = "exact_curve_integral"
    elif len(design.absorption_curve) >= 5:
        freqs = [pt.freq_ghz for pt in design.absorption_curve]
        r_mag = [math.sqrt(max(1e-6, 1.0 - min(0.9999, max(0.0, pt.value)))) for pt in design.absorption_curve]
        d_min = rozanov_min_thickness_integral_mm(freqs, r_mag, mu_r_static=mu_s)
        method = "exact_absorption_integral"
    elif (
        design.freq_min_ghz is not None
        and design.freq_max_ghz is not None
        and design.freq_max_ghz > design.freq_min_ghz
    ):
        a_min = design.claimed_absorption_min
        if a_min is None and design.claimed_peak_absorption and design.claimed_peak_absorption >= 0.85:
            # Conservative fallback only for clearly broadband claims
            fbw = 2.0 * (design.freq_max_ghz - design.freq_min_ghz) / (design.freq_max_ghz + design.freq_min_ghz)
            if fbw >= 0.25:
                a_min = min(0.90, design.claimed_peak_absorption)
        if a_min is not None and 0.5 <= a_min < 0.9999:
            d_min = rozanov_min_thickness_band_mm(
                design.freq_min_ghz, design.freq_max_ghz, a_min, mu_r_static=mu_s
            )
            method = "analytical_band_bound"

    if d_min is None:
        return findings

    ratio = d_min / d_actual
    metrics = {
        "d_actual_mm": round(d_actual, 5),
        "d_min_rozanov_mm": round(d_min, 5),
        "rozanov_ratio_dmin_over_d": round(ratio, 3),
        "mu_r_static": mu_s,
        "method": method,
    }

    if ratio > 1.05:
        findings.append(
            RuleFinding(
                rule_id="PHYS-001",
                rule_name="Rozanov Causal Thickness Limit Violation",
                severity=Severity.CRITICAL,
                score_contribution=45.0,
                summary=(
                    f"Reported thickness ({d_actual:.4g} mm) is {ratio:.2f}x thinner than the "
                    f"Rozanov causal lower bound ({d_min:.4g} mm)."
                ),
                details=(
                    "For a passive, linear, PEC-backed absorber, causality (Kramers-Kronig / Rozanov 2000) "
                    "imposes a strict minimum thickness d_min = |int ln|R(lambda)| d(lambda)| / (2*pi^2*mu_s). "
                    "Violating this bound in a non-magnetic design strongly indicates omitted cross-polarized "
                    "reflection (R_xy), improper boundary/port setup, or unphysical dispersion."
                ),
                metrics=metrics,
                evidence=[v for k, v in design.evidence_snippets.items() if k in ("frequency_band", "thickness", "claimed_absorption_min")],
            )
        )
    elif ratio >= 0.90:
        findings.append(
            RuleFinding(
                rule_id="PHYS-001",
                rule_name="Near-Rozanov Thickness Limit Warning",
                severity=Severity.MEDIUM,
                score_contribution=16.0,
                summary=(
                    f"Reported thickness ({d_actual:.4g} mm) approaches the Rozanov bound "
                    f"({d_min:.4g} mm; ratio = {ratio:.2f})."
                ),
                details=(
                    "Achieving >90% of the Rozanov theoretical limit in a simple single-layer structure "
                    "is unusual without multi-layer/resistive loading; verify cross-polarization and full-band reflection."
                ),
                metrics=metrics,
                evidence=[v for k, v in design.evidence_snippets.items() if k in ("frequency_band", "thickness")],
            )
        )

    return findings
