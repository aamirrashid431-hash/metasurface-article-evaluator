"""Unit tests for CST Studio Suite VBA, ANSYS HFSS PyAEDT, and Phase 1 -> Phase 2 report stubs."""

from __future__ import annotations

import ast
from pathlib import Path

from meta_eval.cad import generate_cst_vba, generate_hfss_pyaedt, unit_cell_stub_from_report
from meta_eval.pipeline import run_benchmark_file
from meta_eval.simulator import DielectricLayer, UnitCellSpec, get_preset_unit_cell

BENCHMARK_PATH = Path(__file__).resolve().parent.parent / "benchmarks" / "papers.json"


def test_cst_vba_microwave_and_thz_generation():
    zhou = get_preset_unit_cell("zhou_2019_wrcm")
    vba_mw = generate_cst_vba(zhou)
    assert '.Geometry "mm"' in vba_mw
    assert '.Frequency "GHz"' in vba_mw
    assert '.Xmin "unit cell"' in vba_mw
    assert '.Stimulation "Zmax", "TE(0,0)"' in vba_mw
    assert '.Stimulation "Zmax", "TM(0,0)"' in vba_mw
    assert '.SetNumberOfModesConsidered "2"' in vba_mw

    lu = get_preset_unit_cell("lu_2018_symmetry")
    vba_thz = generate_cst_vba(lu)
    assert '.Geometry "um"' in vba_thz
    assert '.Frequency "THz"' in vba_thz
    assert "Solid.Subtract" in vba_thz


def test_cst_and_hfss_increase_floquet_modes_for_grating_lobes():
    # P = 20 mm > lambda(18 GHz) = 16.66 mm -> must automatically request 10 Floquet modes!
    spec = UnitCellSpec(
        name="large_period",
        period_x_mm=20.0,
        period_y_mm=20.0,
        layers=[DielectricLayer(name="FR-4", thickness_mm=1.6, er=4.3, tan_d=0.025)],
        freq_start_ghz=10.0,
        freq_stop_ghz=18.0,
    )
    assert '.SetNumberOfModesConsidered "10"' in generate_cst_vba(spec)
    assert "nummodes=10" in generate_hfss_pyaedt(spec)


def test_hfss_pyaedt_is_valid_python_syntax():
    for preset in ("zhou_2019_wrcm", "lu_2018_symmetry", "diagonal_cutwire"):
        code = generate_hfss_pyaedt(get_preset_unit_cell(preset))
        ast.parse(code)  # Raises SyntaxError if invalid Python
        assert "assign_lattice_pair" in code
        assert "create_floquet_port" in code
        assert "export_touchstone" in code


def test_phase1_report_to_phase2_cad_stub():
    results = run_benchmark_file(BENCHMARK_PATH)
    lu_report = next(rep for entry, rep in results if entry["label"] == "flawed_thz_lu_symmetry_2018")
    stub = unit_cell_stub_from_report(lu_report)
    assert stub.doi == "10.3390/sym10070293"
    assert stub.period_x_mm == 0.04
    assert stub.layers[0].thickness_mm == 0.007
    ast.parse(generate_hfss_pyaedt(stub))
    assert '.Geometry "um"' in generate_cst_vba(stub)
