"""Integration tests verifying metasurface-sim as drop-in RWG EFIE-MoM backend in meta_eval."""

from __future__ import annotations

import pytest

from meta_eval.simulator import VerificationVerdict, get_preset_unit_cell, simulate_unit_cell
from meta_eval.simulator.metasurface_sim_backend import HAS_METASURFACE_SIM

pytestmark = pytest.mark.skipif(not HAS_METASURFACE_SIM, reason="metasurface-sim not installed")


def test_metasurface_sim_backend_salisbury_and_diagonal_cutwire() -> None:
    # 1. Salisbury screen: exact 100% absorption, CONSISTENT verdict
    sal = get_preset_unit_cell("salisbury_screen").model_copy(update={"num_freqs": 5})
    res_sal = simulate_unit_cell(sal, backend="metasurface_sim")
    assert res_sal.solver_backend == "metasurface_sim_rwg_mom"
    assert res_sal.max_a_true > 0.999
    assert res_sal.max_pcr < 1e-3
    assert res_sal.verdict == VerificationVerdict.CONSISTENT

    # 2. 45-deg diagonal cut-wire: confirmed cross-polarizer with zero staircasing
    cw = get_preset_unit_cell("diagonal_cutwire").model_copy(update={"num_freqs": 11})
    res_cw = simulate_unit_cell(cw, backend="metasurface_sim")
    assert res_cw.solver_backend == "metasurface_sim_rwg_mom"
    assert res_cw.max_pcr > 0.70
    assert res_cw.max_absorption_gap > 0.45
    assert res_cw.verdict == VerificationVerdict.CONFIRMED_CROSS_POLARIZER


def test_metasurface_sim_backend_zhou_2019_and_auto_dispatch() -> None:
    zhou = get_preset_unit_cell("zhou_2019_wrcm").model_copy(update={"num_freqs": 11})
    res_auto = simulate_unit_cell(zhou, backend="auto")
    assert res_auto.solver_backend == "metasurface_sim_rwg_mom"
    assert res_auto.max_pcr > 0.50
    assert res_auto.verdict == VerificationVerdict.CONFIRMED_CROSS_POLARIZER
