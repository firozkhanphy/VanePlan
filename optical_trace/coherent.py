"""Headless analytical reference for coherent scattered-return phase coupling and readout noise.

Conventions (per ARCHITECTURE.md):
  - Harmonic time dependence: Re(E * exp(-i * omega * t))
  - Forward propagation phase: +2 * pi * delta_opl_m / wavelength_m
  - Power-normalized readout mode: a_0 = sqrt(carrier_power_w) in sqrt(W) at phase 0 rad
  - Explicit SI units on all inputs and outputs (m, W, rad, 1/m, W/m, m^2/Hz, m/sqrt(Hz))

All expressions avoid subtracting nearly equal totals so picometer-scale displacements remain
accurate in binary64, even when returns carry large static common optical path offsets.
"""

from __future__ import annotations

import cmath
import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any

import numpy as np

COHERENT_SCHEMA = "vaneplan.coherent-return/1"
DEFAULT_WAVELENGTH_M = 1064e-9
_TWO_PI = 2.0 * math.pi
_DECIMAL_PREC = 60
_SMALL_SIGNAL_PHASE_WARN_RAD = 0.1


def _finite_real(value: Any, name: str, *, low: float | None = None, strict_low: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValueError(f"{name} must be a finite real number.")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite.")
    if low is not None:
        if strict_low and out <= low:
            raise ValueError(f"{name} must be strictly greater than {low}.")
        if not strict_low and out < low:
            raise ValueError(f"{name} must be >= {low}.")
    return out


def _finite_complex(value: Any, name: str) -> complex:
    if isinstance(value, bool) or not isinstance(
        value, (int, float, complex, np.integer, np.floating, np.complexfloating)
    ):
        raise ValueError(f"{name} must be a finite complex number.")
    out = complex(value)
    if not (math.isfinite(out.real) and math.isfinite(out.imag)):
        raise ValueError(f"{name} must be finite.")
    return out


def _cos_diff(alpha: float, delta: float) -> float:
    """Cancellation-free cos(alpha + delta) - cos(alpha)."""
    half = math.sin(0.5 * delta)
    return -2.0 * math.cos(alpha) * (half * half) - math.sin(alpha) * math.sin(delta)


def _common_opl_phase_rad(common_opl_m: float, wavelength_m: float) -> float:
    """Reduce static common optical path modulo wavelength_m in high precision."""
    if common_opl_m == 0.0:
        return 0.0
    with localcontext() as ctx:
        ctx.prec = _DECIMAL_PREC
        opl_d = Decimal.from_float(common_opl_m)
        lam_d = Decimal.from_float(wavelength_m)
        cycles = opl_d / lam_d
        frac = cycles - int(cycles)
        rem = float(frac)
    phase = math.remainder(_TWO_PI * rem, _TWO_PI)
    return 0.0 if phase == 0.0 else phase


def _normalize_phase_rad(phase_rad: float) -> float:
    wrapped = math.remainder(phase_rad, _TWO_PI)
    return 0.0 if wrapped == 0.0 else wrapped


@dataclass(frozen=True)
class ScatteredReturn:
    """One weak coherent scattered-return path coupled into the readout mode.

    Specify exactly one of:
      - ``amplitude_ratio``: nonnegative field amplitude ratio |E_ret| / |E_carrier| before
        applying ``mode_overlap``.
      - ``power_w``: nonnegative return optical power in W before applying ``mode_overlap``.

    ``mode_overlap`` is the complex modal overlap integral eta = integral(u^dagger * v) dA
    with |eta| <= 1, where |eta|^2 is the coupled power fraction and arg(eta) adds to phase.
    ``optical_path_multiplier`` defaults to 2.0 for a normal-incidence retro-return
    (Delta_OPL = 2 * n * x, Delta_phi = 4 * pi * n * x / lambda_0). Signed values are
    intentionally supported: positive values lengthen OPL for positive displacement ``x``,
    negative values reverse the displacement sign convention, and ``0.0`` represents a
    stationary surface insensitive to ``x``.
    """

    id: str
    amplitude_ratio: float | None = None
    power_w: float | None = None
    mode_overlap: complex = 1.0 + 0.0j
    static_phase_rad: float = 0.0
    optical_path_multiplier: float = 2.0
    refractive_index: float = 1.0
    common_opl_m: float = 0.0

    def __post_init__(self):
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("Return id must be a nonempty string.")
        has_ratio = self.amplitude_ratio is not None
        has_power = self.power_w is not None
        if has_ratio == has_power:
            raise ValueError("Specify exactly one of amplitude_ratio or power_w.")
        if has_ratio:
            object.__setattr__(
                self, "amplitude_ratio", _finite_real(self.amplitude_ratio, "amplitude_ratio", low=0.0)
            )
        if has_power:
            object.__setattr__(self, "power_w", _finite_real(self.power_w, "power_w", low=0.0))
        eta = _finite_complex(self.mode_overlap, "mode_overlap")
        if abs(eta) > 1.0:
            raise ValueError("mode_overlap magnitude |eta| must be <= 1.")
        object.__setattr__(self, "mode_overlap", eta)
        object.__setattr__(
            self, "static_phase_rad", _finite_real(self.static_phase_rad, "static_phase_rad")
        )
        object.__setattr__(
            self,
            "optical_path_multiplier",
            _finite_real(self.optical_path_multiplier, "optical_path_multiplier"),
        )
        object.__setattr__(
            self,
            "refractive_index",
            _finite_real(self.refractive_index, "refractive_index", low=0.0, strict_low=True),
        )
        object.__setattr__(self, "common_opl_m", _finite_real(self.common_opl_m, "common_opl_m"))

    def phase_gain_rad_per_m(self, wavelength_m: float) -> float:
        """Return d(Delta_phi) / dx in rad/m for displacement x in meters."""
        lam = _finite_real(wavelength_m, "wavelength_m", low=0.0, strict_low=True)
        return _TWO_PI * self.optical_path_multiplier * self.refractive_index / lam

    def effective_static_phase_rad(self, wavelength_m: float) -> float:
        """Total static phase relative to carrier, including common OPL and overlap arg(eta)."""
        lam = _finite_real(wavelength_m, "wavelength_m", low=0.0, strict_low=True)
        overlap_phase = cmath.phase(self.mode_overlap) if self.mode_overlap != 0 else 0.0
        opl_phase = _common_opl_phase_rad(self.common_opl_m, lam)
        return _normalize_phase_rad(self.static_phase_rad + opl_phase + overlap_phase)

    def effective_amplitude_sqrt_w(self, carrier_power_w: float) -> float:
        """Coupled modal amplitude magnitude |eta| * sqrt(P_ret) in sqrt(W)."""
        p0 = _finite_real(carrier_power_w, "carrier_power_w", low=0.0)
        eta_mag = abs(self.mode_overlap)
        if self.power_w is not None:
            return eta_mag * math.sqrt(self.power_w)
        assert self.amplitude_ratio is not None
        return eta_mag * self.amplitude_ratio * math.sqrt(p0)

    def effective_amplitude_ratio(self, carrier_power_w: float) -> float | None:
        """Coupled dimensionless ratio |eta * E_ret| / sqrt(P_0), or None when P_0 == 0."""
        p0 = _finite_real(carrier_power_w, "carrier_power_w", low=0.0)
        if p0 == 0.0:
            return None
        eta_mag = abs(self.mode_overlap)
        if self.amplitude_ratio is not None:
            return eta_mag * self.amplitude_ratio
        assert self.power_w is not None
        return eta_mag * math.sqrt(self.power_w / p0)


def _validate_inputs(
    carrier_power_w: float,
    wavelength_m: float,
    returns: Sequence[ScatteredReturn],
    displacements_m: Sequence[float] | np.ndarray,
) -> tuple[float, float, tuple[ScatteredReturn, ...], tuple[float, ...]]:
    p0 = _finite_real(carrier_power_w, "carrier_power_w", low=0.0)
    lam = _finite_real(wavelength_m, "wavelength_m", low=0.0, strict_low=True)
    ret_tuple = tuple(returns)
    ids: set[str] = set()
    for ret in ret_tuple:
        if not isinstance(ret, ScatteredReturn):
            raise TypeError("All returns must be ScatteredReturn instances.")
        if ret.id in ids:
            raise ValueError(f"Duplicate return id: {ret.id!r}.")
        ids.add(ret.id)
        if p0 == 0.0 and ret.amplitude_ratio is not None:
            raise ValueError(
                f"Return {ret.id!r} specifies amplitude_ratio, which is undefined when carrier_power_w == 0."
            )
    disp_arr = np.asarray(displacements_m, dtype=float)
    if disp_arr.ndim != 1 or len(disp_arr) != len(ret_tuple):
        raise ValueError("displacements_m must be a 1D sequence matching len(returns).")
    if not np.all(np.isfinite(disp_arr)):
        raise ValueError("displacements_m values must be finite.")
    return p0, lam, ret_tuple, tuple(float(x) for x in disp_arr)


def evaluate_coherent_return(
    carrier_power_w: float,
    wavelength_m: float,
    returns: Sequence[ScatteredReturn],
    displacements_m: Sequence[float] | np.ndarray | None = None,
) -> dict[str, Any]:
    """Evaluate exact interference, small-signal sensitivity, and bounds in SI units.

    Returns a JSON-serializable dict tagged ``vaneplan.coherent-return/1``.
    Zero-denominator ratios (when ``carrier_power_w == 0``) are reported as ``None``.
    """
    if displacements_m is None:
        displacements_m = [0.0] * len(returns)
    p0, lam, ret_tuple, disp = _validate_inputs(carrier_power_w, wavelength_m, returns, displacements_m)
    a0 = math.sqrt(p0)
    k_count = len(ret_tuple)

    # Precompute modal amplitudes and unwrapped motion phases relative to static operating point.
    amps = [r.effective_amplitude_sqrt_w(p0) for r in ret_tuple]
    ratios = [r.effective_amplitude_ratio(p0) for r in ret_tuple]
    phi0_eff = [r.effective_static_phase_rad(lam) for r in ret_tuple]
    gains = [r.phase_gain_rad_per_m(lam) for r in ret_tuple]
    delta_phi = [g * x for g, x in zip(gains, disp)]

    # Static and displaced modal phasors (excluding carrier).
    a_static = [c * cmath.rect(1.0, ph) for c, ph in zip(amps, phi0_eff)]
    a_tot_static = complex(a0, 0.0) + sum(a_static, 0.0 + 0.0j)
    delta_a_list = [
        a_s * complex(-2.0 * (math.sin(0.5 * dph) ** 2), math.sin(dph))
        for a_s, dph in zip(a_static, delta_phi)
    ]
    delta_a_sum = sum(delta_a_list, 0.0 + 0.0j)
    a_tot = a_tot_static + delta_a_sum

    static_power_w = a_tot_static.real * a_tot_static.real + a_tot_static.imag * a_tot_static.imag
    # Cancellation-free power change delta_P = P(x) - P(0) separated into carrier-return
    # beating and pairwise return-return beating (zero self-power variation per return).
    delta_carrier_w = 0.0
    for c, ph, dph in zip(amps, phi0_eff, delta_phi):
        delta_carrier_w += 2.0 * a0 * c * _cos_diff(ph, dph)
    delta_beat_w = 0.0
    for i in range(k_count):
        ci, phi, dphi = amps[i], phi0_eff[i], delta_phi[i]
        for j in range(i + 1, k_count):
            cj, phj, dphj = amps[j], phi0_eff[j], delta_phi[j]
            alpha = phj - phi
            d_rel = dphj - dphi
            delta_beat_w += 2.0 * ci * cj * _cos_diff(alpha, d_rel)
    delta_power_w = delta_carrier_w + delta_beat_w
    power_w = static_power_w + delta_power_w
    # Cross-check exact |a_tot|^2 agrees at large power levels while preserving cancellation-free delta.
    power_direct_w = a_tot.real * a_tot.real + a_tot.imag * a_tot.imag

    # Exact first-order derivatives dP/dx_k|_{x=0} = -2 * g_k * Im(A_tot,0^* * a_{k,0}).
    sens_w_per_m = [
        -2.0 * g * (a_tot_static.conjugate() * a_s).imag
        for g, a_s in zip(gains, a_static)
    ]
    sens_per_m = [None if p0 == 0.0 else s / p0 for s in sens_w_per_m]
    linear_delta_w = sum(s * x for s, x in zip(sens_w_per_m, disp))
    nonlin_res_w = delta_power_w - linear_delta_w

    # Bounds and incoherent / random-phase comparisons.
    sum_c = sum(amps)
    sum_c2 = sum(c * c for c in amps)
    incoherent_power_w = p0 + sum_c2
    coherent_max_power_w = (a0 + sum_c) ** 2
    all_amps = [a0, *amps]
    max_idx = max(range(len(all_amps)), key=all_amps.__getitem__)
    max_amp = all_amps[max_idx]
    other_sum = sum(val for idx, val in enumerate(all_amps) if idx != max_idx)
    diff_min = max(0.0, max_amp - other_sum)
    coherent_min_power_w = diff_min * diff_min
    carrier_beat_peak_frac = None if p0 == 0.0 else (2.0 * sum_c / a0)
    random_phase_rms_frac = (
        None if p0 == 0.0 else math.sqrt(2.0 * sum(r * r for r in ratios if r is not None))
    )
    random_phase_rms_sens = (
        None
        if p0 == 0.0
        else math.sqrt(2.0 * sum((g * r) ** 2 for g, r in zip(gains, ratios) if r is not None))
    )

    notes = []
    if p0 == 0.0:
        notes.append("Carrier power is zero: fractional ratios and sensitivities are null.")
    if k_count == 0:
        notes.append("No scattered return components supplied.")
    elif all(c == 0.0 for c in amps):
        notes.append("All return components have zero effective coupled amplitude.")
    max_dphi = max((abs(d) for d in delta_phi), default=0.0)
    if max_dphi > _SMALL_SIGNAL_PHASE_WARN_RAD:
        notes.append(
            f"Max phase shift ({max_dphi:.4g} rad) exceeds small-signal threshold "
            f"({_SMALL_SIGNAL_PHASE_WARN_RAD} rad); use exact interference or time-domain output."
        )

    returns_out = []
    for idx, r in enumerate(ret_tuple):
        returns_out.append(
            {
                "id": r.id,
                "amplitude_ratio_input": r.amplitude_ratio,
                "power_w_input": r.power_w,
                "mode_overlap_real": r.mode_overlap.real,
                "mode_overlap_imag": r.mode_overlap.imag,
                "mode_overlap_abs": abs(r.mode_overlap),
                "mode_overlap_phase_rad": cmath.phase(r.mode_overlap) if r.mode_overlap != 0 else 0.0,
                "coupled_amplitude_sqrt_w": amps[idx],
                "coupled_amplitude_ratio": ratios[idx],
                "static_phase_rad": r.static_phase_rad,
                "common_opl_m": r.common_opl_m,
                "effective_static_phase_rad": phi0_eff[idx],
                "optical_path_multiplier": r.optical_path_multiplier,
                "refractive_index": r.refractive_index,
                "phase_gain_rad_per_m": gains[idx],
                "displacement_m": disp[idx],
                "delta_phi_rad": delta_phi[idx],
                "linear_sensitivity_w_per_m": sens_w_per_m[idx],
                "linear_sensitivity_per_m": sens_per_m[idx],
            }
        )

    return {
        "schema": COHERENT_SCHEMA,
        "analysis_authoritative": True,
        "detector_calibrated": False,
        "result_kind": "analytic_solution_within_assumptions",
        "time_convention": "Re(E * exp(-i * omega * t))",
        "phase_convention": "+2 * pi * delta_opl_m / wavelength_m",
        "phase_reference": "carrier modal amplitude sqrt(carrier_power_w) at phase 0 rad",
        "units": {
            "wavelength": "m",
            "displacement": "m",
            "common_opl": "m",
            "power": "W",
            "phase": "rad",
            "amplitude": "sqrt(W)",
            "sensitivity_power": "W/m",
            "sensitivity_fractional": "1/m",
            "mode_overlap": "dimensionless complex (|eta| <= 1)",
        },
        "assumptions": [
            "Single monochromatic carrier and stationary uniform refractive index per path.",
            "Power-normalized readout mode; coherent sum before squaring.",
            "Constant mode overlap eta independent of small surface displacement x.",
            "No detector shot noise, radiation pressure, cavity feedback, or calibration transfer.",
        ],
        "limitations": [
            "Analytic phase-coupling reference only; does not propagate 3D fields or diffraction.",
            "Large motion (|delta_phi| >> 0.1 rad) introduces harmonic up-conversion absent in linear PSD.",
        ],
        "wavelength_m": lam,
        "carrier_power_w": p0,
        "returns": returns_out,
        "static_power_w": static_power_w,
        "power_w": power_w,
        "power_direct_phasor_w": power_direct_w,
        "delta_power_w": delta_power_w,
        "static_power_ratio": None if p0 == 0.0 else static_power_w / p0,
        "power_ratio": None if p0 == 0.0 else power_w / p0,
        "fractional_power_change": None if p0 == 0.0 else delta_power_w / p0,
        "linear_delta_power_w": linear_delta_w,
        "linear_fractional_change": None if p0 == 0.0 else linear_delta_w / p0,
        "nonlinearity_residual_w": nonlin_res_w,
        "nonlinearity_fractional_residual": None if p0 == 0.0 else nonlin_res_w / p0,
        "linear_sensitivity_w_per_m": sens_w_per_m,
        "linear_sensitivity_per_m": sens_per_m,
        "bounds": {
            "incoherent_power_w": incoherent_power_w,
            "coherent_min_power_w": coherent_min_power_w,
            "coherent_max_power_w": coherent_max_power_w,
            "carrier_beat_peak_fractional": carrier_beat_peak_frac,
            "random_phase_rms_fractional": random_phase_rms_frac,
            "random_phase_rms_sensitivity_per_m": random_phase_rms_sens,
        },
        "diagnostics": notes,
    }


def evaluate_time_series(
    carrier_power_w: float,
    wavelength_m: float,
    returns: Sequence[ScatteredReturn],
    displacements_m: np.ndarray,
) -> dict[str, np.ndarray | float | bool | None]:
    """Vectorized exact and linearized readout trajectories for displacement history (T, K) in m."""
    p0 = _finite_real(carrier_power_w, "carrier_power_w", low=0.0)
    lam = _finite_real(wavelength_m, "wavelength_m", low=0.0, strict_low=True)
    disp = np.asarray(displacements_m, dtype=float)
    if disp.ndim == 1 and len(returns) == 1:
        disp = disp[:, None]
    if disp.ndim != 2 or disp.shape[1] != len(returns) or not np.all(np.isfinite(disp)):
        raise ValueError("displacements_m must be a finite array of shape (T, len(returns)).")
    _, _, ret_tuple, _ = _validate_inputs(p0, lam, returns, np.zeros(len(returns)))

    n_t, n_k = disp.shape
    a0 = math.sqrt(p0)
    amps = np.array([r.effective_amplitude_sqrt_w(p0) for r in ret_tuple], dtype=float)
    phi0 = np.array([r.effective_static_phase_rad(lam) for r in ret_tuple], dtype=float)
    gains = np.array([r.phase_gain_rad_per_m(lam) for r in ret_tuple], dtype=float)
    dphi = disp * gains[None, :]

    half_sin2 = np.sin(0.5 * dphi) ** 2
    sin_d = np.sin(dphi)
    a_static = amps * np.exp(1j * phi0)
    a_tot0 = complex(a0, 0.0) + np.sum(a_static)
    static_p = float(a_tot0.real * a_tot0.real + a_tot0.imag * a_tot0.imag)

    # Cancellation-free carrier-return and pairwise return-return beating.
    delta_p = np.sum(
        2.0 * a0 * amps[None, :] * (-2.0 * np.cos(phi0)[None, :] * half_sin2 - np.sin(phi0)[None, :] * sin_d),
        axis=1,
    )
    for i in range(n_k):
        for j in range(i + 1, n_k):
            alpha = phi0[j] - phi0[i]
            d_rel = dphi[:, j] - dphi[:, i]
            hs2 = np.sin(0.5 * d_rel) ** 2
            delta_p += 2.0 * amps[i] * amps[j] * (-2.0 * math.cos(alpha) * hs2 - math.sin(alpha) * np.sin(d_rel))

    sens_w = -2.0 * gains * np.imag(np.conj(a_tot0) * a_static)
    lin_dp = disp @ sens_w
    power = static_p + delta_p
    max_dphi = float(np.max(np.abs(dphi))) if dphi.size else 0.0
    return {
        "delta_phi_rad": dphi,
        "static_power_w": static_p,
        "power_w": power,
        "delta_power_w": delta_p,
        "fractional_power_change": None if p0 == 0.0 else delta_p / p0,
        "linear_delta_power_w": lin_dp,
        "linear_fractional_change": None if p0 == 0.0 else lin_dp / p0,
        "nonlinearity_residual_w": delta_p - lin_dp,
        "max_abs_delta_phi_rad": max_dphi,
        "small_signal_warning": max_dphi > _SMALL_SIGNAL_PHASE_WARN_RAD,
    }


def linearized_readout_asd(
    transfer_vector: np.ndarray,
    displacement_csd_m2_hz: np.ndarray,
    *,
    readout_transfer_per_m: np.ndarray | float | None = None,
    spectrum_convention: str = "one-sided",
) -> dict[str, Any]:
    """Propagate displacement cross-spectral density through Syy = H S H^dagger.

    Parameters
    ----------
    transfer_vector : array_like, shape (K,) or (F, K)
        Linearized readout response H (for example d(Delta_P / P_0) / dx in 1/m, or W/m).
    displacement_csd_m2_hz : array_like, shape (K, K) or (F, K, K)
        Hermitian positive-semidefinite displacement cross-spectral density matrix S in m^2/Hz.
    readout_transfer_per_m : array_like or float, optional
        Calibrated interferometer readout-per-meter transfer magnitude used to convert readout
        ASD to equivalent displacement ASD (m/sqrt(Hz)). Singular (zero) entries map to None.
    spectrum_convention : str
        Explicitly declared convention, e.g. ``"one-sided"`` or ``"two-sided"``.
    """
    if spectrum_convention not in ("one-sided", "two-sided"):
        raise ValueError("spectrum_convention must be 'one-sided' or 'two-sided'.")
    h_arr = np.asarray(transfer_vector, dtype=np.complex128)
    s_arr = np.asarray(displacement_csd_m2_hz, dtype=np.complex128)
    if h_arr.ndim == 1:
        h_arr = h_arr[None, :]
    if s_arr.ndim == 2:
        s_arr = s_arr[None, :, :]
    if h_arr.ndim != 2 or s_arr.ndim != 3:
        raise ValueError("Expected transfer_vector (K,) or (F, K) and displacement_csd (K, K) or (F, K, K).")
    n_f, n_k = h_arr.shape
    if s_arr.shape != (n_f, n_k, n_k):
        raise ValueError(f"Expected displacement_csd shape {(n_f, n_k, n_k)}, got {s_arr.shape}.")
    if not (np.all(np.isfinite(h_arr)) and np.all(np.isfinite(s_arr))):
        raise ValueError("transfer_vector and displacement_csd must be finite.")

    # Validate Hermitian symmetry within numerical tolerance.
    herm_err = float(np.max(np.abs(s_arr - np.swapaxes(np.conj(s_arr), 1, 2)))) if n_k else 0.0
    s_scale = float(np.max(np.abs(s_arr))) if s_arr.size else 0.0
    if s_scale > 0.0 and herm_err > 1e-10 * s_scale:
        raise ValueError("displacement_csd_m2_hz must be Hermitian.")
    if n_k:
        s_herm = 0.5 * (s_arr + np.swapaxes(np.conj(s_arr), 1, 2))
        eigvals = np.linalg.eigvalsh(s_herm)
        psd_tol = 1e-12 * s_scale
        if np.any(eigvals < -psd_tol):
            raise ValueError("displacement_csd_m2_hz must be positive semidefinite.")

    syy_c = np.einsum("fi,fij,fj->f", h_arr, s_arr, np.conj(h_arr))
    syy = np.real(syy_c)
    neg_tol = 1e-12 * max(float(np.max(np.abs(syy))) if syy.size else 0.0, 1e-30)
    if np.any(syy < -neg_tol):
        raise ValueError("displacement_csd_m2_hz yielded negative readout PSD (not positive semidefinite).")
    syy = np.maximum(0.0, syy)
    asd = np.sqrt(syy)

    eq_disp: list[float | None] | None = None
    singular_count = 0
    if readout_transfer_per_m is not None:
        t_arr = np.broadcast_to(np.asarray(readout_transfer_per_m, dtype=np.complex128), (n_f,))
        if not np.all(np.isfinite(t_arr)):
            raise ValueError("readout_transfer_per_m must be finite.")
        eq_disp = []
        for val, tf in zip(asd, t_arr):
            mag = abs(tf)
            if mag == 0.0:
                eq_disp.append(None)
                singular_count += 1
            else:
                eq_disp.append(float(val / mag))

    return {
        "schema": COHERENT_SCHEMA,
        "spectrum_convention": spectrum_convention,
        "detector_calibrated": readout_transfer_per_m is not None,
        "readout_psd": syy.tolist(),
        "readout_asd": asd.tolist(),
        "equivalent_displacement_asd_m_rt_hz": eq_disp,
        "singular_transfer_count": singular_count,
    }
