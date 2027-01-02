"""Falsifiable V5 verification tests for coherent scattered-return phase coupling."""

from __future__ import annotations

import cmath
import json
import math
import unittest

import numpy as np

from optical_trace.coherent import (
    COHERENT_SCHEMA,
    DEFAULT_WAVELENGTH_M,
    ScatteredReturn,
    evaluate_coherent_return,
    evaluate_time_series,
    linearized_readout_asd,
)


class CoherentReturnV5(unittest.TestCase):
    def test_v5_quadrature_benchmark_and_independent_sine_form(self):
        # VALIDATION.md V5 benchmark:
        # P_0 = 1 W, eps = 1e-6, lambda_0 = 1064 nm, phi_0 = pi/2, x = 1 pm, normal retro (2x).
        ret = ScatteredReturn("R1", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi)
        res = evaluate_coherent_return(
            carrier_power_w=1.0,
            wavelength_m=DEFAULT_WAVELENGTH_M,
            returns=(ret,),
            displacements_m=(1e-12,),
        )

        # Independent analytic derivation (no subtraction of nearly equal totals).
        expected_dphi = 4.0 * math.pi * 1e-12 / 1064e-9
        expected_exact = -2.0 * 1e-6 * math.sin(expected_dphi)
        expected_linear = -2.0 * 1e-6 * expected_dphi

        self.assertEqual(res["schema"], COHERENT_SCHEMA)
        self.assertTrue(res["analysis_authoritative"])
        self.assertFalse(res["detector_calibrated"])
        self.assertEqual(res["result_kind"], "analytic_solution_within_assumptions")
        self.assertEqual(res["time_convention"], "Re(E * exp(-i * omega * t))")
        self.assertEqual(res["phase_convention"], "+2 * pi * delta_opl_m / wavelength_m")

        r0 = res["returns"][0]
        self.assertAlmostEqual(r0["delta_phi_rad"], expected_dphi, delta=1e-18)
        self.assertAlmostEqual(expected_dphi, 1.18104987e-5, delta=1e-13)
        self.assertAlmostEqual(res["fractional_power_change"], expected_exact, delta=1e-22)
        self.assertAlmostEqual(res["linear_fractional_change"], expected_linear, delta=1e-22)
        # V5 target: relative error <= 1e-5 against -2.36209974e-11 (actual agreement ~ 1e-9).
        ref_v5 = -2.36209974e-11
        rel_err_exact = abs(res["fractional_power_change"] - ref_v5) / abs(ref_v5)
        rel_err_lin = abs(res["linear_fractional_change"] - ref_v5) / abs(ref_v5)
        self.assertLessEqual(rel_err_exact, 1e-8)
        self.assertLessEqual(rel_err_lin, 1e-8)

        # Verify derivative agrees with exact response to O((delta_phi)^3) at quadrature.
        sens_expected = -8.0 * math.pi * 1e-6 / 1064e-9
        self.assertAlmostEqual(res["linear_sensitivity_per_m"][0], sens_expected, delta=1e-12)
        expected_cubic = 2.0 * 1e-6 * (expected_dphi**3) / 6.0
        self.assertAlmostEqual(
            res["nonlinearity_fractional_residual"], expected_cubic, delta=1e-24
        )
        # Strict JSON safety (no NaN or Inf).
        self.assertEqual(json.loads(json.dumps(res, allow_nan=False)), res)

    def test_dark_bright_fringe_nonlinearity_scaling_and_periodicity(self):
        # At phi_0 = 0 (bright fringe for positive carrier interference), linear term vanishes
        # and exact response is purely quadratic: -4 * eps * sin^2(delta_phi / 2) ~ -eps * dphi^2.
        eps = 1e-6
        lam = DEFAULT_WAVELENGTH_M
        ret_0 = ScatteredReturn("R0", amplitude_ratio=eps, static_phase_rad=0.0)
        res_0 = evaluate_coherent_return(1.0, lam, (ret_0,), (1e-12,))
        dphi = 4.0 * math.pi * 1e-12 / lam
        self.assertAlmostEqual(res_0["linear_sensitivity_per_m"][0], 0.0, delta=1e-22)
        self.assertAlmostEqual(res_0["linear_fractional_change"], 0.0, delta=1e-30)
        expected_quad = -4.0 * eps * (math.sin(0.5 * dphi) ** 2)
        self.assertAlmostEqual(res_0["fractional_power_change"], expected_quad, delta=1e-26)
        self.assertAlmostEqual(
            res_0["fractional_power_change"] / (-eps * dphi * dphi), 1.0, delta=1e-9
        )

        # At generic operating phase phi_0 = pi/4, nonlinearity residual scales as O((delta_phi)^2)
        # from 1 pm to 10 nm, and grows significantly by 100 nm (delta_phi ~ 1.18 rad).
        ret_g = ScatteredReturn("Rg", amplitude_ratio=eps, static_phase_rad=0.25 * math.pi)
        xs = np.array([1e-12, 1e-11, 1e-10, 1e-9, 1e-8, 1e-7])
        ts = evaluate_time_series(1.0, lam, (ret_g,), xs)
        res_frac = np.abs(ts["nonlinearity_residual_w"])
        dphis = np.abs(ts["delta_phi_rad"][:, 0])
        # Second-order ratio |residual| / dphi^2 matches eps * cos(pi/4) + O(dphi) in small-signal regime.
        expected_c2 = eps * math.cos(0.25 * math.pi)
        for i in range(3):  # 1 pm, 10 pm, 100 pm (dphi <= 1.2e-3 rad)
            self.assertAlmostEqual(res_frac[i] / (dphis[i] ** 2), expected_c2, delta=1e-3 * expected_c2)
        # At 1 nm (dphi ~ 1.18e-2 rad), the next O(dphi^3) term shifts the ratio by ~0.4%.
        self.assertAlmostEqual(res_frac[3] / (dphis[3] ** 2), expected_c2, delta=1e-2 * expected_c2)
        # At 100 nm, delta_phi > 0.1 rad triggers small_signal_warning.
        self.assertTrue(ts["small_signal_warning"])
        self.assertGreater(res_frac[-1] / abs(ts["linear_delta_power_w"][-1]), 0.3)
        # At exact quadrature phi_0 = pi/2, residual scales as O((delta_phi)^3).
        ret_q = ScatteredReturn("Rq", amplitude_ratio=eps, static_phase_rad=0.5 * math.pi)
        ts_q = evaluate_time_series(1.0, lam, (ret_q,), np.array([1e-12, 1e-11, 1e-10]))
        ratio_q = abs(ts_q["nonlinearity_residual_w"][2] / ts_q["nonlinearity_residual_w"][1])
        self.assertAlmostEqual(ratio_q, 1000.0, delta=1.0)

        # Full fringe periodicity at x = lambda_0 / 2 (and sign flip at lambda_0 / 4).
        res_half = evaluate_coherent_return(1.0, lam, (ret_0,), (0.5 * lam,))
        self.assertAlmostEqual(res_half["fractional_power_change"], 0.0, delta=1e-20)
        res_quarter = evaluate_coherent_return(1.0, lam, (ret_0,), (0.25 * lam,))
        self.assertAlmostEqual(res_quarter["fractional_power_change"], -4.0 * eps, delta=1e-18)

    def test_common_path_invariance_multiplier_and_mode_overlap(self):
        # Exact power-of-two wavelength offset (2^20 * lambda_0 ~ 1.116 m) has zero mantissa
        # rounding in binary64, so phase and 1 pm motion response are invariant to machine precision.
        lam = DEFAULT_WAVELENGTH_M
        ret_ref = ScatteredReturn("R", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi)
        ret_opl = ScatteredReturn(
            "R", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi, common_opl_m=(2**20) * lam
        )
        r_ref = evaluate_coherent_return(1.0, lam, (ret_ref,), (1e-12,))
        r_opl = evaluate_coherent_return(1.0, lam, (ret_opl,), (1e-12,))
        self.assertAlmostEqual(
            r_opl["returns"][0]["effective_static_phase_rad"],
            r_ref["returns"][0]["effective_static_phase_rad"],
            delta=1e-15,
        )
        self.assertAlmostEqual(
            r_opl["fractional_power_change"], r_ref["fractional_power_change"], delta=1e-22
        )
        # Non-power-of-two 1e6 * lam binary64 representation differs by ~0.28 nrad, still exact for motion.
        ret_dec = ScatteredReturn(
            "R", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi, common_opl_m=1_000_000 * lam
        )
        r_dec = evaluate_coherent_return(1.0, lam, (ret_dec,), (1e-12,))
        self.assertAlmostEqual(
            r_dec["returns"][0]["effective_static_phase_rad"],
            r_ref["returns"][0]["effective_static_phase_rad"],
            delta=1e-9,
        )
        self.assertAlmostEqual(
            r_dec["fractional_power_change"], r_ref["fractional_power_change"], delta=1e-19
        )

        # Complex mode overlap eta = 0.5 * exp(i * pi/2) halves amplitude and rotates static phase by pi/2.
        ret_eta = ScatteredReturn(
            "Eta",
            power_w=1e-12,
            mode_overlap=0.5 * cmath.rect(1.0, 0.5 * math.pi),
            static_phase_rad=0.0,
        )
        r_eta = evaluate_coherent_return(1.0, lam, (ret_eta,), (1e-12,))
        # Coupled amplitude ratio is 0.5 * sqrt(1e-12 / 1.0) = 0.5e-6 at effective phase pi/2.
        self.assertAlmostEqual(r_eta["returns"][0]["coupled_amplitude_ratio"], 0.5e-6, delta=1e-20)
        self.assertAlmostEqual(
            r_eta["returns"][0]["effective_static_phase_rad"], 0.5 * math.pi, delta=1e-15
        )
        self.assertAlmostEqual(
            r_eta["fractional_power_change"], 0.5 * r_ref["fractional_power_change"], delta=1e-22
        )

        # Non-default optical_path_multiplier and refractive_index (single-pass n=1.5).
        ret_m = ScatteredReturn(
            "Slab",
            amplitude_ratio=1e-6,
            static_phase_rad=0.5 * math.pi,
            optical_path_multiplier=1.0,
            refractive_index=1.5,
        )
        r_m = evaluate_coherent_return(1.0, lam, (ret_m,), (1e-12,))
        self.assertAlmostEqual(
            r_m["linear_fractional_change"], 0.75 * r_ref["linear_fractional_change"], delta=1e-25
        )
        dphi_ref = 4.0 * math.pi * 1e-12 / lam
        self.assertAlmostEqual(
            r_m["fractional_power_change"], -2.0 * 1e-6 * math.sin(0.75 * dphi_ref), delta=1e-22
        )

    def test_multi_return_coherent_vs_incoherent_bounds_and_psd(self):
        lam = DEFAULT_WAVELENGTH_M
        # Two returns of equal amplitude ratio eps=1e-6:
        r1 = ScatteredReturn("A", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi)
        r2 = ScatteredReturn("B", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi)
        r2_opp = ScatteredReturn("B", amplitude_ratio=1e-6, static_phase_rad=-0.5 * math.pi)

        same = evaluate_coherent_return(1.0, lam, (r1, r2), (1e-12, 1e-12))
        opp = evaluate_coherent_return(1.0, lam, (r1, r2_opp), (1e-12, 1e-12))

        # Constructive pair doubles sensitivity; anti-phase pair cancels carrier-beat sensitivity.
        single = evaluate_coherent_return(1.0, lam, (r1,), (1e-12,))
        self.assertAlmostEqual(
            same["linear_fractional_change"], 2.0 * single["linear_fractional_change"], delta=1e-16
        )
        self.assertAlmostEqual(opp["linear_fractional_change"], 0.0, delta=1e-22)
        self.assertAlmostEqual(same["bounds"]["incoherent_power_w"], 1.0 + 2e-12, delta=1e-22)
        self.assertAlmostEqual(same["bounds"]["coherent_max_power_w"], (1.0 + 2e-6) ** 2, delta=1e-15)
        self.assertAlmostEqual(same["bounds"]["coherent_min_power_w"], (1.0 - 2e-6) ** 2, delta=1e-15)
        self.assertAlmostEqual(same["bounds"]["carrier_beat_peak_fractional"], 4e-6, delta=1e-20)
        self.assertAlmostEqual(
            same["bounds"]["random_phase_rms_fractional"], math.sqrt(2.0 * 2e-12), delta=1e-20
        )

        # Verify return-return beat sensitivity is exact when carrier_power_w == 0 (dark port).
        rp1 = ScatteredReturn("P1", power_w=1e-6, static_phase_rad=0.0)
        rp2 = ScatteredReturn("P2", power_w=1e-6, static_phase_rad=0.5 * math.pi)
        dark = evaluate_coherent_return(0.0, lam, (rp1, rp2), (0.0, 1e-12))
        self.assertIsNone(dark["fractional_power_change"])
        self.assertIsNone(dark["linear_fractional_change"])
        self.assertEqual(dark["linear_sensitivity_per_m"], [None, None])
        self.assertIsNone(dark["bounds"]["random_phase_rms_fractional"])
        dphi = 4.0 * math.pi * 1e-12 / lam
        expected_dp = -2.0 * 1e-6 * math.sin(dphi)
        self.assertAlmostEqual(dark["delta_power_w"], expected_dp, delta=1e-22)
        self.assertEqual(json.loads(json.dumps(dark, allow_nan=False)), dark)

        # Two correlated movers propagated via Syy = H S H^dagger.
        h = np.array(same["linear_sensitivity_per_m"], dtype=float)  # equal sensitivities
        s_uncorr = np.diag([1e-24, 1e-24])
        s_corr = np.array([[1e-24, 1e-24], [1e-24, 1e-24]])
        s_anticorr = np.array([[1e-24, -1e-24], [-1e-24, 1e-24]])
        asd_u = linearized_readout_asd(h, s_uncorr, readout_transfer_per_m=1.0)["readout_asd"][0]
        asd_c = linearized_readout_asd(h, s_corr, readout_transfer_per_m=2.0)
        asd_a = linearized_readout_asd(h, s_anticorr)["readout_asd"][0]
        np.testing.assert_allclose(asd_c["readout_asd"][0], math.sqrt(2.0) * asd_u, rtol=1e-12, atol=0.0)
        np.testing.assert_allclose(
            asd_c["equivalent_displacement_asd_m_rt_hz"][0],
            asd_c["readout_asd"][0] / 2.0,
            rtol=1e-12,
            atol=0.0,
        )
        self.assertAlmostEqual(asd_a, 0.0, delta=1e-30)

        # Singular transfer frequency yields None rather than Inf/NaN.
        sing = linearized_readout_asd(np.vstack([h, h]), np.stack([s_corr, s_corr]), readout_transfer_per_m=[2.0, 0.0])
        self.assertEqual(sing["singular_transfer_count"], 1)
        self.assertIsNotNone(sing["equivalent_displacement_asd_m_rt_hz"][0])
        self.assertIsNone(sing["equivalent_displacement_asd_m_rt_hz"][1])

    def test_edge_cases_and_input_validation(self):
        # Zero amplitude / zero overlap stays numerically clean.
        z_ret = ScatteredReturn("Z", power_w=1e-9, mode_overlap=0.0)
        rz = evaluate_coherent_return(1.0, DEFAULT_WAVELENGTH_M, (z_ret,), (1e-9,))
        self.assertEqual(rz["fractional_power_change"], 0.0)
        self.assertEqual(rz["linear_sensitivity_per_m"], [0.0])
        self.assertIn("zero effective coupled amplitude", " ".join(rz["diagnostics"]))

        # Empty return list.
        re = evaluate_coherent_return(1.0, DEFAULT_WAVELENGTH_M, ())
        self.assertEqual(re["power_w"], 1.0)
        self.assertEqual(re["delta_power_w"], 0.0)
        self.assertIn("No scattered return", " ".join(re["diagnostics"]))

        # Strong-return polygon-inequality minimum: c_k > a0 + sum(other_amps) gives nonzero floor.
        lam = DEFAULT_WAVELENGTH_M
        strong = ScatteredReturn("Strong", amplitude_ratio=3.0, static_phase_rad=0.0)
        weak = ScatteredReturn("Weak", amplitude_ratio=0.5, static_phase_rad=0.0)
        res_strong = evaluate_coherent_return(1.0, lam, (strong, weak), (0.0, 0.0))
        self.assertAlmostEqual(
            res_strong["bounds"]["coherent_min_power_w"], (3.0 - (1.0 + 0.5)) ** 2, delta=1e-15
        )
        # Triangle-closed amplitudes can still cancel completely to zero.
        tri_a = ScatteredReturn("T1", amplitude_ratio=0.7, static_phase_rad=0.0)
        tri_b = ScatteredReturn("T2", amplitude_ratio=0.6, static_phase_rad=0.0)
        res_tri = evaluate_coherent_return(1.0, lam, (tri_a, tri_b), (0.0, 0.0))
        self.assertEqual(res_tri["bounds"]["coherent_min_power_w"], 0.0)

        # Signed and zero optical_path_multiplier contract: negative reverses sign, zero is stationary.
        ret_pos = ScatteredReturn("Pos", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi, optical_path_multiplier=2.0)
        ret_neg = ScatteredReturn("Neg", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi, optical_path_multiplier=-2.0)
        ret_zero = ScatteredReturn("Zero", amplitude_ratio=1e-6, static_phase_rad=0.5 * math.pi, optical_path_multiplier=0.0)
        r_pos = evaluate_coherent_return(1.0, lam, (ret_pos,), (1e-12,))
        r_neg = evaluate_coherent_return(1.0, lam, (ret_neg,), (1e-12,))
        r_zero = evaluate_coherent_return(1.0, lam, (ret_zero,), (1e-12,))
        self.assertAlmostEqual(
            r_neg["fractional_power_change"], -r_pos["fractional_power_change"], delta=1e-22
        )
        self.assertAlmostEqual(
            r_neg["linear_sensitivity_per_m"][0], -r_pos["linear_sensitivity_per_m"][0], delta=1e-12
        )
        self.assertEqual(r_zero["fractional_power_change"], 0.0)
        self.assertEqual(r_zero["linear_sensitivity_per_m"], [0.0])

        # Invalid inputs must fail loudly.
        for bad in (
            lambda: ScatteredReturn("Bad"),
            lambda: ScatteredReturn("Bad", amplitude_ratio=1e-6, power_w=1e-12),
            lambda: ScatteredReturn("Bad", amplitude_ratio=-1e-6),
            lambda: ScatteredReturn("Bad", power_w=-1e-12),
            lambda: ScatteredReturn("Bad", amplitude_ratio=1e-6, mode_overlap=1.01),
            lambda: ScatteredReturn("Bad", amplitude_ratio=1e-6, mode_overlap=complex(0.8, 0.8)),
            lambda: ScatteredReturn("Bad", amplitude_ratio=1e-6, refractive_index=0.0),
            lambda: ScatteredReturn(" ", amplitude_ratio=1e-6),
            lambda: evaluate_coherent_return(1.0, 0.0, (z_ret,)),
            lambda: evaluate_coherent_return(1.0, -1064e-9, (z_ret,)),
            lambda: evaluate_coherent_return(0.0, DEFAULT_WAVELENGTH_M, (ScatteredReturn("A", amplitude_ratio=1e-6),)),
            lambda: evaluate_coherent_return(1.0, DEFAULT_WAVELENGTH_M, (z_ret, z_ret)),
            lambda: evaluate_coherent_return(1.0, DEFAULT_WAVELENGTH_M, (z_ret,), (1e-12, 2e-12)),
            lambda: linearized_readout_asd([1.0, 1.0], [[1e-30, 1e-31], [0.0, 1e-30]]),
            lambda: linearized_readout_asd([1.0], [[-1.0]]),
            # Indefinite Hermitian S whose projection H S H^dagger = 3e-24 > 0 must still be rejected.
            lambda: linearized_readout_asd([2.0, 1.0], [[1e-24, 0.0], [0.0, -1e-24]]),
            lambda: linearized_readout_asd([1.0], [[1.0]], spectrum_convention="bad"),
        ):
            with self.assertRaises(ValueError):
                bad()


if __name__ == "__main__":
    unittest.main()
