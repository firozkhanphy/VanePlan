"""Independent geometrical limits, radiometry and scene regressions."""

import json
import math
import unittest
from dataclasses import replace

import numpy as np

from bench import (
    Beam,
    Bench,
    Disk,
    Plate,
    Source,
    analyse,
    clearance,
    demo,
    first_hit,
    frame,
    illuminate,
    read_scene,
    return_leg,
    sweep,
)


class Geometry(unittest.TestCase):
    def setUp(self):
        self.p = Plate("Stop", (0, 0, 0), outer=(8, 7), hole=(3, 2), thickness=2)

    def test_right_handed(self):
        for angles in [(0, 0, 0), (64, -32, 91), (135, 90, -18)]:
            f = frame(*angles)
            np.testing.assert_allclose(f.T @ f, np.eye(3), atol=1e-14)
            self.assertAlmostEqual(np.linalg.det(f), 1)

    def test_normal_segments(self):
        for opening in ("ellipse", "box"):
            p = replace(self.p, opening=opening)
            points = np.array(
                [[-5, 0, 0], [-5, 3, 0], [-5, 7, 0], [-5, 10, 0], [-5, 0, 2]]
            )
            np.testing.assert_allclose(
                first_hit(p, points, points + [10, 0, 0]),
                [np.inf, 0.4, 0.4, np.inf, 0.4],
            )
            self.assertTrue(math.isinf(first_hit(p, (-5, 4, 0), (-2, 4, 0))[0]))

    def test_side_wall_contact(self):
        for opening in ("ellipse", "box"):
            p = replace(self.p, opening=opening)
            # Starts inside the hole at the front face, strikes bore before leaving.
            self.assertAlmostEqual(first_hit(p, (-1, 0, 0), (1, 4, 0))[0], 0.75)
            self.assertAlmostEqual(first_hit(p, (0, 0, 0), (0, 0, 4))[0], 0.5)
            self.assertAlmostEqual(first_hit(p, (0, 10, 0), (0, -10, 0))[0], 0.1)
            self.assertEqual(first_hit(p, (0, 4, 0), (1, 0, 0))[0], 0)

    def test_zero_thickness_and_roll(self):
        p = replace(self.p, thickness=0)
        self.assertEqual(first_hit(p, (-1, 4, 0), (1, 4, 0))[0], 0.5)
        self.assertTrue(math.isinf(first_hit(p, (-1, 2.5, 0), (1, 2.5, 0))[0]))
        self.assertEqual(
            first_hit(replace(p, roll=90), (-1, 2.5, 0), (1, 2.5, 0))[0], 0.5
        )

    def test_solid_and_outer_corner(self):
        p = replace(self.p, outline="ellipse", opening="solid")
        self.assertTrue(math.isinf(first_hit(p, (-2, 7, 6), (2, 7, 6))[0]))
        self.assertAlmostEqual(first_hit(p, (-2, 0, 0), (2, 0, 0))[0], 0.25)

    def test_tilt_transform_and_reciprocity(self):
        rng = np.random.default_rng(311)
        start = rng.normal(size=(5000, 3)) * 7
        end = rng.normal(size=(5000, 3)) * 7
        moved = replace(self.p, center=(42, -17, 91), az=46, el=33, roll=72)
        a, b = [x @ self.p.axes @ moved.axes.T + moved.center for x in (start, end)]
        t = first_hit(moved, a, b)
        np.testing.assert_allclose(t, first_hit(self.p, start, end), atol=1e-11)
        np.testing.assert_array_equal(
            np.isfinite(t), np.isfinite(first_hit(moved, b, a))
        )

    def test_independent_thin_stop_projection(self):
        p = replace(self.p, az=32, thickness=0)
        ys = np.linspace(-10, 10, 111)
        z = 0.7
        # Intersect a horizontal ray at x=-y tan(az). Local u=y/cos(az).
        u = ys / math.cos(math.radians(32))
        expected = (abs(u) <= 8) & ((u / 3) ** 2 + (z / 2) ** 2 >= 1)
        a = np.column_stack([np.full(len(ys), -25), ys, np.full(len(ys), z)])
        np.testing.assert_array_equal(
            np.isfinite(first_hit(p, a, a + [50, 0, 0])), expected
        )

    def test_continuous_clearance(self):
        b = Beam("Signal", (-31, 0, 0), (23, 0, 0), waist=0.7, reserve=0)
        p = replace(self.p, hole=(3, 3))
        self.assertAlmostEqual(clearance(b, p), 3 - b.envelope(32), delta=0.003)
        self.assertLess(clearance(replace(b, start=(-31, 3, 0), end=(23, 3, 0)), p), 0)
        self.assertGreater(
            clearance(replace(b, start=(-31, 20, 0), end=(23, 20, 0)), p), 0
        )

    def test_tilt_and_thickness_reduce_margin(self):
        b = Beam("Signal", (-30, 0, 0), (30, 0, 0), waist=0.65)
        p = replace(self.p, hole=(3, 3), az=45, thickness=0)
        self.assertAlmostEqual(
            clearance(b, p), 3 / math.sqrt(2) - b.envelope(30), delta=0.003
        )
        self.assertLess(clearance(b, replace(p, thickness=2)), 0)

    def test_return_path(self):
        b = Beam("Laser", (0, 0, 0), (40, 0, 0), pointing_mrad=0.35)
        rev = return_leg(b, (0, 5, 0), 7)
        np.testing.assert_allclose(rev.start, [40, 5, 0])
        np.testing.assert_allclose(rev.end, [0, 5, 0])
        self.assertAlmostEqual(rev.envelope(8), b.envelope(55))
        with self.assertRaises(ValueError):
            return_leg(b, (1, 0, 0))


