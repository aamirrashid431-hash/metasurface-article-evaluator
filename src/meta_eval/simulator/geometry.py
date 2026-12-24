"""Declarative parametric unit-cell geometry representation, rasterizer, and benchmark presets.

A single UnitCellSpec drives:
  1. Fast open-source Spectral-Domain Rooftop MoM pre-simulation (Tier 4a)
  2. CST Studio Suite VBA macro export (Tier 4b)
  3. ANSYS HFSS PyAEDT script export (Tier 4b)
"""

from __future__ import annotations

import math
from typing import Literal, Optional

import numpy as np
from pydantic import BaseModel, Field


class ShapePrimitive(BaseModel):
    """2D metallic/resistive shape primitive in unit-cell coordinates centered at (0, 0), in mm."""

    kind: Literal["rect", "circle"] = "rect"
    operation: Literal["add", "subtract"] = "add"
    cx_mm: float = 0.0
    cy_mm: float = 0.0
    wx_mm: float = 1.0  # width in x (or diameter for circle)
    wy_mm: float = 1.0  # height in y (ignored for circle)
    angle_deg: float = 0.0  # counter-clockwise rotation in xy-plane
    label: str = ""


class DielectricLayer(BaseModel):
    """Homogeneous isotropic dielectric spacer layer (ordered from ground plane upward)."""

    name: str = "FR-4"
    thickness_mm: float = Field(..., gt=0.0)
    er: float = Field(4.3, gt=0.0)
    tan_d: float = Field(0.025, ge=0.0)
    mu_r: float = Field(1.0, gt=0.0)


class UnitCellSpec(BaseModel):
    """Complete physical description of a periodic metasurface unit cell."""

    name: str
    description: str = ""
    doi: Optional[str] = None
    period_x_mm: float = Field(..., gt=0.0)
    period_y_mm: float = Field(..., gt=0.0)
    layers: list[DielectricLayer]
    has_ground_plane: bool = True
    ground_thickness_mm: float = Field(0.035, gt=0.0)
    metal_name: str = "Copper"
    metal_thickness_mm: float = Field(0.035, gt=0.0)
    metal_conductivity_s_m: Optional[float] = 5.8e7  # None => PEC (Z_s = 0)
    sheet_resistance_ohm_sq: Optional[float] = None  # Explicit ohmic sheet (e.g. 377 Ohm/sq Salisbury screen)
    shapes: list[ShapePrimitive] = Field(default_factory=list)
    freq_start_ghz: float = Field(..., gt=0.0)
    freq_stop_ghz: float = Field(..., gt=0.0)
    num_freqs: int = Field(25, ge=2, le=401)
    theta_deg: float = Field(0.0, ge=0.0, lt=89.0)
    phi_deg: float = Field(0.0, ge=0.0, lt=360.0)
    claimed_absorption: Optional[float] = Field(None, ge=0.0, le=1.0)


def rasterize_unit_cell(spec: UnitCellSpec, nx: int = 24, ny: int = 24) -> np.ndarray:
    """Rasterize spec.shapes onto an (nx, ny) boolean conductor mask centered at (0, 0).

    Grid index (i, j) corresponds to cell center:
      x_i = -Px/2 + (i + 0.5) * dx
      y_j = -Py/2 + (j + 0.5) * dy
    """
    dx = spec.period_x_mm / nx
    dy = spec.period_y_mm / ny
    xs = -0.5 * spec.period_x_mm + (np.arange(nx) + 0.5) * dx
    ys = -0.5 * spec.period_y_mm + (np.arange(ny) + 0.5) * dy
    xx, yy = np.meshgrid(xs, ys, indexing="ij")

    mask = np.zeros((nx, ny), dtype=bool)
    for sh in spec.shapes:
        dx_c = xx - sh.cx_mm
        dy_c = yy - sh.cy_mm
        if abs(sh.angle_deg) > 1e-9:
            rad = math.radians(-sh.angle_deg)
            c, s = math.cos(rad), math.sin(rad)
            xr = c * dx_c - s * dy_c
            yr = s * dx_c + c * dy_c
        else:
            xr, yr = dx_c, dy_c

        if sh.kind == "rect":
            inside = (np.abs(xr) <= 0.5 * sh.wx_mm + 1e-12) & (np.abs(yr) <= 0.5 * sh.wy_mm + 1e-12)
        else:
            radius = 0.5 * sh.wx_mm
            inside = (xr**2 + yr**2) <= (radius**2 + 1e-12)

        if sh.operation == "add":
            mask |= inside
        else:
            mask &= ~inside
    return mask


