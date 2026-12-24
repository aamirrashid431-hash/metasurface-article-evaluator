"""Physical constants and reference material validity bounds for microwave and THz bands."""

from __future__ import annotations

import math

# Speed of light in vacuum: 299.792458 mm * GHz (so lambda_mm = C0_MM_GHZ / freq_ghz)
C0_MM_GHZ = 299.792458
MU0 = 4.0 * math.pi * 1e-7  # H/m


def freq_ghz_to_wavelength_mm(freq_ghz: float) -> float:
    """Convert frequency in GHz (1 THz = 1000 GHz) to free-space wavelength in mm."""
    if freq_ghz <= 0:
        raise ValueError("Frequency must be positive.")
    return C0_MM_GHZ / freq_ghz


def skin_depth_mm(freq_ghz: float, conductivity_s_m: float) -> float:
    """Electromagnetic skin depth delta = sqrt(1 / (pi * f * mu0 * sigma)) in millimeters."""
    if freq_ghz <= 0 or conductivity_s_m <= 0:
        raise ValueError("Frequency and conductivity must be positive.")
    f_hz = freq_ghz * 1e9
    delta_m = math.sqrt(1.0 / (math.pi * f_hz * MU0 * conductivity_s_m))
    return delta_m * 1e3


# Reference dielectric specs: (max_reliable_freq_ghz, typical_tan_d_min, notes)
SUBSTRATE_SPECS: dict[str, tuple[float, float, str]] = {
    "FR-4": (
        40.0,
        0.015,
        "FR-4 epoxy fiberglass is a microwave PCB laminate (tan_d ~ 0.02 at 1–10 GHz); "
        "it is strongly dispersive/lossy and uncharacterized as a standard dielectric at THz frequencies.",
    ),
    "Rogers RT5880": (
        110.0,
        0.0005,
        "Rogers RT/duroid 5880 is characterized up to ~110 GHz (tan_d ~ 0.0009 at 10 GHz).",
    ),
    "Rogers RO4350B": (
        60.0,
        0.003,
        "Rogers RO4350B is a microwave laminate (tan_d ~ 0.0037 at 10 GHz).",
    ),
    "Rogers RO4003C": (
        60.0,
        0.002,
        "Rogers RO4003C is a microwave laminate (tan_d ~ 0.0027 at 10 GHz).",
    ),
    "F4B": (
        60.0,
        0.001,
        "F4B PTFE laminate is characterized in microwave/mmWave bands.",
    ),
    "Polyimide": (
        15000.0,
        0.005,
        "Polyimide is valid in microwave and THz bands, but is inherently lossy at THz (tan_d ~ 0.02–0.05).",
    ),
    "SiO2": (
        30000.0,
        0.001,
        "SiO2 is used across microwave, THz, and optical bands (phonon absorption bands exist near 14 THz).",
    ),
    "Topas": (
        10000.0,
        0.0005,
        "Topas cyclic olefin copolymer is a low-loss THz substrate (tan_d ~ 0.0007–0.002).",
    ),
}