class Transfer(unittest.TestCase):
    def setUp(self):
        self.src = Source("Patch", (0, 0, 0), radius=0, power_mw=2.0)
        self.rec = Disk("Port", (20, 0, 0), az=180, radius=4)
        self.scene = Bench(sources=(self.src,), receivers=(self.rec,))

    def test_closed_form_disk(self):
        result = analyse(self.scene, 14)["pairs"][0]
        self.assertAlmostEqual(result["bare_mw"], 2 * 16 / (400 + 16), places=8)
        self.assertEqual(result["transmission"], 1)

    def test_annulus_quadrature(self):
        p = Plate("Ring", (10, 0, 0), hole=(1, 1), thickness=0)
        pair = analyse(replace(self.scene, plates=(p,)), 14)["pairs"][0]
        self.assertAlmostEqual(pair["remaining_mw"], 2 * 4 / (400 + 4), places=7)

    def test_nearest_blocker_conservation(self):
        p = Plate("Closer", (5, 0, 0), opening="solid")
        q = Plate("Farther", (15, 0, 0), opening="solid")
        pair = analyse(replace(self.scene, plates=(q, p)))["pairs"][0]
        self.assertEqual(pair["blocked_mw"]["Farther"], 0.0)
        self.assertEqual(pair["blocked_mw"]["Closer"], pair["bare_mw"])
        self.assertEqual(pair["remaining_mw"], 0.0)

    def test_face_direction_and_disabling(self):
        scene = replace(self.scene, receivers=(replace(self.rec, az=0),))
        self.assertIsNone(analyse(scene)["pairs"][0]["transmission"])
        self.assertEqual(
            analyse(replace(scene, sources=(replace(self.src, enabled=False),)))[
                "pairs"
            ],
            [],
        )
        with self.assertRaises(ValueError):
            illuminate(self.src, replace(self.rec, center=(3, 0, 0)))

    def test_aggregate_sweep_and_clearance(self):
        d = demo()
        d = replace(d, sources=d.sources + (replace(d.sources[0], name="Second"),))
        rows = sweep(d, 0, [-50, 0, 20])
        self.assertFalse(rows[-1]["clear"])
        self.assertTrue(rows[0]["clear"])
        row = next(r for r in rows if r["degrees"] == 20)
        self.assertAlmostEqual(
            row["remaining_mw"], sum(p["remaining_mw"] for p in analyse(d)["pairs"])
        )
        self.assertAlmostEqual(row["margin_mm"], analyse(d)["min_margin_mm"])

    def test_equal_area_comparison(self):
        from bench import apply_candidate

        d = demo()
        rows = sweep(d, 0, [15], [0.95, 1.05], order=9, compare=True)
        self.assertEqual(len(rows), 6)
        for row in rows:
            p = apply_candidate(d.plates[0], row)
            area = (4 if p.opening == "box" else math.pi) * math.prod(p.hole)
            self.assertAlmostEqual(area, 50 * math.pi * row["scale"] ** 2)
            result = analyse(replace(d, plates=(p,)), 9)
            self.assertAlmostEqual(
                row["remaining_mw"], result["pairs"][0]["remaining_mw"]
            )
            self.assertAlmostEqual(row["margin_mm"], result["min_margin_mm"])

    def test_two_receivers(self):
        d = demo()
        d = replace(d, receivers=d.receivers + (replace(d.receivers[0], name="B"),))
        self.assertEqual(len(analyse(d)["pairs"]), 2)
        with self.assertRaises(ValueError):
            sweep(d, 0, [0])

    def test_serialization_and_migration(self):
        d = demo()
        r = read_scene(json.loads(d.json()))
        self.assertEqual(r.json(), d.json())
        self.assertEqual(analyse(r), analyse(d))
        v2 = read_scene({"design": {}, "layout": [[75.0, 7.0], [220.0, 7.0]]})
        self.assertEqual(v2.plates[-1].center, (220, 0, 0))
        self.assertEqual(v2.plates[0].hole, (7.0, 7.0))
        self.assertEqual(v2.beams[0].length, 320.0)

    def test_invalid_scenes(self):
        for data in [
            {"schema": "unknown"},
            {"design": {}},
            {"schema": "vaneplan.bench/1", "unknown": 1},
        ]:
            with self.assertRaises(ValueError):
                read_scene(data)
        with self.assertRaises(ValueError):
            replace(self.src, center=(math.nan, 0, 0))
        with self.assertRaises(ValueError):
            Bench(sources=(self.src, self.src))
        with self.assertRaises(ValueError):
            Plate(
                "Bad",
                (0, 0, 0),
                outline="ellipse",
                opening="box",
                outer=(2, 2),
                hole=(1.9, 1.9),
            )
        with self.assertRaises(ValueError):
            sweep(demo(), 0, range(999))


if __name__ == "__main__":
    unittest.main()