def get_preset_unit_cell(preset_name: str) -> UnitCellSpec:
    """Return built-in analytical and published benchmark UnitCellSpec presets."""
    key = preset_name.strip().lower()
    presets = _build_presets()
    if key not in presets:
        available = ", ".join(sorted(presets))
        raise ValueError(f"Unknown preset {preset_name!r}. Available presets: {available}")
    return presets[key]


def list_preset_names() -> list[str]:
    return sorted(_build_presets().keys())


def _build_presets() -> dict[str, UnitCellSpec]:
    return {
        # 1. Exact analytical absorber: Salisbury Screen (Z_s = 376.73 Ohm/sq at d = lambda/4 = 7.5 mm -> 10 GHz)
        "salisbury_screen": UnitCellSpec(
            name="salisbury_screen",
            description="Analytical Salisbury screen (376.73 Ohm/sq resistive sheet, lambda/4 air spacer at 10 GHz).",
            period_x_mm=10.0,
            period_y_mm=10.0,
            layers=[DielectricLayer(name="Air", thickness_mm=7.4948, er=1.0, tan_d=0.0)],
            has_ground_plane=True,
            metal_name="ResistiveSheet",
            sheet_resistance_ohm_sq=376.730313668,
            shapes=[ShapePrimitive(kind="rect", operation="add", cx_mm=0.0, cy_mm=0.0, wx_mm=10.0, wy_mm=10.0, label="full_sheet")],
            freq_start_ghz=5.0,
            freq_stop_ghz=15.0,
            num_freqs=21,
            claimed_absorption=0.99,
        ),
        # 2. C4 symmetric microwave patch (zero cross-polarization control)
        "symmetric_patch": UnitCellSpec(
            name="symmetric_patch",
            description="C4-symmetric square copper patch on lossy FR-4 (zero cross-pol control).",
            period_x_mm=10.0,
            period_y_mm=10.0,
            layers=[DielectricLayer(name="FR-4", thickness_mm=1.6, er=4.3, tan_d=0.025)],
            has_ground_plane=True,
            metal_name="Copper",
            metal_conductivity_s_m=5.8e7,
            shapes=[ShapePrimitive(kind="rect", operation="add", cx_mm=0.0, cy_mm=0.0, wx_mm=6.2, wy_mm=6.2, label="square_patch")],
            freq_start_ghz=8.0,
            freq_stop_ghz=16.0,
            num_freqs=21,
            claimed_absorption=None,
        ),
        # 3. 45-deg diagonal cut-wire cross-polarizer (classic absorber misidentification!)
        "diagonal_cutwire": UnitCellSpec(
            name="diagonal_cutwire",
            description="45-deg diagonal cut-wire metasurface: broadband cross-polarizer often mistaken for an absorber when R_xy is ignored.",
            period_x_mm=10.0,
            period_y_mm=10.0,
            layers=[DielectricLayer(name="FR-4", thickness_mm=2.4, er=4.3, tan_d=0.002)],
            has_ground_plane=True,
            metal_name="Copper",
            metal_conductivity_s_m=5.8e7,
            shapes=[
                ShapePrimitive(
                    kind="rect", operation="add", cx_mm=0.0, cy_mm=0.0, wx_mm=9.2, wy_mm=1.8, angle_deg=45.0, label="diag_strip"
                )
            ],
            freq_start_ghz=8.0,
            freq_stop_ghz=18.0,
            num_freqs=26,
            claimed_absorption=0.90,
        ),
        # 4. Zhou et al. (WRCM, commented by Zafar, Masud, Rashid et al. 2021): double L-shaped microwave cell
        "zhou_2019_wrcm": UnitCellSpec(
            name="zhou_2019_wrcm",
            description=(
                "Double different-sized L-shaped microwave metasurface (Zhou et al.; commented by "
                "Zafar, Masud, Rashid et al., WRCM 2021). Claimed >90% absorption 11.07-23.36 GHz; actually a cross-polarizer."
            ),
            doi="10.1080/17455030.2020.1869350",
            period_x_mm=8.0,
            period_y_mm=8.0,
            layers=[DielectricLayer(name="FR-4", thickness_mm=1.6, er=4.3, tan_d=0.025)],
            has_ground_plane=True,
            metal_name="Copper",
            metal_thickness_mm=0.035,
            metal_conductivity_s_m=5.8e7,
            shapes=[
                # Outer L-shaped arm (horizontal + vertical legs)
                ShapePrimitive(kind="rect", operation="add", cx_mm=-1.0, cy_mm=2.1, wx_mm=5.2, wy_mm=0.8, label="outer_L_h"),
                ShapePrimitive(kind="rect", operation="add", cx_mm=-3.2, cy_mm=-0.1, wx_mm=0.8, wy_mm=5.2, label="outer_L_v"),
                # Inner smaller L-shaped arm (opposing corner)
                ShapePrimitive(kind="rect", operation="add", cx_mm=1.2, cy_mm=-2.1, wx_mm=4.0, wy_mm=0.8, label="inner_L_h"),
                ShapePrimitive(kind="rect", operation="add", cx_mm=2.8, cy_mm=-0.5, wx_mm=0.8, wy_mm=4.0, label="inner_L_v"),
            ],
            freq_start_ghz=10.0,
            freq_stop_ghz=24.0,
            num_freqs=29,
            claimed_absorption=0.90,
        ),
        # 5. Lu et al. (Symmetry 2018, 10, 293; commented by Ullah & Rashid, Symmetry 2024, 16, 445):
        #    Asymmetric double-split rings resonator on lossless FR-4 (P=40 um, L=36 um, w1=2 um, w2=4 um, g=2 um, dx=11 um, t1=7 um)
        "lu_2018_symmetry": UnitCellSpec(
            name="lu_2018_symmetry",
            description=(
                "Asymmetric double-split rings THz metasurface (Lu et al., Symmetry 2018, 10, 293; "
                "commented by Ullah & Rashid, Symmetry 2024, 16, 445). Lossless FR-4, P=40 um, d=7 um."
            ),
            doi="10.3390/sym10070293",
            period_x_mm=0.040,
            period_y_mm=0.040,
            layers=[DielectricLayer(name="FR-4 (lossless)", thickness_mm=0.007, er=4.3, tan_d=0.0)],
            has_ground_plane=True,
            ground_thickness_mm=0.000036,
            metal_name="Copper",
            metal_thickness_mm=0.000036,
            metal_conductivity_s_m=5.8e7,
            shapes=[
                # Outer ring L=36 um, w1=2 um
                ShapePrimitive(kind="rect", operation="add", cx_mm=0.0, cy_mm=0.0, wx_mm=0.036, wy_mm=0.036, label="outer_ring_add"),
                ShapePrimitive(kind="rect", operation="subtract", cx_mm=0.0, cy_mm=0.0, wx_mm=0.032, wy_mm=0.032, label="outer_ring_cut"),
                # Inner ring spaced inward with w2=4 um
                ShapePrimitive(kind="rect", operation="add", cx_mm=0.0, cy_mm=0.0, wx_mm=0.026, wy_mm=0.026, label="inner_ring_add"),
                ShapePrimitive(kind="rect", operation="subtract", cx_mm=0.0, cy_mm=0.0, wx_mm=0.018, wy_mm=0.018, label="inner_ring_cut"),
                # Asymmetric splits g=2 um offset by dx=11 um (top on outer, bottom-left on inner -> breaks x/y mirror symmetry)
                ShapePrimitive(kind="rect", operation="subtract", cx_mm=0.011, cy_mm=0.017, wx_mm=0.002, wy_mm=0.004, label="outer_gap"),
                ShapePrimitive(kind="rect", operation="subtract", cx_mm=-0.007, cy_mm=-0.011, wx_mm=0.002, wy_mm=0.006, label="inner_gap"),
            ],
            freq_start_ghz=3500.0,
            freq_stop_ghz=5500.0,
            num_freqs=26,
            claimed_absorption=0.985,
        ),
    }
