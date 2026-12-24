"""Stage 4a: Fast full-wave periodic EM pre-simulation (Spectral-Domain Rooftop MoM)."""

from meta_eval.simulator.geometry import (
    DielectricLayer,
    ShapePrimitive,
    UnitCellSpec,
    get_preset_unit_cell,
    list_preset_names,
    rasterize_unit_cell,
)
from meta_eval.simulator.sd_mom import (
    FrequencyPointResult,
    SimulationResult,
    VerificationVerdict,
    simulate_unit_cell,
)
from meta_eval.simulator.sweeps import plot_verification_suite, run_loss_tangent_sweep

__all__ = [
    "DielectricLayer",
    "ShapePrimitive",
    "UnitCellSpec",
    "get_preset_unit_cell",
    "list_preset_names",
    "rasterize_unit_cell",
    "FrequencyPointResult",
    "SimulationResult",
    "VerificationVerdict",
    "simulate_unit_cell",
    "run_loss_tangent_sweep",
    "plot_verification_suite",
]
