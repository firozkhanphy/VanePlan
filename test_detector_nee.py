"""Analytical, occlusion, decorrelation, and invariance tests for detector-directed NEE."""

from __future__ import annotations

import json
import math
import unittest
from dataclasses import replace

import numpy as np

import bench
from baffle_profile import AxisymmetricProfile, ProfileBaffle
from optical_reference import gaussian_d2
from optical_trace import (
    ESTIMATOR_SCHEMA,
    Absorber,
    Detector,
    DetectorEstimatorSettings,
    Face,
    Frame,
    Laser,
    Mirror,
    Scene,
    Settings,
    compare_estimators,
    estimate_direct_scatter,
    trace,
)
from optical_trace.example import experiment
from optical_trace.nee import _sample_detector_disk


def _axial(x: float, normal: float = -1.0, y: float = 0.0, z: float = 0.0) -> Frame:
    return Frame((x, y, z), (normal, 0.0, 0.0), (0.0, 1.0, 0.0))


class DetectorNeeValidation(unittest.TestCase):
    def test_settings_validation_and_decorrelation(self):
        for bad in (
            lambda: DetectorEstimatorSettings(samples_per_hit=0),
            lambda: DetectorEstimatorSettings(samples_per_hit=3),
            lambda: DetectorEstimatorSettings(samples_per_hit=128),
            lambda: DetectorEstimatorSettings(samples_per_hit=True),
            lambda: DetectorEstimatorSettings(seed=-1),
        ):
            with self.assertRaises(ValueError):
                bad()
        with self.assertRaises(ValueError):
            estimate_direct_scatter(
                experiment(False),
                Settings(order=18, replicates=1),
                estimator=DetectorEstimatorSettings(samples_per_hit=8),
            )
        with self.assertRaises(TypeError):
            estimate_direct_scatter(experiment(False), Settings(order=4, replicates=1), estimator="bad")

        # Verify block permutation eliminates van der Corput MSB alignment with launch().
        from optical_trace.transport import launch

        base = experiment(False)
        ev, _ = launch(base.laser, Settings(order=10), 101)
        det = Detector("D", _axial(10.0), 10.0)
        pts = _sample_detector_disk(det, ev.samples, 10, 1, 202, 303)
        r_frac = np.hypot(pts[:, 1], pts[:, 2]) ** 2 / 100.0
        half_launch = (ev.points[:, 1] > 0.0).astype(float)
        half_det = (r_frac > 0.5).astype(float)
        corr = abs(float(np.corrcoef(half_launch, half_det)[0, 1]))
        self.assertLess(corr, 0.25)

    def test_point_and_gaussian_references_and_convergence(self):
        cyl_prof = AxisymmetricProfile.cylinder(20.0, 2.0, 4.0)
        cyl_baf = ProfileBaffle("Cyl", (75.0, 0.0, 25.0), cyl_prof, az=180.0, el=45.0)
        base = experiment(stop=False, pixels=16)
        thin_scene = experiment(stop=True, pixels=16)
        cyl_scene = Scene(base.laser, base.surfaces + (Absorber("B", cyl_baf),))

        # 1. Point-source (chief) analytical limits including finite-thickness cylinder rim.
        L = math.sqrt(5000.0)
        r_eff_cyl = 2.0 * L / (L / 2.0 + 2.0)
        pt_cases = (
            ("no_baffle", base, 1e-3 * 0.5 * 100.0 / 5100.0),
            ("thin_t0", thin_scene, 1e-3 * 0.5 * 16.0 / 5016.0),
            ("cyl_t4", cyl_scene, 1e-3 * 0.5 * r_eff_cyl**2 / (5000.0 + r_eff_cyl**2)),
        )
        for label, sc, ref in pt_cases:
            with self.subTest(point_case=label):
                r = estimate_direct_scatter(sc, Settings(order=12, replicates=8, seed=17, launch="chief"))
                d2 = r["detectors"]["D2"]
                self.assertEqual(r["estimator_schema"], ESTIMATOR_SCHEMA)
                self.assertFalse(r["counts_as_physical_ledger"])
                self.assertAlmostEqual(
                    d2["power_w"], ref, delta=max(5.0 * d2["standard_error_w"], 0.002 * ref)
                )
                self.assertAlmostEqual(float(np.sum(d2["pixel_w"])), d2["power_w"], places=15)
                area = np.asarray(d2["area_m2"])
                irr = np.asarray(d2["irradiance_w_m2"], dtype=float)
                self.assertAlmostEqual(float(np.nansum(irr * area)), d2["power_w"], places=15)
        # Also verify D1 scattered contribution under point illumination.
        d1_ref = 1e-3 * (1.0 / math.sqrt(2.0)) * 100.0 / 10100.0
        r_pt = estimate_direct_scatter(base, Settings(order=12, replicates=8, seed=17, launch="chief"))
        d1 = r_pt["detectors"]["D1"]
        self.assertAlmostEqual(d1["power_w"], d1_ref, delta=max(5.0 * d1["standard_error_w"], 1e-9))

        # 2. Extended Gaussian references (optical_reference.gaussian_d2 and coordinator ~1.4288 uW).
        g_none, g_thin = gaussian_d2(192, 32)
        g_cases = (
            ("no_baffle", base, g_none, 0.002),
            ("thin_t0", thin_scene, g_thin, 0.02),
            ("cyl_t4", cyl_scene, 1.4288e-6, 0.02),
        )
        for label, sc, ref, rel_tol in g_cases:
            with self.subTest(gaussian_case=label):
                res = compare_estimators(
                    sc,
                    Settings(order=12, replicates=8, seed=17, launch="gaussian"),
                    estimator=DetectorEstimatorSettings(samples_per_hit=1, seed=2027),
                )
                c = res["comparison"]["D2"]
                self.assertAlmostEqual(
                    c["nee_power_w"],
                    ref,
                    delta=max(5.0 * c["nee_standard_error_w"], rel_tol * ref),
                )
                self.assertLess(abs(c["paired_z_score"]), 3.5)
                self.assertGreater(c["variance_reduction_factor"], 10.0)
                self.assertGreater(c["fom_ratio_vs_forward"], 5.0)
                # Confirm spatial map consistency.
                d2 = res["nee"]["detectors"]["D2"]
                self.assertAlmostEqual(float(np.sum(d2["pixel_w"])), d2["power_w"], places=15)

        # 3. Verify standard error shrinks substantially from order=9 to order=14 on thin_t0 (no frozen bias).
        se_9 = estimate_direct_scatter(thin_scene, Settings(order=9, replicates=8, seed=17))["detectors"]["D2"]["standard_error_w"]
        se_14 = estimate_direct_scatter(thin_scene, Settings(order=14, replicates=8, seed=17))["detectors"]["D2"]["standard_error_w"]
        self.assertLess(se_14, 0.5 * se_9)

    def test_occlusion_modes_maps_and_weak_transmission(self):
        mirror = Mirror("M", _axial(10.0, -1.0), 5.0, front=Face(0.0, 1e-3))
        det = Detector("D", _axial(-10.0, 1.0), 5.0, pixels=8)
        laser = Laser("L", _axial(5.0, 1.0), power_w=1.0)
        chief = Settings(order=11, replicates=8, seed=17, launch="chief")

        # 1. Unobstructed exact coaxial point-to-disk formula.
        ref_full = 1e-3 * (5.0**2 / (20.0**2 + 5.0**2))
        r_full = estimate_direct_scatter(Scene(laser, (mirror, det)), chief)
        self.assertAlmostEqual(r_full["detectors"]["D"]["power_w"], ref_full, places=10)
        self.assertEqual(r_full["detectors"]["D"]["blocked_connections"], 0)

        # 2. Partially obscured half-plane detector (x=0, y >= 0 blocked -> exact 0.5 factor).
        half_stop = Absorber(
            "H",
            bench.Plate("Half", (0.0, 5.0, 0.0), az=0.0, outline="box", outer=(5.0, 10.0), opening="solid", thickness=1.0),
        )
        r_half = estimate_direct_scatter(Scene(laser, (mirror, det, half_stop)), chief)
        dh = r_half["detectors"]["D"]
        self.assertAlmostEqual(dh["power_w"], 0.5 * ref_full, delta=max(5.0 * dh["standard_error_w"], 1e-8))
        self.assertGreater(dh["blocked_connections"], 0)
        self.assertGreater(dh["visible_connections"], 0)
        # Detector frame has normal (+1, 0, 0), u (0, +1, 0) -> columns 4..7 are y > 0 (blocked).
        pix = np.asarray(dh["pixel_w"])
        self.assertEqual(float(pix[:, 4:].sum()), 0.0)
        self.assertAlmostEqual(float(pix[:, :4].sum()), dh["power_w"], places=15)

        # 3. Fully blocked detector by solid baffle -> zero power, SE=None, honest diagnostic.
        solid_stop = Absorber(
            "S",
            bench.Plate("Solid", (0.0, 0.0, 0.0), outline="ellipse", outer=(12.0, 12.0), opening="solid", thickness=2.0),
        )
        r_blk = estimate_direct_scatter(Scene(laser, (mirror, det, solid_stop)), chief)
        db = r_blk["detectors"]["D"]
        self.assertEqual(db["power_w"], 0.0)
        self.assertIsNone(db["standard_error_w"])
        self.assertEqual(db["visible_connections"], 0)
        self.assertEqual(db["blocked_connections"], db["in_hemisphere_connections"])
        self.assertIn("zero physical transmission", " ".join(r_blk["diagnostics"]))

        # 4. Back-facing detector -> zero in-hemisphere connections.
        det_back = replace(det, frame=_axial(-10.0, -1.0))
        r_back = estimate_direct_scatter(Scene(laser, (mirror, det_back)), chief)
        self.assertEqual(r_back["detectors"]["D"]["in_hemisphere_connections"], 0)
        self.assertEqual(r_back["detectors"]["D"]["power_w"], 0.0)

        # 5. Intervening black Mirror and intervening Detector (front- and back-facing) block shadow rays.
        blk_mirror = Mirror("BlkM", _axial(0.0, 1.0), 12.0, front=Face(0.0, 0.0), back=Face(0.0, 0.0))
        r_bm = estimate_direct_scatter(Scene(laser, (mirror, det, blk_mirror)), chief)
        self.assertEqual(r_bm["detectors"]["D"]["visible_connections"], 0)
        self.assertEqual(r_bm["detectors"]["D"]["power_w"], 0.0)

        mid_det = Detector("MidD", _axial(0.0, 1.0), 12.0, pixels=4)
        r_md = estimate_direct_scatter(Scene(laser, (mirror, det, mid_det)), chief)
        self.assertEqual(r_md["detectors"]["D"]["visible_connections"], 0)
        self.assertEqual(r_md["detectors"]["D"]["power_w"], 0.0)
        self.assertGreater(r_md["detectors"]["MidD"]["power_w"], 0.0)
        mid_det_back = Detector("MidD", _axial(0.0, -1.0), 12.0, pixels=4)
        r_mdb = estimate_direct_scatter(Scene(laser, (mirror, det, mid_det_back)), chief)
        self.assertEqual(r_mdb["detectors"]["D"]["visible_connections"], 0)
        self.assertEqual(r_mdb["detectors"]["MidD"]["power_w"], 0.0)

        # 6. Weak transmission (R = 0.2 mm at 500 mm): forward gets 0 hits, NEE hits exact value.
        d_weak = Detector("D", _axial(-490.0, 1.0), 0.2, pixels=4)
        ref_weak = 1e-3 * (0.2**2 / (500.0**2 + 0.2**2))
        cw = compare_estimators(Scene(laser, (mirror, d_weak)), Settings(order=11, replicates=4, seed=17, launch="chief"))
        self.assertEqual(cw["comparison"]["D"]["forward_hits"], 0)
        self.assertAlmostEqual(cw["comparison"]["D"]["nee_power_w"], ref_weak, places=15)

        # 7. Coincident intervening disk raises ValueError rather than guessing visibility.
        coinc = Mirror("Coinc", _axial(-10.0, 1.0), 10.0, front=Face(0.0, 0.0))
        with self.assertRaisesRegex(ValueError, "coincident"):
            estimate_direct_scatter(Scene(laser, (mirror, det, coinc)), Settings(order=3, replicates=1, launch="chief"))

    def test_multispecular_separation_reproducibility_and_equivalence(self):
        # Two-fold specular mirror before a diffuse mirror: L -> M1(spec) -> M2(diff) -> D.
        m1 = Mirror("M1", Frame((10.0, 0.0, 0.0), (-1.0, 1.0, 0.0), (1.0, 1.0, 0.0)), 4.0, front=Face(0.8, 0.0))
        m2 = Mirror("M2", Frame((10.0, 10.0, 0.0), (0.0, -1.0, 0.0), (1.0, 0.0, 0.0)), 4.0, front=Face(0.0, 0.5))
        d = Detector("D", Frame((10.0, 0.0, 0.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)), 2.0, pixels=4)
        # Separate M1 and D so shadow ray doesn't hit M1: put M2 at (10, 10, 0) and D at (20, 0, 0)
        d = Detector("D", Frame((20.0, 10.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 2.0, pixels=4)
        m2 = Mirror("M2", Frame((10.0, 10.0, 0.0), (1.0, -1.0, 0.0), (1.0, 1.0, 0.0)), 4.0, front=Face(0.0, 0.5))
        laser = Laser("L", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), power_w=1.0)
        sc = Scene(laser, (m1, m2, d))
        st = Settings(order=8, replicates=4, seed=17, max_specular=2, launch="chief")
        r = estimate_direct_scatter(sc, st, estimator=DetectorEstimatorSettings(samples_per_hit=4, seed=55))
        ref_d = 0.8 * 0.5 * (1.0 / math.sqrt(2.0)) * (2.0**2 / (10.0**2 + 2.0**2))
        dd = r["detectors"]["D"]
        self.assertAlmostEqual(dd["power_w"], ref_d, delta=max(5.0 * dd["standard_error_w"], 1e-6))
        self.assertIn("M2:front", dd["by_source_surface"])
        self.assertIn("specular-after-scatter", " ".join(r["diagnostics"]))
        self.assertAlmostEqual(r["source_scattered_power_w"]["power_w"], 0.4, places=14)

        # max_specular=0 stops L -> M1(spec) -> M2(diff) -> D.
        r0 = estimate_direct_scatter(sc, replace(st, max_specular=0))
        self.assertEqual(r0["detectors"]["D"]["power_w"], 0.0)
        self.assertEqual(r0["source_scattered_power_w"]["power_w"], 0.0)

        # Reproducibility, independent estimator seed, surface reorder invariance, and JSON safety.
        r_rep = estimate_direct_scatter(
            Scene(laser, (d, m2, m1)),
            st,
            estimator=DetectorEstimatorSettings(samples_per_hit=4, seed=55),
        )
        self.assertEqual(r, r_rep)
        self.assertEqual(json.loads(json.dumps(r, allow_nan=False)), r)
        r_other = estimate_direct_scatter(
            sc, st, estimator=DetectorEstimatorSettings(samples_per_hit=4, seed=56)
        )
        self.assertEqual(r["launch_scramble_seeds"], r_other["launch_scramble_seeds"])
        self.assertNotEqual(r["detectors"]["D"]["replicate_w"], r_other["detectors"]["D"]["replicate_w"])

        # Laser off.
        r_off = estimate_direct_scatter(replace(sc, laser=replace(laser, power_w=0.0)), st)
        self.assertEqual(r_off["detectors"]["D"]["power_w"], 0.0)
        self.assertIn("Laser off.", r_off["diagnostics"])

        # Equivalent hollow circular Plate and ProfileBaffle cylinder give identical NEE estimates.
        base = experiment(stop=False, pixels=8)
        fin_plate = bench.Plate("Cyl", (75, 0, 25), az=180, el=45, outline="ellipse", outer=(20, 20), hole=(2, 2), thickness=4)
        cyl_baf = ProfileBaffle("Cyl", (75, 0, 25), AxisymmetricProfile.cylinder(20, 2, 4), az=180, el=45)
        st_g = Settings(order=10, replicates=2, seed=17, launch="gaussian")
        rp = estimate_direct_scatter(Scene(base.laser, base.surfaces + (Absorber("B", fin_plate),)), st_g)
        rb = estimate_direct_scatter(Scene(base.laser, base.surfaces + (Absorber("B", cyl_baf),)), st_g)
        self.assertEqual(rp["detectors"]["D2"]["replicate_w"], rb["detectors"]["D2"]["replicate_w"])

        # Verify forward trace() remains untouched and never contains NEE keys.
        fwd = trace(base, Settings(order=4, replicates=1))
        self.assertNotIn("estimator_schema", fwd)
        self.assertNotIn("counts_as_physical_ledger", fwd)

    def test_compare_estimators_flags_post_scatter_specular_path_class(self):
        # D sits on the plane x=8 facing -x; M1 is strictly behind D at x=10, so direct
        # M1 -> D LOS is impossible (NEE == 0), while L -> M1(diffuse) -> M2(specular) -> D
        # reaches D's front face and appears in trace()'s by_scatter_order[1].
        laser = Laser("L", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), power_w=1.0)
        m1 = Mirror("M1", Frame((10.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 3.0, front=Face(0.0, 1.0))
        m2 = Mirror("M2", Frame((0.0, 10.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 6.0, front=Face(1.0, 0.0))
        det = Detector("D", Frame((8.0, 18.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 5.0, pixels=4)
        res = compare_estimators(
            Scene(laser, (m1, m2, det)),
            Settings(order=12, replicates=4, seed=17, max_specular=1, launch="chief"),
            estimator=DetectorEstimatorSettings(samples_per_hit=1, seed=2027),
        )
        c = res["comparison"]["D"]
        self.assertFalse(res["direct_los_path_class_match"])
        self.assertIsNotNone(res["path_class_caveat"])
        self.assertIn("diffuse -> specular -> D", res["path_class_caveat"])
        self.assertIn(res["path_class_caveat"], res["diagnostics"])
        self.assertEqual(c["path_class_caveat"], res["path_class_caveat"])
        self.assertEqual(c["nee_power_w"], 0.0)
        self.assertEqual(c["nee_visible_connections"], 0)
        self.assertGreater(c["forward_power_w"], 0.0)
        self.assertGreater(c["forward_hits"], 0)

        # Single-mirror scene has no post-scatter specular path-class mismatch.
        single = compare_estimators(
            experiment(False, pixels=4),
            Settings(order=6, replicates=2, seed=17, max_specular=1, launch="chief"),
        )
        self.assertTrue(single["direct_los_path_class_match"])
        self.assertIsNone(single["path_class_caveat"])
        self.assertIsNone(single["comparison"]["D2"]["path_class_caveat"])


if __name__ == "__main__":
    unittest.main()
