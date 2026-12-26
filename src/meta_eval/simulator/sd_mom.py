"""Stage 4a: Fast full-wave 2D periodic Spectral-Domain Rooftop Method of Moments (SD-MoM) solver.

Computes the full 2x2 Jones reflection matrix (R_xx, R_xy, R_yx, R_yy), all propagating
higher-order Floquet grating-lobe powers, true vs. co-only absorption, Polarization Conversion
Ratio (PCR), and u-v orthogonal axis magnitude/phase decomposition for arbitrary planar
metasurface patterns on multilayer grounded/ungrounded dielectric stacks.

Convention: time-harmonic exp(+j * omega * t).
"""

from __future__ import annotations

import math
from enum import Enum
from typing import Optional

import numpy as np
from pydantic import BaseModel, Field

from meta_eval.physics.constants import C0_MM_GHZ, MU0
from meta_eval.simulator.geometry import UnitCellSpec, rasterize_unit_cell

ETA0 = 376.730313668  # Free-space intrinsic impedance (Ohm)


class VerificationVerdict(str, Enum):
    CONFIRMED_CROSS_POLARIZER = "CONFIRMED_CROSS_POLARIZER"
    CONFIRMED_GRATING_LOBE = "CONFIRMED_GRATING_LOBE"
    CONFIRMED_DISCREPANCY = "CONFIRMED_DISCREPANCY"
    CONSISTENT = "CONSISTENT"


class FrequencyPointResult(BaseModel):
    freq_ghz: float
    r_xx_re: float
    r_xx_im: float
    r_xy_re: float
    r_xy_im: float
    r_yx_re: float
    r_yx_im: float
    r_yy_re: float
    r_yy_im: float
    r_co_y_db: float
    r_cross_y_db: float
    a_co_only_y: float  # What papers omitting R_xy & grating lobes report: 1 - |R_yy|^2
    a_true_y: float     # True physical absorption accounting for R_xy + grating lobes (+ T)
    a_co_only_x: float
    a_true_x: float
    pcr_y: float
    pcr_x: float
    grating_power_y: float
    r_uu_mag: float
    r_vv_mag: float
    delta_phi_uv_deg: float


class SimulationResult(BaseModel):
    spec_name: str
    grid_nx: int
    grid_ny: int
    solver_backend: str = "builtin_rooftop"
    points: list[FrequencyPointResult] = Field(default_factory=list)
    max_a_co_only: float = 0.0
    max_a_true: float = 0.0
    max_pcr: float = 0.0
    max_absorption_gap: float = 0.0
    max_grating_power: float = 0.0
    verdict: VerificationVerdict = VerificationVerdict.CONSISTENT
    summary: str = ""


def _kz_branch(k0: float, er_complex: complex, mu_r: float, kt2: np.ndarray) -> np.ndarray:
    """Compute kz = sqrt(k0^2 * er * mu_r - kt^2) with Re(kz) >= 0 and Im(kz) <= 0."""
    val = (k0**2) * er_complex * mu_r - kt2
    kz = np.sqrt(val.astype(np.complex128))
    # Enforce Im(kz) <= 0 (for exp(+j*omega*t), exp(-j*kz*z) must decay in +z)
    flip = (kz.imag > 1e-15) | ((np.abs(kz.imag) <= 1e-15) & (kz.real < 0))
    kz = np.where(flip, -kz, kz)
    # Avoid exact division by zero at Wood anomaly (kz == 0)
    kz = np.where(np.abs(kz) < 1e-12, 1e-12 - 1e-12j, kz)
    return kz


