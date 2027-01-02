"""Acceptance and regression tests for opt-in circular spatial-overlap scattered power."""

from __future__ import annotations

import json
import math
import unittest
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import numpy as np

import bench
import optical_trace
from baffle_profile import AxisymmetricProfile, ProfileBaffle
from optical_trace import (
    OVERLAP_SCHEMA,
    Absorber,
    Detector,
    Face,
    Frame,
    Laser,
    Mirror,
    OverlapAccumulator,
    Scene,
    Settings,
    SpatialOverlap,
    compare_spatial_overlap,
    estimate_direct_scatter,
    scene_from_snapshot,
    trace,
)
from optical_trace.example import experiment
from optical_trace.overlap import _disk_clipping, _disk_intersection_area
from optical_trace.transport import Event


class SpatialOverlapValidation(unittest.TestCase):
    def test_region_validation_immutability_and_serialization(self):
        ov = SpatialOverlap("D2", np.float64(-0.0), np.int64(2), np.float64(3.5))
        self.assertEqual(ov.u_mm, 0.0)
        self.assertIs(type(ov.u_mm), float)
        self.assertEqual(ov.v_mm, 2.0)
        self.assertIs(type(ov.v_mm), float)
        self.assertEqual(ov.radius_mm, 3.5)
        self.assertIs(type(ov.radius_mm), float)
        with self.assertRaises(FrozenInstanceError):
            ov.radius_mm = 4.0  # type: ignore[misc]

        payload = json.loads(json.dumps(ov.to_dict(), allow_nan=False))
        self.assertEqual(SpatialOverlap.from_dict(payload), ov)

        for bad in (
            lambda: SpatialOverlap("", 0.0, 0.0, 1.0),
            lambda: SpatialOverlap("   ", 0.0, 0.0, 1.0),
            lambda: SpatialOverlap(123, 0.0, 0.0, 1.0),  # type: ignore[arg-type]
            lambda: SpatialOverlap("D2", float("nan"), 0.0, 1.0),
            lambda: SpatialOverlap("D2", 0.0, float("inf"), 1.0),
            lambda: SpatialOverlap("D2", 0.0, 0.0, float("nan")),
            lambda: SpatialOverlap("D2", True, 0.0, 1.0),
            lambda: SpatialOverlap("D2", 0.0, np.bool_(False), 1.0),
            lambda: SpatialOverlap("D2", 0.0, 0.0, True),
            lambda: SpatialOverlap("D2", 0.0, 0.0, 0.0),
            lambda: SpatialOverlap("D2", 0.0, 0.0, -2.0),
            lambda: SpatialOverlap("D2", 1e9, 0.0, 1.0),
            lambda: SpatialOverlap.from_dict({**payload, "shape": "box"}),
            lambda: SpatialOverlap.from_dict({**payload, "units": "m"}),
            lambda: SpatialOverlap.from_dict({**payload, "frame": "world"}),
            lambda: SpatialOverlap.from_dict({**payload, "extra": 1}),
            lambda: SpatialOverlap.from_dict({"detector_id": "D2", "radius_mm": 1.0}),
        ):
            with self.assertRaises(ValueError):
                bad()

        sc = experiment(False)
        st = Settings(order=4, replicates=1)
        with self.assertRaises(TypeError):
            trace(sc, st, overlap={"detector_id": "D2"})  # type: ignore[arg-type]
        for bad_id in ("Missing", "L", "M"):
            with self.assertRaises(ValueError):
                trace(sc, st, overlap=SpatialOverlap(bad_id, 0.0, 0.0, 3.0))

    def test_continuous_uv_rim_same_pixel_rotated_frame_and_event_filter(self):
        # Non-cardinal rotated & offset detector frame with pixels=1 so all hits land in pixel (0, 0).
        frame = Frame((12.0, -7.0, 5.0), (1.0, 2.0, -1.0), (-2.0, 1.0, 0.0))
        det = Detector("D", frame, 10.0, pixels=1)
        laser = Laser("L", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)))
        sc = Scene(laser, (det,))
        st = Settings(order=4, replicates=2)
        # Offset region center (2.0, -1.0), radius 3.0 -> fully contained in R=10.
        ov = SpatialOverlap("D", 2.0, -1.0, 3.0)
        acc = OverlapAccumulator(sc, st, ov)

        u = np.asarray(frame.u)
        v = frame.v
        c = np.asarray(frame.center_mm)
        # 1) Inside: (2.0, -1.0) -> dist 0.0 <= 3.0
        # 2) Exactly on rim: (5.0, -1.0) -> dist 3.0 <= 3.0 (axis-aligned offset from center)
        # 3) Just outside in the SAME pixel (0, 0): (5.1, -1.0) -> dist 3.1 > 3.0
        # 4) Opposite side of mask rim inside same pixel: (-1.0, -1.0) -> dist 3.0 <= 3.0
        # 5) Outside on opposite side: (-1.1, -1.0) -> dist 3.1 > 3.0
        local_uv = np.array(
            [
                [2.0, -1.0],
                [5.0, -1.0],
                [5.1, -1.0],
                [-1.0, -1.0],
                [-1.1, -1.0],
            ]
        )
        pts_w = c + local_uv[:, 0:1] * u + local_uv[:, 1:2] * v
        # Verify exact binary64 round-trip for the tested coordinates isn't accidentally outside rim.
        proj = (pts_w - c) @ np.array([u, v]).T
        dist = np.hypot(proj[:, 0] - 2.0, proj[:, 1] + 1.0)
        expected_in = int(np.count_nonzero(dist <= 3.0))
        expected_out = len(local_uv) - expected_in
        # Keep the check explicit on the axis points (rim test handles IEEE round-off clearly).
        self.assertGreaterEqual(expected_in, 1)
        self.assertGreaterEqual(expected_out, 2)

        def make_path(events_kinds, weight, pts):
            n = len(pts)
            ev_list = []
            for idx, (comp, face, kind) in enumerate(events_kinds):
                is_last = idx == len(events_kinds) - 1
                ev_list.append(
                    Event(comp, face, kind, np.arange(n), pts if is_last else None, None, weight)
                )
            return tuple(ev_list)

        # Pure launch and specular paths MUST be excluded.
        acc.record(0, make_path([("L", None, "launch"), ("D", "front", "detect")], 0.5, pts_w[:2]))
        acc.record(
            0,
            make_path(
                [("L", None, "launch"), ("M", "front", "specular"), ("D", "front", "detect")],
                0.25,
                pts_w[:2],
            ),
        )
        # Back-face absorb MUST be excluded.
        acc.record(0, make_path([("L", None, "launch"), ("M", "front", "lambertian"), ("D", "back", "absorb")], 0.1, pts_w))
        # Direct first-scatter path (weight 1e-6 W/hit).
        acc.record(0, make_path([("L", None, "launch"), ("M", "front", "lambertian"), ("D", "front", "detect")], 1e-6, pts_w))
        # Post-scatter specular leg (weight 2e-6 W/hit) on replicate 1.
        acc.record(
            1,
            make_path(
                [
                    ("L", None, "launch"),
                    ("M1", "front", "lambertian"),
                    ("M2", "front", "specular"),
                    ("D", "front", "detect"),
                ],
                2e-6,
                pts_w,
            ),
        )

        # Exact cardinal rim check with zero rotation error.
        card_det = Detector("DC", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 10.0, pixels=1)
        card_acc = OverlapAccumulator(Scene(laser, (card_det,)), st, SpatialOverlap("DC", 2.0, -1.0, 3.0))
        c_pts = np.column_stack([np.zeros(len(local_uv)), local_uv[:, 0], local_uv[:, 1]])
        card_acc.record(0, make_path([("L", None, "launch"), ("M", "front", "lambertian"), ("DC", "front", "detect")], 1e-6, c_pts))
        card_rep = {
            "by_scatter_order": [
                {"order": 0, "replicate_w": [0.0, 0.0]},
                {"order": 1, "replicate_w": [5e-6, 0.0]},
            ]
        }
        cr = card_acc.result(card_rep)
        # Exactly 3 points inside/on rim: (2,-1), (5,-1), (-1,-1); 2 outside: (5.1,-1), (-1.1,-1).
        self.assertEqual(cr["inside"]["hits"], 3)
        self.assertEqual(cr["outside"]["hits"], 2)
        self.assertAlmostEqual(cr["inside"]["replicate_w"][0], 3e-6, places=18)
        self.assertAlmostEqual(cr["outside"]["replicate_w"][0], 2e-6, places=18)
        self.assertAlmostEqual(cr["total_scattered"]["replicate_w"][0], 5e-6, places=18)

        det_rep = {
            "by_scatter_order": [
                {"order": 0, "replicate_w": [1.5, 0.0]},
                {"order": 1, "replicate_w": [5e-6, 10e-6]},
            ]
        }
        res = acc.result(det_rep)
        self.assertEqual(res["schema"], OVERLAP_SCHEMA)
        self.assertEqual(res["inside"]["replicate_hits"], [expected_in, expected_in])
        self.assertEqual(res["outside"]["replicate_hits"], [expected_out, expected_out])
        self.assertAlmostEqual(res["inside"]["replicate_w"][0], expected_in * 1e-6, places=18)
        self.assertAlmostEqual(res["inside"]["replicate_w"][1], expected_in * 2e-6, places=18)
        self.assertAlmostEqual(res["post_scatter_specular"]["hits"], 5)
        self.assertAlmostEqual(
            res["post_scatter_specular"]["inside_replicate_w"][1], expected_in * 2e-6, places=18
        )
        self.assertTrue(any("Post-scatter specular" in d for d in res["diagnostics"]))
        self.assertEqual(json.loads(json.dumps(res, allow_nan=False)), res)

    def test_clipping_modes_and_invariance_to_pixels_and_examples(self):
        base = experiment(False, pixels=16)
        st = Settings(order=8, replicates=2, seed=17, launch="chief")

        cases = (
            (SpatialOverlap("D2", 5.0, 0.0, 5.0), False, "contained", 1.0, 0.0),
            (SpatialOverlap("D2", 8.0, 0.0, 5.0), True, "partial", None, 3.0),
            (SpatialOverlap("D2", 2.0, 0.0, 12.0), True, "covers_detector", 100.0 / 144.0, 4.0),
            (SpatialOverlap("D2", 15.0, 0.0, 5.0), True, "tangential_external", 0.0, 10.0),
            (SpatialOverlap("D2", 20.0, 0.0, 5.0), True, "disjoint", 0.0, 15.0),
        )
        for ov, exp_clipped, exp_status, exp_cov, exp_overhang in cases:
            with self.subTest(status=exp_status):
                r = trace(base, st, overlap=ov)
                so = r["spatial_overlap"]
                clip = so["clipping"]
                self.assertEqual(clip["clipped"], exp_clipped)
                self.assertEqual(clip["status"], exp_status)
                self.assertAlmostEqual(clip["overhang_mm"], exp_overhang, places=12)
                # Detector geometry must never be altered to fit the mask.
                self.assertEqual(so["detector"]["radius_mm"], 10.0)
                if exp_cov is not None:
                    self.assertAlmostEqual(clip["coverage_fraction"], exp_cov, places=12)
                else:
                    # Independent two-disk lens area check for R=10, r=5, d=8.
                    d, r1, r2 = 8.0, 5.0, 10.0
                    a = (
                        r1**2 * math.acos((d**2 + r1**2 - r2**2) / (2 * d * r1))
                        + r2**2 * math.acos((d**2 + r2**2 - r1**2) / (2 * d * r2))
                        - 0.5 * math.sqrt((-d + r1 + r2) * (d + r1 - r2) * (d - r1 + r2) * (d + r1 + r2))
                    )
                    self.assertAlmostEqual(clip["intersection_area_m2"], a * 1e-6, places=15)
                    self.assertAlmostEqual(clip["coverage_fraction"], a / (math.pi * 25.0), places=12)
                if exp_status in ("disjoint", "tangential_external"):
                    self.assertEqual(so["inside"]["power_w"], 0.0)
                    self.assertEqual(so["inside"]["hits"], 0)
                    self.assertIsNone(so["inside"]["standard_error_w"])
                    self.assertTrue(any("extinction" in m for m in so["diagnostics"]))

        # Default call without overlap omits spatial_overlap; physical results match with overlap & diagnostics.
        plain = trace(base, st)
        with_ov = trace(base, st, overlap=SpatialOverlap("D2", 1.0, -2.0, 4.0))
        with_both = trace(base, st, baffle_diagnostics=True, overlap=SpatialOverlap("D2", 1.0, -2.0, 4.0))
        self.assertNotIn("spatial_overlap", plain)
        for key in ("scene_sha256", "scramble_seeds", "accounting", "detectors", "families", "engine_sha256"):
            self.assertEqual(plain[key], with_ov[key])
            self.assertEqual(plain[key], with_both[key])

        # Pixel count and retained examples must NOT change overlap score.
        ref_ov = with_ov["spatial_overlap"]
        for px in (1, 4, 32):
            for ex in (0, 4):
                r_var = trace(
                    experiment(False, pixels=px),
                    replace(st, examples_per_family=ex),
                    overlap=SpatialOverlap("D2", 1.0, -2.0, 4.0),
                )
                self.assertEqual(r_var["spatial_overlap"]["inside"], ref_ov["inside"])
                self.assertEqual(r_var["spatial_overlap"]["outside"], ref_ov["outside"])
                self.assertEqual(r_var["spatial_overlap"]["total_scattered"], ref_ov["total_scattered"])

        # Single replicate sets standard_error_w to None with explicit explanation.
        one = trace(base, Settings(order=6, replicates=1, seed=17), overlap=SpatialOverlap("D2", 0.0, 0.0, 3.0))
        self.assertIsNone(one["spatial_overlap"]["inside"]["standard_error_w"])
        self.assertIn("Single replicate", one["spatial_overlap"]["sampling"]["uncertainty_note"])
        self.assertEqual(json.loads(json.dumps(one, allow_nan=False)), one)

        # Solver revision includes overlap.py.
        overlap_path = Path(optical_trace.__file__).with_name("overlap.py")
        self.assertTrue(overlap_path.is_file())
        self.assertIn("overlap.py", Path(optical_trace.__file__).read_text(encoding="utf-8"))

    def test_folded_point_launch_analytical_mask_and_gaussian_separation(self):
        # Keep physical D2 radius at 10 mm and move only the centered overlap mask radius r.
        unbaffled = experiment(stop=False, pixels=16)
        baffled = experiment(stop=True, pixels=16)
        st = Settings(order=12, replicates=8, seed=17, launch="chief")

        for r_mm in (3.0, 5.0, 10.0):
            ref_open = 500e-6 * r_mm**2 / (5000.0 + r_mm**2)
            r_eff = min(r_mm, 4.0)
            ref_stop = 500e-6 * r_eff**2 / (5000.0 + r_eff**2)
            ov = SpatialOverlap("D2", 0.0, 0.0, r_mm)
            run_a = trace(unbaffled, st, overlap=ov)
            run_b = trace(baffled, st, overlap=ov)
            cmp_res = compare_spatial_overlap(run_a, run_b, science_detector_id="D1")

            self.assertEqual(run_a["spatial_overlap"]["detector"]["radius_mm"], 10.0)
            self.assertEqual(run_b["spatial_overlap"]["detector"]["radius_mm"], 10.0)
            self.assertFalse(cmp_res["flags"]["clipped_region"])
            self.assertFalse(cmp_res["automatic_winner_selected"])
            self.assertFalse(cmp_res["coherent_power_claim"])

            for run, ref in ((run_a, ref_open), (run_b, ref_stop)):
                so = run["spatial_overlap"]
                ins = so["inside"]
                # Inside + outside = total scattered per replicate.
                np.testing.assert_allclose(
                    np.asarray(ins["replicate_w"]) + np.asarray(so["outside"]["replicate_w"]),
                    np.asarray(so["total_scattered"]["replicate_w"]),
                    rtol=1e-12,
                    atol=0.0,
                )
                tol = max(5.0 * (ins["standard_error_w"] or 0.0), 0.05 * ref)
                self.assertAlmostEqual(ins["power_w"], ref, delta=tol)

            if r_mm == 3.0:
                # At 3 mm both match 0.898383 uW even though total D2 drops substantially.
                self.assertAlmostEqual(ref_open * 1e6, 0.898383, places=5)
                self.assertTrue(cmp_res["flags"]["weak_baseline_overlap"])
                self.assertAlmostEqual(
                    cmp_res["overlap_scattered"]["decrease_w"]["power_w"], 0.0, places=15
                )
                self.assertGreater(cmp_res["total_scattered"]["decrease_w"]["power_w"], 7e-6)
            elif r_mm == 5.0:
                self.assertGreater(cmp_res["overlap_scattered"]["decrease_w"]["power_w"], 0.7e-6)
                self.assertGreater(cmp_res["overlap_scattered"]["reduction_fraction"], 0.25)
            else:
                self.assertFalse(cmp_res["flags"]["weak_baseline_overlap"])
                self.assertAlmostEqual(run_a["spatial_overlap"]["outside"]["power_w"], 0.0, places=18)
                self.assertAlmostEqual(run_b["spatial_overlap"]["outside"]["power_w"], 0.0, places=18)

            # Science beam on D1 is unchanged in both scenes.
            self.assertAlmostEqual(cmp_res["science_unscattered"]["loss_w"]["power_w"], 0.0, places=15)
            self.assertAlmostEqual(cmp_res["science_unscattered"]["transmission_ratio"], 1.0, places=12)

        # Keep Gaussian launch distinct from chief point launch (order 12 stays fast in routine CI).
        st_g = Settings(order=12, replicates=4, seed=17, launch="gaussian")
        ov3 = SpatialOverlap("D2", 0.0, 0.0, 3.0)
        g_open = trace(unbaffled, st_g, overlap=ov3)
        g_stop = trace(baffled, st_g, overlap=ov3)
        self.assertNotEqual(g_open["settings"]["launch"], st.launch)
        self.assertEqual(g_open["propagation"], "paraxial TEM00 Gaussian waist and slope samples")
        g_cmp = compare_spatial_overlap(g_open, g_stop, science_detector_id="D1")
        self.assertEqual(g_cmp["overlap_scattered"]["baseline"]["hits"], g_open["spatial_overlap"]["inside"]["hits"])
        self.assertAlmostEqual(g_cmp["science_unscattered"]["transmission_ratio"], 1.0, places=12)

    def test_ranking_reversal_science_loss_post_scatter_and_replay(self):
        # Coaxial scatter fixture: M(10,0,0) scatters 1 W into -X toward D(0,0,0), radius 10 mm.
        # Overlap mask is centered r = 3 mm.
        laser = Laser("L", Frame((5.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), power_w=1.0)
        mirror = Mirror("M", Frame((10.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 3.0, Face(0.0, 1.0))
        det = Detector("D", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 10.0, pixels=16)
        ov = SpatialOverlap("D", 0.0, 0.0, 3.0)
        st = Settings(order=12, replicates=4, seed=17, launch="chief")

        # Candidate A: solid central disk r=2.5 mm blocks most of the overlap region, leaves outer open.
        stop_a = Absorber(
            "StopA",
            bench.Plate("A", (1.0, 0.0, 0.0), outline="ellipse", outer=(2.5, 2.5), opening="solid", thickness=0.0),
        )
        # Candidate B: annular plate with hole r=3.2 mm blocks outer region, leaves overlap region open.
        stop_b = Absorber(
            "StopB",
            bench.Plate("B", (1.0, 0.0, 0.0), outline="ellipse", outer=(12.0, 12.0), hole=(3.2, 3.2), thickness=0.0),
        )
        res_a = trace(Scene(laser, (mirror, det, stop_a)), st, overlap=ov)
        res_b = trace(Scene(laser, (mirror, det, stop_b)), st, overlap=ov)
        # Ranking reversal: B wins on total detector scatter, A wins on spatial overlap scatter!
        self.assertLess(
            res_b["spatial_overlap"]["total_scattered"]["power_w"],
            res_a["spatial_overlap"]["total_scattered"]["power_w"],
        )
        self.assertLess(
            res_a["spatial_overlap"]["inside"]["power_w"],
            res_b["spatial_overlap"]["inside"]["power_w"],
        )
        rev_cmp = compare_spatial_overlap(res_b, res_a, science_detector_id="D")
        self.assertGreater(rev_cmp["overlap_scattered"]["decrease_w"]["power_w"], 0.0)
        self.assertLess(rev_cmp["total_scattered"]["decrease_w"]["power_w"], 0.0)
        # Verify replay from serialized JSON preserves exact values and region config.
        raw = json.loads(json.dumps(res_a, allow_nan=False))
        replay = trace(
            scene_from_snapshot(raw["scene"]),
            Settings(**raw["settings"]),
            overlap=SpatialOverlap.from_dict(raw["spatial_overlap"]["region"]),
        )
        self.assertEqual(replay["scene_sha256"], raw["scene_sha256"])
        self.assertEqual(replay["spatial_overlap"], raw["spatial_overlap"])

        # Science-throughput loss fixture: blocking the folded beam between L and M eliminates D1
        # unscattered power while also eliminating D2 overlap scatter.
        base_f = experiment(stop=False, pixels=8)
        blocker = Absorber(
            "BlockScience",
            bench.Plate("BS", (50.0, 0.0, 0.0), outline="ellipse", outer=(5.0, 5.0), opening="solid", thickness=1.0),
        )
        st_f = Settings(order=8, replicates=4, seed=17, launch="chief")
        ov_f = SpatialOverlap("D2", 0.0, 0.0, 5.0)
        f_base = trace(base_f, st_f, overlap=ov_f)
        f_blk = trace(Scene(base_f.laser, base_f.surfaces + (blocker,)), st_f, overlap=ov_f)
        loss_cmp = compare_spatial_overlap(f_base, f_blk, science_detector_id="D1")
        self.assertTrue(loss_cmp["flags"]["science_loss_sampled"])
        self.assertTrue(loss_cmp["flags"]["zero_hit_candidate_science"])
        self.assertTrue(loss_cmp["flags"]["zero_hit_candidate_overlap"])
        self.assertFalse(loss_cmp["flags"]["ratio_defined"])
        self.assertIsNone(loss_cmp["overlap_scattered"]["reduction_fraction"])
        self.assertAlmostEqual(loss_cmp["science_unscattered"]["loss_w"]["power_w"], 0.990, places=12)
        self.assertEqual(loss_cmp["science_unscattered"]["transmission_ratio"], 0.0)

        # Absent vs moved-clear yields exact zero paired difference.
        moved_clear = Absorber(
            "Clear",
            ProfileBaffle("Clear", (75.0, 0.0, 200.0), AxisymmetricProfile.cylinder(20.0, 2.0, 4.0)),
        )
        f_clr = trace(Scene(base_f.laser, base_f.surfaces + (moved_clear,)), st_f, overlap=ov_f)
        clr_cmp = compare_spatial_overlap(f_base, f_clr, science_detector_id="D1")
        self.assertEqual(clr_cmp["overlap_scattered"]["decrease_w"]["power_w"], 0.0)
        self.assertEqual(clr_cmp["science_unscattered"]["loss_w"]["power_w"], 0.0)
        self.assertFalse(clr_cmp["flags"]["same_scene_digest"])

        # Post-scatter specular leg L -> M1(diffuse) -> M2(specular) -> D is included and flagged.
        m1 = Mirror("M1", Frame((10.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 3.0, Face(0.0, 1.0))
        m2 = Mirror("M2", Frame((0.0, 10.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 6.0, Face(1.0, 0.0))
        d_ps = Detector("D", Frame((8.0, 18.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 5.0, pixels=4)
        ps_run = trace(
            Scene(Laser("L", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (m1, m2, d_ps)),
            Settings(order=11, replicates=4, seed=17, max_specular=1, launch="chief"),
            overlap=SpatialOverlap("D", 0.0, 0.0, 5.0),
        )
        self.assertGreater(ps_run["spatial_overlap"]["post_scatter_specular"]["hits"], 0)
        self.assertGreater(ps_run["spatial_overlap"]["inside"]["power_w"], 0.0)
        ps_cmp = compare_spatial_overlap(ps_run, ps_run, science_detector_id="D")
        self.assertTrue(ps_cmp["flags"]["post_scatter_specular_present"])
        self.assertTrue(ps_cmp["flags"]["same_scene_digest"])

        # Interaction limit truncation flag.
        ps_lim = trace(
            Scene(Laser("L", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (m1, m2, d_ps)),
            Settings(order=6, replicates=2, seed=17, max_specular=0, launch="chief"),
            overlap=SpatialOverlap("D", 0.0, 0.0, 5.0),
        )
        lim_cmp = compare_spatial_overlap(ps_lim, ps_lim, science_detector_id="D")
        self.assertTrue(lim_cmp["flags"]["truncated_interaction_limit"])
        self.assertTrue(lim_cmp["flags"]["zero_baseline_overlap"])
        self.assertTrue(lim_cmp["flags"]["zero_baseline_science"])
        self.assertIsNone(lim_cmp["science_unscattered"]["transmission_ratio"])

    def test_compare_rejects_mismatched_inputs(self):
        base_scene = experiment(False, pixels=8)
        st = Settings(order=6, replicates=2, seed=17, launch="chief")
        ov = SpatialOverlap("D2", 0.0, 0.0, 5.0)
        base = trace(base_scene, st, overlap=ov)
        plain = trace(base_scene, st)
        nee_res = estimate_direct_scatter(base_scene, st)

        bad_engine = json.loads(json.dumps(base))
        bad_engine["engine_sha256"] = "0" * 64
        bad_seed = trace(base_scene, replace(st, seed=18), overlap=ov)
        bad_order = trace(base_scene, replace(st, order=7), overlap=ov)
        bad_mask = trace(base_scene, st, overlap=SpatialOverlap("D2", 0.0, 0.0, 4.0))
        bad_px = trace(experiment(False, pixels=16), st, overlap=ov)
        bad_laser = trace(
            replace(base_scene, laser=replace(base_scene.laser, power_w=2.0)), st, overlap=ov
        )
        moved_mirror = tuple(
            replace(s, radius_mm=14.0) if isinstance(s, Mirror) else s for s in base_scene.surfaces
        )
        bad_mirror = trace(replace(base_scene, surfaces=moved_mirror), st, overlap=ov)

        for a, b, sci in (
            (plain, base, "D1"),
            (base, plain, "D1"),
            (nee_res, base, "D1"),
            (base, bad_engine, "D1"),
            (base, bad_seed, "D1"),
            (base, bad_order, "D1"),
            (base, bad_mask, "D1"),
            (base, bad_px, "D1"),
            (base, bad_laser, "D1"),
            (base, bad_mirror, "D1"),
            (base, base, "Missing"),
            (base, base, ""),
        ):
            with self.assertRaises(ValueError):
                compare_spatial_overlap(a, b, science_detector_id=sci)

    def test_disk_clipping_tangency_stability_and_symmetry(self):
        from decimal import Decimal, localcontext

        def dec_atan(x: Decimal) -> Decimal:
            scale = 1
            while abs(x) > Decimal("0.05"):
                x = x / (1 + (1 + x * x).sqrt())
                scale *= 2
            x2 = x * x
            term = x
            total = term
            k = 1
            while True:
                term = -term * x2
                add = term / (2 * k + 1)
                if abs(add) < Decimal("1e-80"):
                    break
                total += add
                k += 1
            return total * scale

        def dec_seg(rho: Decimal, a: Decimal, pi: Decimal) -> Decimal:
            if a <= 0:
                return Decimal(0)
            if a >= 2 * rho:
                return pi * rho * rho
            if a > rho:
                return pi * rho * rho - dec_seg(rho, 2 * rho - a, pi)
            theta = 4 * dec_atan((a / (2 * rho - a)).sqrt())
            x2 = theta * theta
            term = theta
            s = term
            k = 1
            while True:
                term = -term * x2 / ((2 * k) * (2 * k + 1))
                if abs(term) < Decimal("1e-80"):
                    break
                s += term
                k += 1
            return (rho * rho * (theta - s)) / 2

        def dec_inter_mm2(r1: float, r2: float, d: float) -> float:
            with localcontext() as ctx:
                ctx.prec = 85
                pi = 4 * (4 * dec_atan(Decimal(1) / Decimal(5)) - dec_atan(Decimal(1) / Decimal(239)))
                r = Decimal.from_float(min(r1, r2))
                big = Decimal.from_float(max(r1, r2))
                dd = Decimal.from_float(d)
                if dd + r <= big:
                    return float(pi * r * r)
                if dd >= big + r:
                    return 0.0
                p1 = big + r - dd
                p2 = dd - big + r
                p3 = big - r + dd
                p4 = big + r + dd
                a_big = p1 * p2 / (2 * dd)
                if p1 * p3 <= p2 * p4:
                    return float(dec_seg(r, p1 * p3 / (2 * dd), pi) + dec_seg(big, a_big, pi))
                return float(pi * r * r - (dec_seg(r, p2 * p4 / (2 * dd), pi) - dec_seg(big, a_big, pi)))

        det = Detector("D", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 10.0)

        # Independent 70-digit chord-integral fixtures reported during PR #20 review.
        reported = (
            (0.001, 10.000999, 1.89765389472e-5),
            (0.01, 10.0099999, 1.89708229239e-8),
            (0.0001, 10.0000999999, 6.00209959162e-10),
        )
        for r_mm, u_mm, ref_cov in reported:
            with self.subTest(fixture=(r_mm, u_mm)):
                clip = _disk_clipping(det, SpatialOverlap("D", u_mm, 0.0, r_mm))
                self.assertTrue(clip["clipped"])
                self.assertEqual(clip["status"], "partial")
                self.assertGreaterEqual(clip["intersection_area_m2"], 0.0)
                self.assertLessEqual(clip["intersection_area_m2"], clip["region_area_m2"])
                self.assertGreaterEqual(clip["coverage_fraction"], 0.0)
                self.assertLessEqual(clip["coverage_fraction"], 1.0)
                # Tighter than the 1e-10 acceptance target (matches to ~1e-12 rel vs rounded ref).
                self.assertAlmostEqual(clip["coverage_fraction"], ref_cov, delta=1e-11)
                self.assertLess(abs(clip["coverage_fraction"] - ref_cov) / ref_cov, 1e-11)
                # Match exact binary64 85-digit Decimal oracle to near machine epsilon.
                oracle_cov = dec_inter_mm2(10.0, r_mm, u_mm) / (math.pi * r_mm * r_mm)
                self.assertLess(abs(clip["coverage_fraction"] - oracle_cov) / oracle_cov, 1e-14)
                # Exact symmetry under exchanging radii.
                self.assertEqual(
                    _disk_intersection_area(10.0, r_mm, u_mm),
                    _disk_intersection_area(r_mm, 10.0, u_mm),
                )

        # Partial, near-internal tangency, near-equal radii, 1-ULP tangency, and covers_detector.
        partial_cases = (
            (10.0, 5.0, 8.0),
            (10.0, 3.0, 9.5),
            (10.0, 0.001, 9.999001),
            (10.0, 0.0001, 9.9999000001),
            (10.0, 10.0 - 1e-6, 2e-6),
            (10.0, 10.0, 1e-12),
            (10.0, 10.0, math.nextafter(20.0, 0.0)),
            (10.0, 1e-4, math.nextafter(10.0 + 1e-4, 0.0)),
            (10.0, 1e-10, math.nextafter(10.0 - 1e-10, math.inf)),
            (10.0, 100.0, 110.0 - 1e-6),
            (10.0, 100.0, 90.0 + 1e-6),
            (10.0, 10.0, 19.9001),  # just below theta = 0.4 crossover
            (10.0, 10.0, 19.8999),  # near theta = 0.4 crossover
        )
        for r1, r2, d in partial_cases:
            with self.subTest(pair=(r1, r2, d)):
                val = _disk_intersection_area(r1, r2, d)
                swapped = _disk_intersection_area(r2, r1, d)
                self.assertEqual(val, swapped)
                a_min = math.pi * min(r1, r2) ** 2
                self.assertGreaterEqual(val, 0.0)
                self.assertLessEqual(val, a_min)
                ref = dec_inter_mm2(r1, r2, d)
                self.assertLess(abs(val - ref) / ref, 1e-14)

        # Concentric and exact-tangency status checks (with Sterbenz-safe zero overhang).
        for ov, exp_clipped, exp_status, exp_cov, exp_overhang in (
            (SpatialOverlap("D", 0.0, 0.0, 5.0), False, "contained", 1.0, 0.0),
            (SpatialOverlap("D", 0.0, 0.0, 10.0), False, "contained", 1.0, 0.0),
            (SpatialOverlap("D", 0.0, 0.0, 15.0), True, "covers_detector", 100.0 / 225.0, 5.0),
            (SpatialOverlap("D", 10.0 - 2**-10, 0.0, 2**-10), False, "contained", 1.0, 0.0),
            (SpatialOverlap("D", 5.0, 0.0, 5.0), False, "contained", 1.0, 0.0),
            (SpatialOverlap("D", 15.0, 0.0, 5.0), True, "tangential_external", 0.0, 10.0),
        ):
            clip = _disk_clipping(det, ov)
            self.assertEqual(clip["clipped"], exp_clipped)
            self.assertEqual(clip["status"], exp_status)
            self.assertAlmostEqual(clip["coverage_fraction"], exp_cov, places=14)
            self.assertAlmostEqual(clip["overhang_mm"], exp_overhang, places=14)

        # Decimal-rounded binary64 inputs (9.999 + 0.001 - 10.0 = +5.542441505745899e-16 mm).
        dec_clip = _disk_clipping(det, SpatialOverlap("D", 9.999, 0.0, 0.001))
        self.assertTrue(dec_clip["clipped"])
        self.assertEqual(dec_clip["status"], "partial")
        self.assertAlmostEqual(dec_clip["overhang_mm"], 5.542441505745899e-16, places=24)
        self.assertLessEqual(dec_clip["coverage_fraction"], 1.0)
        self.assertGreaterEqual(dec_clip["coverage_fraction"], 0.0)
        oracle_dec = dec_inter_mm2(10.0, 0.001, 9.999) / (math.pi * 0.001 * 0.001)
        self.assertLess(abs(dec_clip["coverage_fraction"] - oracle_dec) / oracle_dec, 1e-14)


if __name__ == "__main__":
    unittest.main()
