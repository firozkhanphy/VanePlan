# Coherent scattered-return phase coupling (V5 reference)

[`optical_trace/coherent.py`](../optical_trace/coherent.py) is a standalone headless Python reference retained for deferred Milestone M4 and Validation Gate V5 ([`VALIDATION.md`](../VALIDATION.md#first-coherent-benchmark)). It models a monochromatic carrier interfering with one or more weak coherent scattered-return components whose phase shifts under surface displacement, without modifying the radiometric ray tracer.

Coupling is supplied by the caller. The [baffle design objective](../ARCHITECTURE.md#spatial-overlap-power) uses radiometric power and requires no evaluation of this model.

## Conventions and units

Aligned with [`ARCHITECTURE.md`](../ARCHITECTURE.md#fields-phase-and-noise):

- **Time convention:** `Re(E exp(-i * omega * t))`
- **Propagation phase:** `+2 * pi * delta_opl_m / wavelength_m`, where `delta_opl_m = optical_path_multiplier * refractive_index * displacement_m` (default `optical_path_multiplier = 2.0`, `refractive_index = 1.0` gives `Delta_phi = 4 * pi * x / lambda_0` for a normal-incidence retro-return in vacuum). `optical_path_multiplier` is signed: positive values lengthen OPL with `+x`, negative values reverse the displacement sign convention, and `0.0` marks a stationary surface insensitive to `x`.
- **Phase reference:** carrier modal coefficient `a_0 = sqrt(carrier_power_w)` in `sqrt(W)` at phase `0 rad`.
- **Units:** strictly SI on all APIs and JSON fields (`wavelength_m`, `displacement_m`, `common_opl_m` in m; power in W; phase in rad; sensitivity in `W/m` or `1/m`; PSD in `m^2/Hz`; ASD in `m/sqrt(Hz)`). Convert legacy mm/nm/pm values explicitly at call boundaries.

## Equations

For carrier amplitude `a_0 = sqrt(P_0)` and returns `k = 1..K` with coupled modal amplitude `c_k = |eta_k| * sqrt(P_k)` (or `|eta_k| * epsilon_k * a_0`, requiring `|eta_k| <= 1`), effective static phase `phi_{0,k}^eff = phi_{0,k} + phi_{common,k} + arg(eta_k)`, phase gain `g_k = 2 * pi * m_k * n_k / lambda_0`, and motion phase `Delta_phi_k = g_k * x_k`:

```text
a_{k,0}     = c_k * exp(i * phi_{0,k}^eff)
A_tot(x)    = a_0 + sum_k a_{k,0} * exp(i * Delta_phi_k)
Delta_P(x)  = sum_k 2 * a_0 * c_k * cos_diff(phi_{0,k}^eff, Delta_phi_k)
            + sum_{j<k} 2 * c_j * c_k * cos_diff(phi_{0,k}^eff - phi_{0,j}^eff, Delta_phi_k - Delta_phi_j)
```

where `cos_diff(alpha, delta) = -2 * cos(alpha) * sin^2(delta / 2) - sin(alpha) * sin(delta)` avoids subtracting nearly equal totals even at picometer motion. Static `common_opl_m` is reduced modulo `wavelength_m` separately in 60-digit `Decimal` arithmetic before adding unwrapped motion phase.

- **Exact small-signal sensitivity:** `dP / dx_k|_{x=0} = -2 * g_k * Im(A_{tot,0}^* * a_{k,0})`, divided by `P_0` for fractional `1/m` (`null` when `P_0 == 0`).
- **Bounds:** incoherent power `P_0 + sum_k c_k^2`, coherent envelope `[max(0, m_max - sum_{j != j_max} m_j)^2, (a_0 + sum_k c_k)^2]` across `{m_j} = {a_0, c_1, ..., c_K}`, peak carrier beat `2 * sum_k c_k / a_0`, and independent uniform-static-phase RMS fluctuation `sqrt(2 * sum_k eps_k^2)`.
- **Linearized multi-mover spectrum:** `S_yy = H S_xx H^dagger` (`linearized_readout_asd`), checking Hermitian symmetry and full positive semidefiniteness of `0.5 * (S + S^dagger)` relative to matrix scale, and returning `null` for equivalent displacement ASD at singular transfer frequencies.

## Usage

```python
import math
from optical_trace.coherent import (
    DEFAULT_WAVELENGTH_M,
    ScatteredReturn,
    evaluate_coherent_return,
    linearized_readout_asd,
)

ret = ScatteredReturn("R1", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi)
res = evaluate_coherent_return(1.0, DEFAULT_WAVELENGTH_M, (ret,), (1e-12,))
print(res["fractional_power_change"], res["linear_sensitivity_per_m"][0])

noise = linearized_readout_asd(
    res["linear_sensitivity_per_m"], [[1e-24]], readout_transfer_per_m=1.0
)
print(noise["readout_asd"][0])
```

Results serialize cleanly to JSON under schema `vaneplan.coherent-return/1` (`analysis_authoritative: true`, `detector_calibrated: false`, `result_kind: "analytic_solution_within_assumptions"`).

## V5 verification results

Environment: Linux x86-64 · Python 3.12.16 · NumPy 2.6.0.

**Quadrature benchmark** (`P_0 = 1 W`, `eps = 1e-6`, `lambda_0 = 1064 nm`, `phi_0 = pi/2`, `x = 1 pm`, `m = 2`, `n = 1`):

| Quantity | Value | Reference / residual |
| --- | ---: | ---: |
| `delta_phi_rad` | `1.1810498697705988e-05` | `1.18104987e-5 rad` |
| Exact `delta_P / P_0` | `-2.3620997394862833e-11` | `rel_err = 2.175e-10` vs `-2.36209974e-11` (target `<= 1e-5`) |
| Linear `delta_P / P_0` | `-2.3620997395411977e-11` | `rel_err = 1.942e-10` |
| Nonlinearity residual | `5.491445e-22` | exact cubic term `2 * eps * dphi^3 / 6` |
| Sensitivity `d(dP/P_0)/dx` | `-23.620997395411976 1/m` | `-8 * pi * eps / lambda_0` |

**Nonlinearity sweep at `phi_0 = pi/4`** (`eps = 1e-6`, `lambda_0 = 1064 nm`, analytic `C_2 = -eps * cos(pi/4) = -7.071068e-07`):

| `x` (m) | `delta_phi` (rad) | Exact `dP/P_0` | Linear `dP/P_0` | Residual | `res / dphi^2` |
| ---: | ---: | ---: | ---: | ---: | ---: |
| `1e-12` | `1.181e-05` | `-1.670267e-11` | `-1.670257e-11` | `-9.8632e-17` | `-7.071040e-07` |
| `1e-10` | `1.181e-03` | `-1.671243e-09` | `-1.670257e-09` | `-9.8594e-13` | `-7.068283e-07` |
| `1e-09` | `1.181e-02` | `-1.680081e-08` | `-1.670257e-08` | `-9.8243e-11` | `-7.043148e-07` |
| `1e-08` | `1.181e-01` | `-1.764895e-07` | `-1.670257e-07` | `-9.4638e-09` | `-6.784670e-07` |
| `1e-07` | `1.181e+00` | `-2.185033e-06` | `-1.670257e-06` | `-5.1478e-07` | `-3.690472e-07` |

[`test_coherent_return.py`](../test_coherent_return.py) also verifies `phi_0 = 0` quadratic response, `lambda_0 / 2` fringe periodicity, `2^20 * lambda_0` exact common-path invariance (plus the binary64 representation limit at `1e6 * lambda_0`), complex mode overlap, non-default path multiplier and refractive index, constructive/destructive multi-return interference, zero-carrier dark-port beating, two correlated/anti-correlated movers in `S_yy = H S H^dagger`, singular transfer handling, zero-amplitude/overlap handling, and strict input validation.

## Assumptions and limitations

- Monochromatic scalar readout mode with constant overlap `eta` independent of displacement `x`; does not propagate 3D fields, edge diffraction, or polarization evolution.
- No detector shot noise, radiation pressure, cavity feedback, or calibrated instrument transfer (`detector_calibrated: false` unless an explicit transfer is passed to `linearized_readout_asd`).
- Large motion (`|delta_phi| > 0.1 rad`) triggers a small-signal warning because harmonic frequency mixing is absent from the linearized spectrum.
- Radiometric ray weights from `optical_trace.trace()` must never be converted to coherent amplitudes via `sqrt(power)` without phase, plane, polarization, and mode-overlap information.
- Standalone reference only; not integrated into `optical_trace.__init__`, `transport.py`, or the desktop workbench in this PR.