def _layer_admittances_te_tm(
    k0: float, er_complex: complex, mu_r: float, kz: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Return (Y_TE, Y_TM) wave admittances for a homogeneous layer."""
    y_te = kz / (ETA0 * k0 * mu_r)
    y_tm = (k0 * er_complex) / (ETA0 * kz)
    return y_te, y_tm


def _stack_input_admittance_te_tm(
    k0: float,
    kt2: np.ndarray,
    spec: UnitCellSpec,
    y0_te: np.ndarray,
    y0_tm: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute looking-down input admittance (Y_sub_TE, Y_sub_TM) at z=0 via overflow-safe Gamma transfer."""
    if not spec.layers:
        if spec.has_ground_plane:
            return np.full_like(y0_te, 1e12), np.full_like(y0_tm, 1e12)
        return y0_te.copy(), y0_tm.copy()

    # Start at bottom interface (layer 0 bottom)
    y_load_te: np.ndarray | None = None if spec.has_ground_plane else y0_te.copy()
    y_load_tm: np.ndarray | None = None if spec.has_ground_plane else y0_tm.copy()

    for layer in spec.layers:
        er_c = layer.er * (1.0 - 1j * layer.tan_d)
        kz = _kz_branch(k0, er_c, layer.mu_r, kt2)
        yl_te, yl_tm = _layer_admittances_te_tm(k0, er_c, layer.mu_r, kz)
        d_m = layer.thickness_mm * 1e-3
        # exp(-2j * kz * d) has magnitude <= 1 since Im(kz) <= 0
        phase = np.exp(-2j * kz * d_m)

        if y_load_te is None:
            gamma_te = -phase
            gamma_tm = -phase
        else:
            gamma_te = ((yl_te - y_load_te) / (yl_te + y_load_te)) * phase
            gamma_tm = ((yl_tm - y_load_tm) / (yl_tm + y_load_tm)) * phase

        # Avoid singularity if 1 + gamma == 0 (perfect short at resonance)
        denom_te = np.where(np.abs(1.0 + gamma_te) < 1e-12, 1e-12, 1.0 + gamma_te)
        denom_tm = np.where(np.abs(1.0 + gamma_tm) < 1e-12, 1e-12, 1.0 + gamma_tm)
        y_load_te = yl_te * (1.0 - gamma_te) / denom_te
        y_load_tm = yl_tm * (1.0 - gamma_tm) / denom_tm

    assert y_load_te is not None and y_load_tm is not None
    return y_load_te, y_load_tm


def _rotate_te_tm_to_xy(
    kx: np.ndarray, ky: np.ndarray, y_te: np.ndarray, y_tm: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Rotate diagonal (Y_TM, Y_TE) in (u_par, u_perp) to 2x2 dyadic (Yxx, Yxy, Yyx, Yyy)."""
    kt2 = kx**2 + ky**2
    safe_kt2 = np.where(kt2 > 1e-24, kt2, 1.0)
    c2 = np.where(kt2 > 1e-24, (kx**2) / safe_kt2, 1.0)
    s2 = np.where(kt2 > 1e-24, (ky**2) / safe_kt2, 0.0)
    cs = np.where(kt2 > 1e-24, (kx * ky) / safe_kt2, 0.0)

    yxx = y_tm * c2 + y_te * s2
    yyy = y_tm * s2 + y_te * c2
    yxy = (y_tm - y_te) * cs
    return yxx, yxy, yxy, yyy


def _sheet_impedance_ohm(spec: UnitCellSpec, freq_ghz: float) -> complex:
    """Compute effective surface impedance Z_s (Ohm/sq) of the top patterned layer."""
    if spec.sheet_resistance_ohm_sq is not None:
        return complex(spec.sheet_resistance_ohm_sq, 0.0)
    if spec.metal_conductivity_s_m is None:
        return 0.0 + 0.0j
    omega = 2.0 * math.pi * freq_ghz * 1e9
    sigma = spec.metal_conductivity_s_m
    t_m = spec.metal_thickness_mm * 1e-3
    # Surface impedance transition: thick metal -> Leontovich (1+j)*sqrt(w*mu0/(2*sigma)),
    # ultra-thin film (t << delta) -> 1/(sigma * t)
    z_bulk = (1.0 + 1j) * math.sqrt(omega * MU0 / (2.0 * sigma))
    delta = math.sqrt(2.0 / (omega * MU0 * sigma))
    if t_m < 0.8 * delta:
        return complex(1.0 / (sigma * t_m), z_bulk.imag)
    return z_bulk


def _fold_and_ifft2(spectrum: np.ndarray, nx: int, ny: int, m_vals: np.ndarray, n_vals: np.ndarray) -> np.ndarray:
    """Fold spectral array onto (nx, ny) modulo indices and compute sum over (m,n) of S[m,n]*exp(j*2pi*(m*di/nx + n*dj/ny))."""
    folded = np.zeros((nx, ny), dtype=np.complex128)
    m_mod = m_vals % nx
    n_mod = n_vals % ny
    np.add.at(folded, (m_mod[:, None], n_mod[None, :]), spectrum)
    # np.fft.ifft2(F)[di, dj] = (1/(nx*ny)) * sum_{p,q} F[p,q] * exp(+j*2pi*(p*di/nx + q*dj/ny))
    return np.fft.ifft2(folded) * (nx * ny)


def _solve_single_frequency(
    spec: UnitCellSpec,
    freq_ghz: float,
    mask: np.ndarray,
    harmonics_mult: int = 2,
) -> FrequencyPointResult:
    """Solve periodic EFIE at one frequency using Rooftop SD-MoM for both x- and y-polarized incidence."""
    nx, ny = mask.shape
    px = spec.period_x_mm * 1e-3
    py = spec.period_y_mm * 1e-3
    dx = px / nx
    dy = py / ny
    cell_area = px * py

    k0 = 2.0 * math.pi * freq_ghz / (C0_MM_GHZ * 1e-3)
    theta = math.radians(spec.theta_deg)
    phi = math.radians(spec.phi_deg)
    kx0 = k0 * math.sin(theta) * math.cos(phi)
    ky0 = k0 * math.sin(theta) * math.sin(phi)

    # Floquet harmonics grid
    mx_max = harmonics_mult * nx
    my_max = harmonics_mult * ny
    m_vals = np.arange(-mx_max, mx_max + 1)
    n_vals = np.arange(-my_max, my_max + 1)
    kx = kx0 + (2.0 * math.pi / px) * m_vals[:, None]
    ky = ky0 + (2.0 * math.pi / py) * n_vals[None, :]
    kt2 = kx**2 + ky**2

    # Free-space & substrate admittances
    kz0 = _kz_branch(k0, 1.0 + 0.0j, 1.0, kt2)
    y0_te, y0_tm = _layer_admittances_te_tm(k0, 1.0 + 0.0j, 1.0, kz0)
    ysub_te, ysub_tm = _stack_input_admittance_te_tm(k0, kt2, spec, y0_te, y0_tm)

    y0_xx, y0_xy, y0_yx, y0_yy = _rotate_te_tm_to_xy(kx, ky, y0_te, y0_tm)
    yt_te = y0_te + ysub_te
    yt_tm = y0_tm + ysub_tm
    yt_xx, yt_xy, yt_yx, yt_yy = _rotate_te_tm_to_xy(kx, ky, yt_te, yt_tm)

    # Dyadic Green's function G = -Y_tot^{-1}
    det_yt = yt_xx * yt_yy - yt_xy * yt_yx
    g_xx = -yt_yy / det_yt
    g_yy = -yt_xx / det_yt
    g_xy = yt_xy / det_yt
    g_yx = yt_yx / det_yt

    # Fundamental (0,0) indices
    m0 = mx_max
    n0 = my_max

    # Bare-slab tangential E-field transfer: E_bare = 2 * Y_tot(0,0)^{-1} * Y_0(0,0) * E_inc
    # Since G = -Y_tot^{-1}, -2 * G(0,0) * Y_0(0,0) = 2 * Y_tot(0,0)^{-1} * Y_0(0,0)
    g00 = np.array([[g_xx[m0, n0], g_xy[m0, n0]], [g_yx[m0, n0], g_yy[m0, n0]]], dtype=np.complex128)
    y00 = np.array([[y0_xx[m0, n0], y0_xy[m0, n0]], [y0_yx[m0, n0], y0_yy[m0, n0]]], dtype=np.complex128)
    bare_transfer = -2.0 * (g00 @ y00)

    # Active x-rooftops and y-rooftops (straddling adjacent conductor pixels periodically)
    x_active = mask & np.roll(mask, -1, axis=0)
    y_active = mask & np.roll(mask, -1, axis=1)
    ix_idx, jx_idx = np.nonzero(x_active)
    iy_idx, jy_idx = np.nonzero(y_active)
    n_bx = len(ix_idx)
    n_by = len(iy_idx)
    n_tot = n_bx + n_by

    z_s = _sheet_impedance_ohm(spec, freq_ghz)

    # If no active conductor basis functions (bare dielectric slab), return exact bare reflection
    if n_tot == 0:
        r_mat = bare_transfer - np.eye(2, dtype=np.complex128)
        return _pack_point_result(freq_ghz, r_mat, 0.0, 0.0, 0.0, 0.0)

    # Rooftop Fourier transform envelopes W_x, W_y (np.sinc(u) = sin(pi*u)/(pi*u))
    wx_spec = dx * dy * (np.sinc(kx * dx / (2.0 * math.pi)) ** 2) * np.sinc(ky * dy / (2.0 * math.pi))
    wy_spec = dx * dy * np.sinc(kx * dx / (2.0 * math.pi)) * (np.sinc(ky * dy / (2.0 * math.pi)) ** 2)

    # Half-cell shift phase for cross blocks xy (x_p - x_q has +dx/2, y_p - y_q has -dy/2)
    shift_xy = np.exp(1j * (kx * (0.5 * dx) - ky * (0.5 * dy)))
    shift_yx = np.conj(shift_xy)

    # Precompute Toeplitz interaction kernels via folded 2D IFFT
    # Note: EFIE is Z_s * M * I - Z_spec * I = V_bare  (since E_bare + G*J = Z_s*J => (Z_s*M - G_gal)*I = V)
    k_xx = _fold_and_ifft2((wx_spec**2) * g_xx / cell_area, nx, ny, m_vals, n_vals)
    k_yy = _fold_and_ifft2((wy_spec**2) * g_yy / cell_area, nx, ny, m_vals, n_vals)
    k_xy = _fold_and_ifft2(wx_spec * wy_spec * g_xy * shift_xy / cell_area, nx, ny, m_vals, n_vals)
    k_yx = _fold_and_ifft2(wy_spec * wx_spec * g_yx * shift_yx / cell_area, nx, ny, m_vals, n_vals)

    # Assemble Galerkin matrix A * I = V, where A = Z_s * M - G_gal
    amat = np.zeros((n_tot, n_tot), dtype=np.complex128)

    if n_bx > 0:
        di_xx = (ix_idx[:, None] - ix_idx[None, :]) % nx
        dj_xx = (jx_idx[:, None] - jx_idx[None, :]) % ny
        amat[:n_bx, :n_bx] = -k_xx[di_xx, dj_xx]
        if abs(z_s) > 0:
            # Exact rooftop overlap: 2/3 self, 1/6 adjacent in x (same j)
            same_j = jx_idx[:, None] == jx_idx[None, :]
            diag_x = (ix_idx[:, None] == ix_idx[None, :]) & same_j
            adj_x = (((ix_idx[:, None] - ix_idx[None, :]) % nx == 1) | ((ix_idx[None, :] - ix_idx[:, None]) % nx == 1)) & same_j
            amat[:n_bx, :n_bx] += z_s * (dx * dy) * ((2.0 / 3.0) * diag_x + (1.0 / 6.0) * adj_x)

    if n_by > 0:
        di_yy = (iy_idx[:, None] - iy_idx[None, :]) % nx
        dj_yy = (jy_idx[:, None] - jy_idx[None, :]) % ny
        amat[n_bx:, n_bx:] = -k_yy[di_yy, dj_yy]
        if abs(z_s) > 0:
            same_i = iy_idx[:, None] == iy_idx[None, :]
            diag_y = (jy_idx[:, None] == jy_idx[None, :]) & same_i
            adj_y = (((jy_idx[:, None] - jy_idx[None, :]) % ny == 1) | ((jy_idx[None, :] - jy_idx[:, None]) % ny == 1)) & same_i
            amat[n_bx:, n_bx:] += z_s * (dx * dy) * ((2.0 / 3.0) * diag_y + (1.0 / 6.0) * adj_y)

    if n_bx > 0 and n_by > 0:
        di_xy = (ix_idx[:, None] - iy_idx[None, :]) % nx
        dj_xy = (jx_idx[:, None] - jy_idx[None, :]) % ny
        amat[:n_bx, n_bx:] = -k_xy[di_xy, dj_xy]

        di_yx = (iy_idx[:, None] - ix_idx[None, :]) % nx
        dj_yx = (jy_idx[:, None] - jx_idx[None, :]) % ny
        amat[n_bx:, :n_bx] = -k_yx[di_yx, dj_yx]

    # Basis centers relative to (-Px/2, -Py/2)
    xc_x = -0.5 * px + (ix_idx + 1.0) * dx
    yc_x = -0.5 * py + (jx_idx + 0.5) * dy
    xc_y = -0.5 * px + (iy_idx + 0.5) * dx
    yc_y = -0.5 * py + (jy_idx + 1.0) * dy

    # Build RHS for both x-pol (col 0) and y-pol (col 1) simultaneously!
    # V_p = int f_p*(r) * E_bare(0,0) * exp(-j*(kx0*x + ky0*y)) dS = W_p(kx0, ky0) * exp(-j*(kx0*xc + ky0*yc)) * E_bare
    rhs = np.zeros((n_tot, 2), dtype=np.complex128)
    wx00 = wx_spec[m0, n0]
    wy00 = wy_spec[m0, n0]
    phase_x0 = np.exp(-1j * (kx0 * xc_x + ky0 * yc_x))
    phase_y0 = np.exp(-1j * (kx0 * xc_y + ky0 * yc_y))

    for pol_idx, e_inc in enumerate((np.array([1.0, 0.0]), np.array([0.0, 1.0]))):
        e_bare = bare_transfer @ e_inc
        if n_bx > 0:
            rhs[:n_bx, pol_idx] = wx00 * phase_x0 * e_bare[0]
        if n_by > 0:
            rhs[n_bx:, pol_idx] = wy00 * phase_y0 * e_bare[1]

    # Solve A * I = V
    sol = np.linalg.solve(amat, rhs)

    # Evaluate propagating Floquet modes (m,n) where kt2 < k0^2
    prop_mask = kt2 < (k0**2 - 1e-12)
    pm_idx, pn_idx = np.nonzero(prop_mask)

    r_mat = np.zeros((2, 2), dtype=np.complex128)
    total_ref_power = [0.0, 0.0]
    grating_power = [0.0, 0.0]

    for pol_idx, e_inc in enumerate((np.array([1.0, 0.0]), np.array([0.0, 1.0]))):
        ix_cur = sol[:n_bx, pol_idx]
        iy_cur = sol[n_bx:, pol_idx]
        e_bare = bare_transfer @ e_inc
        p_inc = float(np.real(np.vdot(e_inc, y00 @ e_inc)))

        for mi, ni in zip(pm_idx, pn_idx):
            kxm = float(kx[mi, 0])
            kyn = float(ky[0, ni])
            # Surface current Fourier coefficient J_tilde(m,n) = (1/Area) * sum_p I_p * W_p * exp(+j*(kxm*xc + kyn*yc))
            jx_mn = (
                (wx_spec[mi, ni] / cell_area) * np.dot(ix_cur, np.exp(1j * (kxm * xc_x + kyn * yc_x)))
                if n_bx > 0
                else 0.0j
            )
            jy_mn = (
                (wy_spec[mi, ni] / cell_area) * np.dot(iy_cur, np.exp(1j * (kxm * xc_y + kyn * yc_y)))
                if n_by > 0
                else 0.0j
            )
            e_scat_x = g_xx[mi, ni] * jx_mn + g_xy[mi, ni] * jy_mn
            e_scat_y = g_yx[mi, ni] * jx_mn + g_yy[mi, ni] * jy_mn

            if mi == m0 and ni == n0:
                e_ref = np.array([e_bare[0] + e_scat_x - e_inc[0], e_bare[1] + e_scat_y - e_inc[1]], dtype=np.complex128)
                r_mat[:, pol_idx] = e_ref
            else:
                e_ref = np.array([e_scat_x, e_scat_y], dtype=np.complex128)

            y0_mn = np.array(
                [[y0_xx[mi, ni], y0_xy[mi, ni]], [y0_yx[mi, ni], y0_yy[mi, ni]]], dtype=np.complex128
            )
            p_mode = float(np.real(np.vdot(e_ref, y0_mn @ e_ref))) / max(p_inc, 1e-18)
            total_ref_power[pol_idx] += p_mode
            if not (mi == m0 and ni == n0):
                grating_power[pol_idx] += p_mode

    return _pack_point_result(
        freq_ghz,
        r_mat,
        total_ref_power[0],
        total_ref_power[1],
        grating_power[0],
        grating_power[1],
    )


def _pack_point_result(
    freq_ghz: float,
    r_mat: np.ndarray,
    total_ref_x: float,
    total_ref_y: float,
    grating_x: float,
    grating_y: float,
) -> FrequencyPointResult:
    r_xx, r_xy = complex(r_mat[0, 0]), complex(r_mat[0, 1])
    r_yx, r_yy = complex(r_mat[1, 0]), complex(r_mat[1, 1])

    # Specular reflection powers (used if total_ref == 0 for bare case)
    if total_ref_y == 0.0:
        total_ref_y = abs(r_yy) ** 2 + abs(r_xy) ** 2
    if total_ref_x == 0.0:
        total_ref_x = abs(r_xx) ** 2 + abs(r_yx) ** 2

    a_co_y = float(np.clip(1.0 - abs(r_yy) ** 2, -0.05, 1.0))
    a_true_y = float(np.clip(1.0 - total_ref_y, -0.05, 1.0))
    a_co_x = float(np.clip(1.0 - abs(r_xx) ** 2, -0.05, 1.0))
    a_true_x = float(np.clip(1.0 - total_ref_x, -0.05, 1.0))

    denom_y = abs(r_yy) ** 2 + abs(r_xy) ** 2
    denom_x = abs(r_xx) ** 2 + abs(r_yx) ** 2
    pcr_y = float((abs(r_xy) ** 2) / denom_y) if denom_y > 1e-12 else 0.0
    pcr_x = float((abs(r_yx) ** 2) / denom_x) if denom_x > 1e-12 else 0.0

    # u-v orthogonal axis decomposition (+45 / -45 deg)
    r_uu = 0.5 * (r_xx + r_yy + r_xy + r_yx)
    r_vv = 0.5 * (r_xx + r_yy - r_xy - r_yx)
    dphi = math.degrees(math.atan2((r_uu / r_vv).imag, (r_uu / r_vv).real)) if abs(r_vv) > 1e-12 else 0.0

    r_co_y_db = 20.0 * math.log10(max(abs(r_yy), 1e-6))
    r_cr_y_db = 20.0 * math.log10(max(abs(r_xy), 1e-6))

    return FrequencyPointResult(
        freq_ghz=round(freq_ghz, 5),
        r_xx_re=r_xx.real,
        r_xx_im=r_xx.imag,
        r_xy_re=r_xy.real,
        r_xy_im=r_xy.imag,
        r_yx_re=r_yx.real,
        r_yx_im=r_yx.imag,
        r_yy_re=r_yy.real,
        r_yy_im=r_yy.imag,
        r_co_y_db=round(r_co_y_db, 3),
        r_cross_y_db=round(r_cr_y_db, 3),
        a_co_only_y=round(a_co_y, 5),
        a_true_y=round(a_true_y, 5),
        a_co_only_x=round(a_co_x, 5),
        a_true_x=round(a_true_x, 5),
        pcr_y=round(pcr_y, 5),
        pcr_x=round(pcr_x, 5),
        grating_power_y=round(grating_y, 5),
        r_uu_mag=round(abs(r_uu), 5),
        r_vv_mag=round(abs(r_vv), 5),
        delta_phi_uv_deg=round(dphi, 2),
    )


def auto_grid_resolution(spec: UnitCellSpec) -> tuple[int, int]:
    """Select an appropriate (nx, ny) grid resolution based on smallest shape feature size."""
    if not spec.shapes:
        return 20, 20
    min_feat = min(min(s.wx_mm, s.wy_mm) for s in spec.shapes if s.wx_mm > 0 and s.wy_mm > 0)
    if min_feat <= 0:
        return 24, 24
    # Aim for >= 2 pixels across the smallest feature, clamped to [20, 40]
    nx = max(20, min(40, int(math.ceil(2.0 * spec.period_x_mm / min_feat))))
    ny = max(20, min(40, int(math.ceil(2.0 * spec.period_y_mm / min_feat))))
    return nx, ny


def simulate_unit_cell(
    spec: UnitCellSpec,
    *,
    nx: int | None = None,
    ny: int | None = None,
    harmonics_mult: int = 2,
    backend: str = "auto",
) -> SimulationResult:
    """Run full-wave periodic EM frequency sweep and emit an automated discrepancy verdict.

    backend:
      - "auto": uses high-fidelity Conformal Periodic RWG EFIE-MoM (`metasurface-sim`)
        when installed (unless explicit rooftop nx/ny grid override is requested), falling
        back seamlessly to the built-in rooftop SD-MoM solver.
      - "metasurface_sim": forces Conformal Periodic RWG EFIE-MoM via `metasurface-sim`.
      - "builtin": forces the built-in rectangular-grid rooftop SD-MoM solver.
    """
    b_key = backend.strip().lower()
    if b_key not in ("auto", "metasurface_sim", "builtin"):
        raise ValueError(f"Unknown backend {backend!r}. Expected 'auto', 'metasurface_sim', or 'builtin'.")

    if b_key == "metasurface_sim" or (b_key == "auto" and nx is None and ny is None):
        from meta_eval.simulator.metasurface_sim_backend import (
            HAS_METASURFACE_SIM,
            simulate_with_metasurface_sim,
        )

        if HAS_METASURFACE_SIM:
            return simulate_with_metasurface_sim(spec)
        if b_key == "metasurface_sim":
            raise ImportError(
                "backend='metasurface_sim' requested, but metasurface-sim is not installed in this environment."
            )

    auto_nx, auto_ny = auto_grid_resolution(spec)
    grid_nx = nx if nx is not None else auto_nx
    grid_ny = ny if ny is not None else auto_ny
    mask = rasterize_unit_cell(spec, nx=grid_nx, ny=grid_ny)
    freqs = np.linspace(spec.freq_start_ghz, spec.freq_stop_ghz, spec.num_freqs)
    points = [
        _solve_single_frequency(spec, float(f), mask, harmonics_mult=harmonics_mult)
        for f in freqs
    ]

    max_a_co = max(max(p.a_co_only_y, p.a_co_only_x) for p in points)
    max_a_true = max(max(p.a_true_y, p.a_true_x) for p in points)
    max_pcr = max(max(p.pcr_y, p.pcr_x) for p in points)
    max_gap = max(max(p.a_co_only_y - p.a_true_y, p.a_co_only_x - p.a_true_x) for p in points)
    max_grating = max(p.grating_power_y for p in points)

    if max_pcr >= 0.45 and max_gap >= 0.20:
        verdict = VerificationVerdict.CONFIRMED_CROSS_POLARIZER
        summary = (
            f"Confirmed cross-polarization discrepancy: peak co-only absorption reaches {max_a_co*100:.1f}%, "
            f"but including R_xy reduces absorption by up to {max_gap*100:.1f}% (peak PCR = {max_pcr*100:.1f}%, "
            f"max true absorption = {max_a_true*100:.1f}%)."
        )
    elif max_grating >= 0.15 and max_gap >= 0.15:
        verdict = VerificationVerdict.CONFIRMED_GRATING_LOBE
        summary = (
            f"Confirmed grating-lobe leakage: up to {max_grating*100:.1f}% of incident power scatters into "
            f"higher-order Floquet modes, inflating apparent (0,0)-mode absorption by {max_gap*100:.1f}%."
        )
    elif spec.claimed_absorption is not None and (spec.claimed_absorption - max_a_true) >= 0.25:
        verdict = VerificationVerdict.CONFIRMED_DISCREPANCY
        summary = (
            f"Simulated true peak absorption ({max_a_true*100:.1f}%) falls well below claimed absorption "
            f"({spec.claimed_absorption*100:.1f}%)."
        )
    else:
        verdict = VerificationVerdict.CONSISTENT
        summary = (
            f"Consistent response: peak true absorption = {max_a_true*100:.1f}%, "
            f"peak PCR = {max_pcr*100:.1f}%, max co-vs-true gap = {max_gap*100:.1f}%."
        )

    return SimulationResult(
        spec_name=spec.name,
        grid_nx=grid_nx,
        grid_ny=grid_ny,
        points=points,
        max_a_co_only=round(max_a_co, 4),
        max_a_true=round(max_a_true, 4),
        max_pcr=round(max_pcr, 4),
        max_absorption_gap=round(max_gap, 4),
        max_grating_power=round(max_grating, 4),
        verdict=verdict,
        summary=summary,
    )
