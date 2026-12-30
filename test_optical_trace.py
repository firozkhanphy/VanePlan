"""Analytic limits, transport invariants and integration tests for the headless trace."""

import json
from dataclasses import FrozenInstanceError, replace
from math import exp, pi, sqrt
from unittest import TestCase

import numpy as np

import bench
from optical_reference import gaussian_d2
from optical_trace import (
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
from optical_trace.transport import launch

CHIEF = Settings(order=4, replicates=2, launch="chief")


def axial(x, normal=-1, y=0, z=0):
    return Frame((x, y, z), (normal, 0, 0), (0, 1, 0))


def sink(report, name):
    return report["accounting"]["sinks"][name]["power_w"]


class Model(TestCase):
    def test_validate_snapshot(self):
        for invalid in (
            lambda: Face(-1),
            lambda: Face(0.9, 0.2),
            lambda: Face(0, float("nan")),
            lambda: Frame((1, 2, 3), (0, 0, 0), (0, 1, 0)),
            lambda: Frame((1, 2, 3), (1, 0, 0), (1, 1, 0)),
            lambda: Detector("D", axial(1), float("inf")),
            lambda: Detector("D", axial(1), 1, pixels=0),
            lambda: Laser("L", axial(0, 1), waist_mm=1e-4),
            lambda: Settings(order=19),
            lambda: Settings(max_specular=-1),
            lambda: Scene(experiment().laser, (Detector("L", axial(1), 1),)),
        ):
            with self.assertRaises(ValueError):
                invalid()
        centers = [1, 2, 3]
        p = Absorber("B", bench.Plate("P", centers))
        scene = Scene(experiment().laser, [p])
        centers[0] = 4
        self.assertEqual(p.plate.center, (1, 2, 3))
        with self.assertRaises(FrozenInstanceError):
            scene.laser.power_w = 3
        with self.assertRaises(TypeError):
            trace(bench.demo())
        with self.assertRaises(ValueError):
            scene_from_snapshot(json.loads(bench.demo().json()))

    def test_tilted_gaussian_free_space(self):
        f = Frame((4, 5, 6), (1, 1, 0), (-1, 1, 0))
        laser = Laser("L", f, waist_mm=0.2, waist_position_mm=100, wavelength_nm=1000)
        ray, _ = launch(laser, Settings(order=15), 29)
        self.assertEqual(ray.weight * len(ray.samples), 1)
        np.testing.assert_allclose(np.linalg.norm(ray.outgoing, axis=1), 1, atol=2e-15, rtol=0)
        for z in (0, 100, 300, 800):
            pts = ray.points + (z / (ray.outgoing @ f.normal))[:, None] * ray.outgoing
            expected = 0.2 * sqrt(1 + ((z - 100) * 0.001 / (pi * 0.2**2)) ** 2)
            self.assertAlmostEqual(laser.radius_mm(z), expected)
            for axis in (f.u, f.v):
                measured = 2 * np.std((pts - f.center_mm) @ axis)
                self.assertAlmostEqual(measured / expected, 1, delta=0.001)

    def test_circular_aperture_at_one_rayleigh_range(self):
        # z_R = pi w0²/lambda, so w² = 2 w0² at the pupil.
        laser = Laser("L", axial(0, 1), waist_mm=0.5, wavelength_nm=1000)
        z = pi * 0.5**2 / 0.001
        pupil = bench.Plate("P", (z, 0, 0), outer=(20, 20), hole=(0.5, 0.5), thickness=0)
        detector = Detector("D", axial(z + 1), 10)
        r = trace(Scene(laser, (detector, Absorber("P", pupil))), Settings(14, 4))
        self.assertAlmostEqual(sink(r, "detect"), 1 - exp(-1), delta=0.004)
        self.assertAlmostEqual(sink(r, "absorb"), exp(-1), delta=0.004)


class Transport(TestCase):
    def test_two_folds_and_specular_limit(self):
        a = Mirror("Z", Frame((10, 0, 0), (-1, 1, 0), (0, 0, 1)), 2)
        b = Mirror("B", Frame((10, 10, 0), (-1, -1, 0), (0, 0, 1)), 2)
        d = Detector("D", axial(0, 1, 10), 2)
        scene = Scene(experiment().laser, (Detector("A", axial(20), 5), d, b, a))
        r = trace(scene, CHIEF)
        self.assertEqual(r["detectors"]["D"]["power_w"], 1)
        (family,) = r["families"]
        self.assertEqual([x["component"] for x in family["path"]], ["L", "Z", "B", "D"])
        self.assertEqual((family["specular_count"], family["scatter_order"]), (2, 0))
        self.assertAlmostEqual(family["examples"][0]["path_length_mm"], 30)
        r = trace(scene, replace(CHIEF, max_specular=1))
        self.assertEqual(sink(r, "specular_limit"), 1)
        self.assertEqual(sink(r, "detect"), 0)

    def test_faces_and_second_scatter_truncation(self):
        m = Mirror("M", axial(10, 1), 5)
        laser = experiment().laser
        self.assertEqual(sink(trace(Scene(laser, (m,)), CHIEF), "absorb"), 1)
        m = replace(m, back=Face(0, 1))
        b = Mirror("B", axial(-1, 1), 10000, front=Face(0, 0.75))
        r = trace(Scene(laser, (m, b)), CHIEF)
        self.assertEqual(sink(r, "scatter_limit"), 0.75)
        self.assertEqual(sink(r, "absorb"), 0.25)
        self.assertEqual(sink(r, "escape"), 0)

    def test_nearest_active_side_miss_and_coincidence(self):
        laser = experiment().laser
        near = Detector("Z", axial(10, 1), 10)
        far = Detector("A", axial(11), 5)
        r = trace(Scene(laser, (near, far)), CHIEF)
        self.assertEqual(sink(r, "detect"), 0)
        self.assertEqual(sink(r, "absorb"), 1)
        self.assertIn("inactive", str(r["diagnostics"]))
        missed = trace(Scene(laser, (replace(far, frame=axial(11, -1, 6)),)), CHIEF)
        self.assertEqual(sink(missed, "escape"), 1)
        self.assertIn("No sampled launch", str(missed["diagnostics"]))
        with self.assertRaisesRegex(ValueError, "coincident"):
            trace(Scene(laser, (near, replace(far, frame=axial(10)))), CHIEF)
        p = Absorber("P", bench.Plate("P", (5, 0, 0), opening="solid", thickness=2))
        r = trace(Scene(laser, (far, p)), CHIEF)
        self.assertEqual(sink(r, "absorb"), 1)
        self.assertAlmostEqual(r["families"][0]["examples"][0]["path_length_mm"], 4)

    def test_active_pixel_areas_and_rim(self):
        for pixels in (1, 7, 10, 16):
            d = Detector("D", axial(10, -1, -3, 4), 5, pixels)
            a = trace(Scene(experiment().laser, (d,)), CHIEF)["detectors"]["D"]
            self.assertEqual(a["power_w"], 1)
            area = np.array(a["area_m2"])
            self.assertAlmostEqual(area.sum(), pi * 0.005**2, places=16)
            self.assertGreaterEqual(area.min(), 0)
            flux = np.array(a["irradiance_w_m2"], float)
            self.assertAlmostEqual(np.nansum(area * flux), 1)
            self.assertEqual(a["overflow_w"], 0)

    def test_sampled_cosine_distribution(self):
        m = Mirror("M", axial(1), 1, Face(0, 1))
        # One quarter of the cosine hemisphere falls within a 30 degree cone.
        d = Detector("D", axial(-1, 1), 2 / sqrt(3))
        r = trace(Scene(experiment().laser, (m, d)), replace(CHIEF, order=10))
        self.assertAlmostEqual(sink(r, "detect"), 0.25, places=14)
        self.assertAlmostEqual(sink(r, "escape"), 0.75, places=14)

    def test_closed_mirror_cavity(self):
        mirrors = tuple(Mirror(str(x), axial(x, -x), 5, Face(0.8)) for x in (-1, 1))
        report = trace(Scene(experiment().laser, mirrors), replace(CHIEF, max_specular=3))
        # The fourth incidence still absorbs 20% before the remaining branch is cut.
        self.assertAlmostEqual(sink(report, "absorb"), 1 - 0.8**4)
        self.assertAlmostEqual(sink(report, "specular_limit"), 0.8**4)
        self.assertEqual(sink(report, "escape"), 0)


class Experiment(TestCase):
    def test_no_hits_no_ratio_and_mirror_miss(self):
        result = compare(replace(CHIEF, order=1, replicates=1))
        self.assertIsNone(result["comparison"]["d2_scattered_reduction_fraction"])
        s = experiment()
        laser = replace(s.laser, frame=axial(0, 1, z=30))
        r = trace(replace(s, laser=laser), CHIEF)
        self.assertEqual(sink(r, "escape"), 1)
        self.assertEqual(sink(r, "detect"), 0)

    def test_chief_ancestry(self):
        for stop in (False, True):
            r = trace(experiment(stop), CHIEF)
            (path,) = [
                f
                for f in r["families"]
                if f["path"][-1]["component"] == "D1" and not f["scatter_order"]
            ]
            self.assertEqual(path["power_w"], 0.99)
            (sample,) = path["examples"]
            self.assertAlmostEqual(sample["path_length_mm"], 200)
            launch, hit, end = sample["steps"]
            np.testing.assert_allclose(hit["outgoing"], [0, 1, 0], atol=1e-15)
            np.testing.assert_allclose(end["position_mm"], [100, 100, 0], atol=1e-12)
            self.assertEqual(hit["parent"], launch["branch"])
            self.assertEqual(end["parent"], hit["branch"])
            self.assertEqual(end["weight_w"], 0.99 / 16)
            self.assertEqual(
                [x["event"] for x in sample["steps"]], ["launch", "specular", "detect"]
            )

    def test_point_and_extended_reference(self):
        reference = gaussian_d2(96)
        np.testing.assert_allclose(reference, gaussian_d2(192, 32), rtol=2e-8, atol=0)
        np.testing.assert_allclose(reference, [9.8076100684e-6, 1.5974082464e-6], rtol=2e-8, atol=0)
        point = [1e-3 * 0.5 * r * r / (5000 + r * r) for r in (10, 4)]
        for kind, targets in (("chief", point), ("gaussian", reference)):
            r = compare(Settings(14, 8, launch=kind))
            for name, expected in zip(("unbaffled", "baffled"), targets):
                d = r[name]["detectors"]["D2"]
                self.assertEqual(d["by_scatter_order"][0]["hits"], 0)
                self.assertGreater(d["hits"], 100)
                self.assertAlmostEqual(
                    d["power_w"], expected, delta=max(5 * d["standard_error_w"], 0.02 * expected)
                )
                self.assertAlmostEqual(
                    d["standard_error_w"], np.std(d["replicate_w"], ddof=1) / sqrt(8)
                )
            self.assertGreater(r["comparison"]["d2_scattered_reduction_fraction"], 0.75)
            self.assertEqual(r["comparison"]["d1_unscattered_loss"]["power_w"], 0)

    def test_order_replay_maps_and_ledger(self):
        scene = experiment(True)
        settings = Settings(12, 3)
        r = trace(scene, settings)
        self.assertEqual(r, trace(Scene(scene.laser, tuple(reversed(scene.surfaces))), settings))
        self.assertEqual(json.loads(json.dumps(r, allow_nan=False)), r)
        self.assertEqual(r, trace(scene_from_snapshot(r["scene"]), Settings(**r["settings"])))
        self.assertEqual(len(set(r["scramble_seeds"])), settings.replicates)
        self.assertLess(max(map(abs, r["accounting"]["residual_w"])), 1e-14)
        self.assertAlmostEqual(sum(f["power_w"] for f in r["families"]), 1)
        self.assertGreater(sink(r, "absorb"), 0.009)
        self.assertAlmostEqual(
            sum(d["power_w"] for d in r["detectors"].values()), sink(r, "detect")
        )
        no_draw = trace(experiment(True, pixels=7), replace(settings, examples_per_family=0))
        self.assertTrue(all(not f["examples"] for f in no_draw["families"]))
        for name, d in r["detectors"].items():
            self.assertEqual(d["replicate_w"], no_draw["detectors"][name]["replicate_w"])
            self.assertAlmostEqual(np.sum(d["pixel_w"]), d["power_w"])
            families = [f for f in r["families"] if f["path"][-1]["component"] == name]
            self.assertAlmostEqual(
                sum(sum(f["pixel_w_by_index"].values()) for f in families), d["power_w"]
            )
            for layer in d["by_scatter_order"]:
                self.assertAlmostEqual(np.sum(layer["pixel_w"]), layer["power_w"])

    def test_source_and_surface_controls(self):
        scene = experiment(True)
        settings = Settings(12, 2)
        a = trace(scene, settings)
        b = trace(replace(scene, laser=replace(scene.laser, power_w=2)), settings)
        for family, scaled in zip(a["families"], b["families"]):
            self.assertEqual(2 * family["power_w"], scaled["power_w"])
        for name, det in a["detectors"].items():
            np.testing.assert_array_equal(
                np.array(det["pixel_w"]) * 2, b["detectors"][name]["pixel_w"]
            )
        off = trace(replace(scene, laser=replace(scene.laser, power_w=0)), settings)
        self.assertEqual(off["families"], [])
        self.assertEqual(sink(off, "detect"), 0)
        surfaces = tuple(
            replace(x, front=Face(0.99, 0)) if isinstance(x, Mirror) else x for x in scene.surfaces
        )
        no_diffuse = trace(Scene(scene.laser, surfaces), settings)
        self.assertEqual(no_diffuse["detectors"]["D2"]["power_w"], 0)
        self.assertIsNone(no_diffuse["detectors"]["D2"]["standard_error_w"])
        self.assertIn("extinction", str(no_diffuse["diagnostics"]))
        self.assertAlmostEqual(sink(no_diffuse, "absorb"), 0.01)

    def test_prescribed_transfer_stays_independent(self):
        scene = bench.demo()
        for s in (scene, replace(scene, beams=())):
            r = bench.analyse(s, order=12, seed=17)
            self.assertAlmostEqual(r["pairs"][0]["remaining_mw"] * 1e6, 105.142095, delta=0.001)
