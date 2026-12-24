"""Stage 3: Deterministic EM physics sanity-check rules and evaluation engine."""

from meta_eval.physics.constants import C0_MM_GHZ, freq_ghz_to_wavelength_mm, skin_depth_mm
from meta_eval.physics.engine import evaluate_design
from meta_eval.physics.rozanov import (
    rozanov_min_thickness_band_mm,
    rozanov_min_thickness_integral_mm,
)

__all__ = [
    "C0_MM_GHZ",
    "freq_ghz_to_wavelength_mm",
    "skin_depth_mm",
    "rozanov_min_thickness_band_mm",
    "rozanov_min_thickness_integral_mm",
    "evaluate_design",
]
