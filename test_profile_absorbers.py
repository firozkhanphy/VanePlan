"""Focused tests for absorbing ProfileBaffle adapters in optical_trace."""

from __future__ import annotations

import json
import math
import unittest
from dataclasses import asdict, replace
from fractions import Fraction
from unittest import mock

import numpy as np

import baffle_profile
import bench
import optical_trace
from baffle_profile import AxisymmetricProfile, ProfileBaffle
from optical_trace import (
    MODEL,
    Absorber,
    Detector,
    Face,
    Frame,
    Laser,
    Mirror,
    Scene,
    Settings,
    scene_from_snapshot,
    trace,
)
from optical_trace.example import compare, experiment


def _sink(report: dict, name: str) -> float:
    return report["accounting"]["sinks"][name]["power_w"]


def _unit_dir(v) -> np.ndarray:
    arr = np.asarray(v, dtype=float)
    return arr / np.linalg.norm(arr)


class ProfileAbsorberValidationAndDistance(unittest.TestCase):
    def test_accepts_enabled_profile_and_rejects_invalid_inputs(self):
        prof = AxisymmetricProfile.cone(20, 2, 4, 4)
        pb = ProfileBaffle("Cone1", [10, -2, 3], prof, az=15, el=-5, roll=25)
        abs_b = Absorber("B", pb)
        self.assertEqual(abs_b.id, "B")
        self.assertEqual(abs_b.plate.name, "Cone1")
        self.assertEqual(abs_b.plate.center, (10.0, -2.0, 3.0))
        self.assertEqual((abs_b.plate.az, abs_b.plate.el, abs_b.plate.roll), (15.0, -5.0, 25.0))
        self.assertEqual(abs_b.plate.profile.stations, ((-2.0, 2.0), (2.0, 4.0)))

        # Legacy Plate absorber still works and protects against mutable lists.
        center = [1, 2, 3]
        abs_p = Absorber("P", bench.Plate("P1", center))
        center[0] = 99
        self.assertEqual(abs_p.plate.center, (1, 2, 3))

        for bad in (
            replace(pb, enabled=False),
            replace(bench.Plate("Off", (0, 0, 0)), enabled=False),
            prof,
            "not a baffle",
            None,
        ):
            with self.assertRaises(ValueError):
                Absorber("Bad", bad)

    def test_cylinder_matches_plate_distance_and_pose_invariance(self):
        # Local origin at axial midpoint; identical geometry for Plate and ProfileBaffle.
        cases = (
            ("zero_pose", (0.0, 0.0, 0.0), 0.0, 0.0, 0.0),
            ("rotated_translated", (18.0, -7.0, 11.0), 37.0, -21.0, 44.0),
        )
        rng = np.random.default_rng(404)
        for label, center, az, el, roll in cases:
            with self.subTest(label=label):
                plate = bench.Plate(
                    "Cyl",
                    center,
                    az=az,
                    el=el,
                    roll=roll,
                    outline="ellipse",
                    outer=(20.0, 20.0),
                    opening="ellipse",
                    hole=(2.0, 2.0),
                    thickness=4.0,
                )
                profile = ProfileBaffle(
                    "Cyl",
                    center,
                    AxisymmetricProfile.cylinder(20.0, 2.0, 4.0),
                    az=az,
                    el=el,
                    roll=roll,
                )
                ap = Absorber("A", plate)
                ab = Absorber("A", profile)

                # Deterministic rays along normal, face hit, open bore, outer miss, side hit.
                n_ax = plate.axes[:, 2]
                u_ax = plate.axes[:, 0]
                c = np.asarray(center, dtype=float)
                det_o = np.array(
                    [
                        c - 10.0 * n_ax,
                        c - 10.0 * n_ax + 5.0 * u_ax,
                        c - 10.0 * n_ax + 25.0 * u_ax,
                        c + 30.0 * u_ax,
                    ]
                )
                det_d = np.array([n_ax, n_ax, n_ax, -u_ax])

                # Ordinary non-grazing random rays around the baffle center.
                rand_o = c + rng.uniform([-25, -25, -25], [25, 25, 25], (512, 3))
                rand_t = c + rng.uniform([-25, -25, -25], [25, 25, 25], (512, 3))
                rand_d = rand_t - rand_o
                rand_d /= np.linalg.norm(rand_d, axis=1, keepdims=True)
                origins = np.vstack((det_o, rand_o))
                dirs = np.vstack((det_d, rand_d))

                dp = ap.distance_mm(origins, dirs)
                db = ab.distance_mm(origins, dirs)
                np.testing.assert_array_equal(np.isfinite(dp), np.isfinite(db))
                hits = np.isfinite(dp)
                # Both use identical binary64 transforms; rotated pose tolerance 1e-11 mm
                # accommodates trig rounding between frame() and cone/circle quadratic roots.
                tol = 1e-12 if label == "zero_pose" else 1e-11
                np.testing.assert_allclose(db[hits], dp[hits], atol=tol, rtol=1e-12)

    def test_cone_contacts_off_center_profile_and_ordering(self):
        cone = AxisymmetricProfile.cone(20.0, 2.0, 4.0, 4.0)
        b_cone = Absorber("C", ProfileBaffle("Cone", (0, 0, 0), cone))

        # Section 2 acceptance rays: local (u, v, z) = world (y, z, x) at zero pose.
        origins = np.array(
            [
                [3.0, 3.0, 0.0],     # hits cone wall at z=0 -> t=0.5 -> dist 3.0 mm
                [-3.0, 3.0, 0.0],    # reverse: hits front face at z=-2 -> t=1/6 -> dist 1.0 mm
                [-10.0, 0.0, 0.0],   # clear along axis
                [-10.0, 2.0, 0.0],   # exact front bore rim -> dist 8.0 mm
                [0.0, 25.0, 0.0],    # outer side wall strike -> dist 5.0 mm
                [0.0, 10.0, 0.0],    # start inside material -> dist 0.0 mm
            ]
        )
        dirs = np.array(
            [
                [-1.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [0.0, -1.0, 0.0],
                [0.0, 1.0, 0.0],
            ]
        )
        d = b_cone.distance_mm(origins, dirs)
        self.assertAlmostEqual(d[0], 3.0, places=12)
        self.assertAlmostEqual(d[1], 1.0, places=12)
        self.assertTrue(math.isinf(d[2]))
        self.assertAlmostEqual(d[3], 8.0, places=12)
        self.assertAlmostEqual(d[4], 5.0, places=12)
        self.assertEqual(d[5], 0.0)

        # Off-center profile: stations at z in [50, 54] mm with thickness only 4 mm.
        # A bounding segment sized from thickness/2 alone would miss completely!
        off = AxisymmetricProfile.custom(20.0, [(50.0, 2.0), (54.0, 4.0)])
        b_off = Absorber("Off", ProfileBaffle("OffCone", (0, 0, 0), off))
        d_off = b_off.distance_mm(np.array([[0.0, 10.0, 0.0]]), np.array([[1.0, 0.0, 0.0]]))
        self.assertAlmostEqual(d_off[0], 50.0, places=12)

        # Nearer vs farther detector ordering with profile absorber.
        laser = Laser("L", Frame((0, 0, 0), (1, 0, 0), (0, 1, 0)), power_w=1.0)
        stopper = Absorber("B", ProfileBaffle("Stop", (10, 0, 0), AxisymmetricProfile.cylinder(15, 2, 4)))
        near_d = Detector("D", Frame((5, 0, 0), (-1, 0, 0), (0, 1, 0)), 5.0)
        far_d = Detector("D", Frame((20, 0, 0), (-1, 0, 0), (0, 1, 0)), 5.0)
        chief = Settings(order=3, replicates=1, launch="chief")

        r_near = trace(Scene(laser, (stopper, near_d)), chief)
        self.assertEqual(r_near["detectors"]["D"]["power_w"], 1.0)
        self.assertEqual(_sink(r_near, "absorb"), 0.0)

        # Shift laser to y = 5 so it strikes the front face of B at x = 8 before reaching far_d.
        laser_hit = replace(laser, frame=Frame((0, 5, 0), (1, 0, 0), (0, 1, 0)))
        r_far = trace(Scene(laser_hit, (stopper, far_d)), chief)
        self.assertEqual(r_far["detectors"]["D"]["power_w"], 0.0)
        self.assertEqual(_sink(r_far, "absorb"), 1.0)
        self.assertIn("extinction", str(r_far["diagnostics"]))
        (fam,) = r_far["families"]
        self.assertEqual(fam["path"][-1], {"component": "B", "face": "material", "event": "absorb"})
        ex = fam["examples"][0]
        self.assertAlmostEqual(ex["path_length_mm"], 8.0, places=12)
        np.testing.assert_allclose(ex["steps"][-1]["position_mm"], [8.0, 5.0, 0.0], atol=1e-12)

        # Ray passing cleanly through the bore continues past the absorber to escape or hit far_d.
        r_pass = trace(Scene(laser, (stopper, far_d)), chief)
        self.assertEqual(r_pass["detectors"]["D"]["power_w"], 1.0)
        self.assertEqual(_sink(r_pass, "absorb"), 0.0)
        self.assertAlmostEqual(r_pass["families"][0]["examples"][0]["path_length_mm"], 20.0, places=12)

        # Ray passing through bore misses an offset finite detector -> escapes.
        miss_d = Detector("D", Frame((20, 10, 0), (-1, 0, 0), (0, 1, 0)), 3.0)
        r_esc = trace(Scene(laser, (stopper, miss_d)), chief)
        self.assertEqual(_sink(r_esc, "escape"), 1.0)
        self.assertEqual(r_esc["detectors"]["D"]["power_w"], 0.0)

    def test_deterministic_ray_distinguishes_profiles(self):
        # Diagonal ray entering from (-5, 3.0, 0) toward (+5, 1.0, 0):
        # At x=-2 (front face), y=2.4; at x=0, y=2.0; at x=+2 (back face), y=1.6.
        # - Cylinder (r=2): hits front face at x=-2 (y=2.4 > 2) -> absorbed (dist = 3.0 mm).
        # - Contracting cone [(-2, 4), (2, 2)]: r(-2)=4, r(0)=3, r(2)=2 -> stays strictly inside -> misses (inf).
        d_vec = _unit_dir((10.0, -2.0, 0.0))
        origin = np.array([[-5.0, 3.0, 0.0]])
        direction = d_vec[None, :]
        laser = Laser("L", Frame((-5.0, 3.0, 0.0), tuple(d_vec), (0.0, 0.0, 1.0)), power_w=1.0)
        det = Detector("D", Frame((5.0, 1.0, 0.0), tuple(-d_vec), (0.0, 0.0, 1.0)), 3.0)
        chief = Settings(order=2, replicates=1, launch="chief")

        cyl = Absorber("B", ProfileBaffle("Cyl", (0, 0, 0), AxisymmetricProfile.cylinder(20, 2, 4)))
        con = Absorber("B", ProfileBaffle("Con", (0, 0, 0), AxisymmetricProfile.cone(20, 4, 2, 4)))
        self.assertAlmostEqual(cyl.distance_mm(origin, direction)[0], 3.0 / d_vec[0], places=12)
        self.assertTrue(math.isinf(con.distance_mm(origin, direction)[0]))

        r_cyl = trace(Scene(laser, (cyl, det)), chief)
        r_con = trace(Scene(laser, (con, det)), chief)
        self.assertEqual(r_cyl["detectors"]["D"]["power_w"], 0.0)
        self.assertEqual(_sink(r_cyl, "absorb"), 1.0)
        self.assertEqual(r_con["detectors"]["D"]["power_w"], 1.0)
        self.assertEqual(_sink(r_con, "absorb"), 0.0)


class ProfileSnapshotAndExperiment(unittest.TestCase):
    def test_snapshot_round_trip_legacy_compatibility_and_revision(self):
        # 1. Existing Plate-only snapshot format is strictly unchanged.
        thin_scene = experiment(stop=True)
        thin_run = trace(thin_scene, Settings(order=6, replicates=2, seed=17, launch="chief"))
        plate_entry = [s for s in thin_run["scene"]["surfaces"] if s["kind"] == "Absorber"][0]
        self.assertEqual(set(plate_entry), {"kind", "id", "plate"})
        self.assertNotIn("geometry", plate_entry)
        self.assertEqual(
            trace(scene_from_snapshot(thin_run["scene"]), Settings(**thin_run["settings"])),
            thin_run,
        )

        # 2. ProfileBaffle uses explicit geometry="profile" + ProfileBaffle.to_dict()/from_dict().
        base = experiment(stop=False)
        cyl_prof = AxisymmetricProfile.cylinder(20.0, 2.0, 4.0)
        cyl_baf = ProfileBaffle("Stop", (75.0, 0.0, 25.0), cyl_prof, az=180.0, el=45.0)
        prof_scene = Scene(base.laser, base.surfaces + (Absorber("B", cyl_baf),))
        settings = Settings(order=10, replicates=2, seed=17, launch="gaussian")
        run = trace(prof_scene, settings)

        entry = [s for s in run["scene"]["surfaces"] if s["kind"] == "Absorber"][0]
        self.assertEqual(set(entry), {"kind", "id", "geometry", "baffle"})
        self.assertEqual(entry["geometry"], "profile")
        self.assertEqual(entry["baffle"]["profile"]["schema"], baffle_profile.PROFILE_SCHEMA)
        reloaded = scene_from_snapshot(json.loads(json.dumps(run["scene"], allow_nan=False)))
        self.assertEqual(trace(reloaded, settings), run)

        # 3. Matched finite Plate vs ProfileBaffle cylinder have distinct scene_sha256.
        fin_plate = bench.Plate(
            "Stop", (75.0, 0.0, 25.0), az=180.0, el=45.0, outline="ellipse", outer=(20, 20), hole=(2, 2), thickness=4
        )
        plate_scene = Scene(base.laser, base.surfaces + (Absorber("B", fin_plate),))
        run_plate = trace(plate_scene, settings)
        self.assertNotEqual(run["scene_sha256"], run_plate["scene_sha256"])
        self.assertEqual(run["engine_sha256"], run_plate["engine_sha256"])

        # 4. Invalid/unsupported snapshots and bench/2 files fail visibly.
        bad_geom = json.loads(json.dumps(run["scene"]))
        for s in bad_geom["surfaces"]:
            if s["kind"] == "Absorber":
                s["geometry"] = "cad_step"
        with self.assertRaises(ValueError):
            scene_from_snapshot(bad_geom)

        bad_extra = json.loads(json.dumps(run["scene"]))
        for s in bad_extra["surfaces"]:
            if s["kind"] == "Absorber":
                s["plate"] = asdict(fin_plate)
        with self.assertRaises(ValueError):
            scene_from_snapshot(bad_extra)

        bench_v2 = bench.Bench(baffles=(cyl_baf,)).json()
        with self.assertRaises(ValueError):
            scene_from_snapshot(json.loads(bench_v2))

        # 5. Legacy PR #10 reader pattern (requires "plate" key on Absorber) cannot silently read it.
        self.assertNotIn("plate", entry)
        self.assertEqual(run["model"], MODEL)

        # 6. _revision() includes baffle_profile.py without altering scene_sha256.
        orig_rev = optical_trace._revision()
        orig_read_bytes = optical_trace.Path.read_bytes

        def fake_read_bytes(self_path):
            if self_path.name == "baffle_profile.py":
                return b"changed"
            return orig_read_bytes(self_path)

        with mock.patch.object(optical_trace.Path, "read_bytes", fake_read_bytes):
            changed_rev = optical_trace._revision()
        self.assertNotEqual(orig_rev, changed_rev)

    def test_folded_mirror_profile_comparison_and_ledger(self):
        base = experiment(stop=False, pixels=16)
        settings = Settings(order=12, replicates=4, seed=17, launch="gaussian")

        fin_plate = bench.Plate(
            "Stop", (75, 0, 25), az=180, el=45, outline="ellipse", outer=(20, 20), hole=(2, 2), thickness=4
        )
        cyl_baf = ProfileBaffle("Stop", (75, 0, 25), AxisymmetricProfile.cylinder(20, 2, 4), az=180, el=45)
        cone_baf = ProfileBaffle("Stop", (75, 0, 25), AxisymmetricProfile.cone(20, 4, 2, 4), az=180, el=45)

        r_plate = trace(Scene(base.laser, base.surfaces + (Absorber("B", fin_plate),)), settings)
        r_cyl = trace(Scene(base.laser, base.surfaces + (Absorber("B", cyl_baf),)), settings)
        r_cone = trace(Scene(base.laser, base.surfaces + (Absorber("B", cone_baf),)), settings)

        # Finite Plate and matching ProfileBaffle cylinder agree identically on non-grazing rays.
        self.assertEqual(r_plate["detectors"]["D1"]["power_w"], r_cyl["detectors"]["D1"]["power_w"])
        self.assertEqual(r_plate["detectors"]["D2"]["power_w"], r_cyl["detectors"]["D2"]["power_w"])
        self.assertEqual(_sink(r_plate, "absorb"), _sink(r_cyl, "absorb"))

        # Check accounting closure and detector map consistency on every run.
        for r in (r_plate, r_cyl, r_cone):
            self.assertLess(max(abs(x) for x in r["accounting"]["residual_w"]), 1e-14)
            self.assertAlmostEqual(
                sum(d["power_w"] for d in r["detectors"].values()), _sink(r, "detect"), places=15
            )
            for d in r["detectors"].values():
                self.assertAlmostEqual(float(np.sum(d["pixel_w"])), d["power_w"], places=15)

        # Original thin-stop benchmark remains intact.
        thin = compare(Settings(order=10, replicates=2, seed=17, launch="chief"))
        self.assertEqual(thin["unbaffled"]["detectors"]["D1"]["by_scatter_order"][0]["power_w"], 0.99)
        self.assertEqual(thin["baffled"]["detectors"]["D1"]["by_scatter_order"][0]["power_w"], 0.99)


if __name__ == "__main__":
    unittest.main()
