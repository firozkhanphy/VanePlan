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
    clearance_report,
    demo,
    ellipse_signed_distance,
    first_hit,
    frame,
    illuminate,
    read_scene,
    return_leg,
    sweep,
)


def _decimal_ellipse_sd(u, v, a, b):
    """Independent 60-digit Decimal Eberly bisection reference (no shared code)."""
    from decimal import Decimal, getcontext

    prev = getcontext().prec
    getcontext().prec = 60
    try:
        D = Decimal
        e0, e1 = D(str(a)), D(str(b))
        p, q = abs(D(str(u))), abs(D(str(v)))
        if e0 < e1:
            e0, e1 = e1, e0
            p, q = q, p
        if p == 0:
            return float(q - e1)
        if q == 0:
            c = (e0 * e0 - e1 * e1) / e0
            if p < c:
                x = (e0 * e0 * p) / (e0 * e0 - e1 * e1)
                y = e1 * (D(1) - (x / e0) ** 2).sqrt()
                return float(-((x - p) ** 2 + y * y).sqrt())
            return float(p - e0)
        a2, b2 = e0 * e0, e1 * e1
        g0 = (p / e0) ** 2 + (q / e1) ** 2 - 1
        if g0 == 0:
            return 0.0

        def g(t):
            return (e0 * p / (t + a2)) ** 2 + (e1 * q / (t + b2)) ** 2 - 1

        if g0 > 0:
            lo = D(0)
            hi = max(e0 * p, e1 * q)
            while g(hi) > 0:
                hi *= 2
        else:
            eps = e1 * q
            lo = -b2 + eps
            while g(lo) <= 0:
                eps /= 2
                lo = -b2 + eps
            hi = D(0)
        for _ in range(250):
            mid = (lo + hi) / 2
            if g(mid) > 0:
                lo = mid
            else:
                hi = mid
            if hi - lo <= D("1e-50") * (abs(mid) + b2):
                break
        t = (lo + hi) / 2
        x = a2 * p / (t + a2)
        y = b2 * q / (t + b2)
        dist = ((p - x) ** 2 + (q - y) ** 2).sqrt()
        return float(dist if g0 > 0 else -dist)
    finally:
        getcontext().prec = prev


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


class EllipseAndClearanceDiagnostics(unittest.TestCase):
    def test_ellipse_special_cases_and_symmetry(self):
        # Origin, axes, evolute cusp (a^2-b^2)/a = 7.5, vertices, and quadrants.
        semi = (10.0, 5.0)
        pts = np.array(
            [
                [0.0, 0.0],
                [0.0, 5.0],
                [0.0, -8.0],
                [5.0, 0.0],
                [7.5, 0.0],
                [7.5 - 1e-10, 0.0],
                [7.5 + 1e-10, 0.0],
                [10.0, 0.0],
                [-12.0, 0.0],
                [10.0, 5.0],
                [-10.0, 5.0],
                [-10.0, -5.0],
                [10.0, -5.0],
            ]
        )
        got, info = ellipse_signed_distance(pts, semi, return_info=True)
        self.assertTrue(info["converged"])
        self.assertEqual(info["unconverged_count"], 0)
        expected = [
            -5.0,
            0.0,
            3.0,
            -math.sqrt(50.0 / 3.0),
            -2.5,
            -2.5 - 1e-10,
            -2.5 + 1e-10,
            0.0,
            2.0,
        ]
        np.testing.assert_allclose(got[:9], expected, atol=1e-12)
        corner_ref = _decimal_ellipse_sd(10.0, 5.0, 10.0, 5.0)
        np.testing.assert_allclose(got[9:], [corner_ref] * 4, rtol=1e-13, atol=1e-13)
        # Swapped axes agree identically.
        swapped = ellipse_signed_distance(pts[:, ::-1], semi[::-1])
        np.testing.assert_allclose(swapped, got, rtol=1e-14, atol=1e-14)
        # Circle fast path matches analytic hypot(u, v) - R.
        circle = ellipse_signed_distance(pts, (6.0, 6.0))
        np.testing.assert_allclose(
            circle, np.hypot(pts[:, 0], pts[:, 1]) - 6.0, atol=1e-14
        )
        # Empty input returns empty array cleanly.
        empty, einfo = ellipse_signed_distance(np.empty((0, 2)), semi, return_info=True)
        self.assertEqual(empty.shape, (0,))
        self.assertTrue(einfo["converged"])

    def test_ellipse_decimal_reference_high_eccentricity_and_near_boundary(self):
        cases = [
            (10.0, 5.0, (5.0, 0.0)),
            (10.0, 5.0, (7.5, 1e-10)),
            (10.0, 10.0 - 1e-10, (7.0, 7.0)),
            (100.0, 1.0, (50.0, 0.5)),
            (1e4, 1.0, (9999.0, 1e-4)),
            (1e6, 1.0, (1e6 * 0.6, 0.8 + 1e-9)),
            (1e6, 1.0, (1e6 * 0.6, 0.8 - 1e-9)),
            (1e7, 0.01, (-4269755.623855632, -0.009042620577722656)),
            (1e7, 0.01, (-3390230.2875691243, 0.009407780747734771)),
            (1e-5, 3.7e-6, (1e-8, 1e-8)),
            (1.0, 1e-12, (1.0 - 1e-10, 1e-22)),
            (1.0, 1.0 - 1e-12, (1.0 - 1e-6, 1e-12)),
        ]
        for a, b, (u, v) in cases:
            got, info = ellipse_signed_distance([[u, v]], (a, b), return_info=True)
            self.assertTrue(info["converged"], (a, b, u, v))
            ref = _decimal_ellipse_sd(u, v, a, b)
            tol = max(abs(ref) * 1e-9, max(a, b) * 1e-12)
            self.assertLessEqual(abs(float(got[0]) - ref), tol, (a, b, u, v, got[0], ref))

    def test_ellipse_bound_direction_and_lipschitz(self):
        from bench import _ellipse_lower_bound

        rng = np.random.default_rng(2026)
        semi = (12.0, 3.0)
        ths = rng.uniform(0.0, 2.0 * math.pi, 400)
        scales = rng.uniform(0.05, 2.5, 400)
        pts = np.column_stack([semi[0] * scales * np.cos(ths), semi[1] * scales * np.sin(ths)])
        exact, info = ellipse_signed_distance(pts, semi, return_info=True)
        self.assertTrue(info["converged"])
        lb = _ellipse_lower_bound(pts, semi)
        norm = np.hypot(pts[:, 0] / semi[0], pts[:, 1] / semi[1])
        # Outside: exact >= bound; inside: exact <= bound (more negative inside).
        self.assertTrue(np.all(exact[norm > 1.0] >= lb[norm > 1.0] - 1e-12))
        self.assertTrue(np.all(exact[norm < 1.0] <= lb[norm < 1.0] + 1e-12))
        # 1-Lipschitz property between paired samples.
        step_dist = np.linalg.norm(pts[:200] - pts[200:], axis=1)
        self.assertTrue(np.all(np.abs(exact[:200] - exact[200:]) <= step_dist + 1e-11))

    def test_ellipse_invalid_and_unconverged_fallback(self):
        from bench import _ellipse_lower_bound

        with self.assertRaises(ValueError):
            ellipse_signed_distance([1.0, 2.0], (2.0, 1.0))
        with self.assertRaises(ValueError):
            ellipse_signed_distance([[1.0, math.nan]], (2.0, 1.0))
        with self.assertRaises(ValueError):
            ellipse_signed_distance([[1.0, 2.0]], (0.0, 1.0))
        with self.assertRaises(ValueError):
            ellipse_signed_distance([[1.0, 2.0]], (2.0, 1.0), max_iter=-1)
        # max_iter=0 forces unconverged fallback to finite inscribed-ball bound.
        pts = np.array([[5.0, 1.0], [12.0, 3.0]])
        got, info = ellipse_signed_distance(pts, (10.0, 5.0), max_iter=0, return_info=True)
        self.assertFalse(info["converged"])
        self.assertEqual(info["unconverged_count"], 2)
        np.testing.assert_allclose(got, _ellipse_lower_bound(pts, (10.0, 5.0)))

        d = demo()
        off_axis = replace(d.beams[1], start=(260, 3, 1), end=(0, 3, 1))
        cr = clearance_report(off_axis, d.plates[0], ellipse_max_iter=0)
        self.assertFalse(cr.converged)
        self.assertFalse(cr.ellipse_converged)
        self.assertEqual(cr.stop_reason, "ellipse_unconverged")
        self.assertEqual(cr.geometry_bound, "conservative_ellipse_fallback")
        self.assertEqual(cr.status, "unresolved")
        self.assertIsNone(cr.upper_bound_mm)
        self.assertIsNone(cr.gap_mm)
        self.assertTrue(math.isfinite(cr.lower_bound_mm))

    def test_case_05_and_all_57_elliptical_sweep_candidates(self):
        d = demo()
        base = d.plates[0]
        # Historical v0.3.0 Case 05 (-35 deg, scale 1.0) is actually clear with exact ellipse distance.
        p35 = replace(base, az=-35)
        r35_out = clearance_report(d.beams[0], p35)
        r35_ret = clearance_report(d.beams[1], p35)
        self.assertEqual(r35_out.status, "clear")
        self.assertEqual(r35_ret.status, "clear")
        self.assertEqual(r35_ret.axis_contact, "separated")
        self.assertIs(r35_ret.axis_intersects, False)
        self.assertAlmostEqual(r35_ret.lower_bound_mm, 0.59879, delta=0.002)
        self.assertAlmostEqual(r35_ret.upper_bound_mm, 0.60078, delta=0.002)
        self.assertTrue(r35_ret.converged)

        # Reselected Case 05 (-45 deg, scale 1.0): Outbound breaches reserve only;
        # Return breaches alignment envelope while centred Gaussian contour stays clear.
        p45 = replace(base, az=-45)
        r45_out = clearance_report(d.beams[0], p45)
        r45_ret = clearance_report(d.beams[1], p45)
        self.assertEqual(r45_out.status, "reserve_exceeded")
        self.assertEqual(r45_out.reserved_status, "violated")
        self.assertEqual(r45_out.alignment_status, "clear")
        self.assertEqual(r45_out.gaussian_status, "clear")
        self.assertEqual(r45_ret.status, "alignment_violation")
        self.assertEqual(r45_ret.reserved_status, "violated")
        self.assertEqual(r45_ret.alignment_status, "violated")
        self.assertEqual(r45_ret.gaussian_status, "clear")
        self.assertAlmostEqual(r45_ret.gaussian_upper_bound_mm, 0.331124, delta=0.002)
        self.assertAlmostEqual(r45_ret.alignment_upper_bound_mm, -0.057076, delta=0.002)
        self.assertAlmostEqual(r45_ret.upper_bound_mm, -0.207076, delta=0.002)
        self.assertIs(r45_ret.axis_intersects, False)

        # Independently verify all 57 elliptical candidates and shape clear counts.
        rows = sweep(d, 0, range(-45, 46, 5), [0.95, 1.0, 1.05], order=9, compare=True)
        self.assertEqual(sum(r["clear"] for r in rows), 111)
        self.assertEqual(sum(r["clear"] for r in rows if r["shape"] == "ellipse"), 51)
        self.assertEqual(sum(r["clear"] for r in rows if r["shape"] == "circle"), 17)
        self.assertEqual(sum(r["clear"] for r in rows if r["shape"] == "box"), 43)
        ell_rows = [r for r in rows if r["shape"] == "ellipse"]
        self.assertEqual(len(ell_rows), 57)
        for row in ell_rows:
            p = replace(base, az=row["degrees"], hole=(row["half_u_mm"], row["half_v_mm"]))
            self.assertEqual(row["clear"], row["clearance_status"] == "clear")
            self.assertTrue(row["clearance_converged"])
            indep_min = math.inf
            for beam in d.beams:
                start = (np.asarray(beam.start, float) - p.center) @ p.axes
                direction = (np.asarray(beam.end, float) - beam.start) @ p.axes / beam.length
                t_mid = -start[2] / direction[2]
                ss = np.linspace(max(0.0, t_mid - 10.0), min(beam.length, t_mid + 10.0), 401)
                for s_val in ss:
                    pt = start + s_val * direction
                    h_d = -_decimal_ellipse_sd(float(pt[0]), float(pt[1]), p.hole[0], p.hole[1])
                    dz = max(0.0, abs(float(pt[2])) - p.thickness / 2.0)
                    dist = math.hypot(max(0.0, h_d), dz)
                    indep_min = min(indep_min, dist - float(beam.envelope(s_val)))
            self.assertLessEqual(row["margin_mm"], indep_min + 1e-10)
            self.assertGreaterEqual(row["margin_mm"], indep_min - 0.005)
            if abs(indep_min) > 0.005:
                self.assertEqual(row["clear"], indep_min >= 0.0, (row, indep_min))

    def test_review_reproduction_probes_and_contact_cases(self):
        from bench import _segment_plate_contact

        p = Plate("p", (0, 0, 0), opening="solid", outer=(2, 2), thickness=2)
        # 1. Exact Euclidean exterior box corner distance = hypot(3, 4) = 5 mm.
        corner = Beam("b", (-0.5, 5, 6), (0.5, 5, 6))
        expected_corner = 5.0 - float(corner.envelope(1.0))
        rc = clearance_report(corner, p)
        self.assertEqual(rc.geometry_bound, "exact_plate_distance")
        self.assertEqual(rc.axis_distance_mm, 5.0)
        self.assertLessEqual(rc.lower_bound_mm, expected_corner)
        self.assertGreaterEqual(rc.upper_bound_mm, expected_corner)
        self.assertEqual(rc.status, "clear")

        # 2. Non-power-of-two max_points=5 must never allocate > 5 active points.
        rb = clearance_report(corner, p, max_points=5)
        self.assertLessEqual(rb.max_active_points, 5)
        self.assertEqual(rb.stop_reason, "max_points")
        self.assertFalse(rb.converged)
        self.assertLessEqual(rb.lower_bound_mm, expected_corner)
        self.assertGreaterEqual(rb.upper_bound_mm, expected_corner)

        # 3. Independent full-segment axis contact for zero and thin plates.
        ax = Beam("b", (-1, 0, 0), (2, 0, 0))
        for thickness in (0.0, 0.0005):
            rc_hit = clearance_report(ax, replace(p, thickness=thickness))
            self.assertEqual(rc_hit.axis_contact, "contact")
            self.assertIs(rc_hit.axis_intersects, True)
            self.assertEqual(rc_hit.status, "axis_contact")
            self.assertEqual(rc_hit.gaussian_status, "violated")

        # Additional contact predicates: endpoint, bore wall, parallel, separated, rim ambiguity.
        self.assertEqual(
            _segment_plate_contact(Beam("b", (0, 0, 0), (1, 0, 0)), replace(p, thickness=0)),
            "contact",
        )
        self.assertEqual(
            _segment_plate_contact(
                Beam("b", (-1, 0, 0), (1, 4, 0)),
                Plate("q", (0, 0, 0), outer=(8, 7), hole=(3, 2), thickness=2),
            ),
            "contact",
        )
        self.assertEqual(
            _segment_plate_contact(
                Beam("b", (-5, 1, 0), (5, 1, 0)),
                Plate("q", (0, 0, 0), outer=(8, 7), opening="box", hole=(3, 2), thickness=2),
            ),
            "separated",
        )
        self.assertEqual(
            _segment_plate_contact(Beam("b", (0, -1, 0), (0, 1, 0)), replace(p, thickness=0)),
            "contact",
        )
        self.assertEqual(
            _segment_plate_contact(Beam("b", (-5, 0, 0), (-1.01, 0, 0)), p),
            "separated",
        )
        # Rim contact within float rounding surfaces ambiguity instead of claiming separated.
        self.assertIn(
            _segment_plate_contact(Beam("b", (-1, 2, 0), (1, 2, 0)), replace(p, thickness=0)),
            ("contact", "unresolved"),
        )

        # 4. Alignment witness at -1e-8 mm: must not claim reserve-only failure at 0.002 mm precision.
        y = 2.0 + math.sqrt(-math.log(1e-6) / 2.0) - 1e-8
        leg = Beam("b", (-1, y, 0), (2, y, 0), waist_s=1.0)
        ra = clearance_report(leg, replace(p, thickness=0))
        self.assertEqual(ra.reserved_status, "violated")
        self.assertEqual(ra.alignment_status, "unresolved")
        self.assertEqual(ra.status, "reserve_exceeded_alignment_unresolved")
        self.assertLess(ra.alignment_lower_bound_mm, 0.0)
        self.assertGreaterEqual(ra.alignment_upper_bound_mm, 0.0)

        # 5. Broad plate (1e8 mm) cancellation stress test: must not falsely clear.
        big = Plate("broad", (0, -1e8, 0), opening="solid", outer=(1e8, 2))
        y_edge = 2.778260883878466
        edge = Beam("leg", (0, y_edge, 0), (0, y_edge + 3, 0))
        rs = clearance_report(edge, big, precision=5e-10)
        self.assertNotEqual(rs.status, "clear")
        self.assertFalse(rs.converged)
        self.assertEqual(rs.stop_reason, "roundoff_limit")
        self.assertEqual(rs.reserved_status, "unresolved")
        self.assertEqual(rs.alignment_status, "clear")
        self.assertLessEqual(rs.lower_bound_mm, y_edge - float(edge.envelope(0.0)))
        self.assertGreaterEqual(rs.upper_bound_mm, y_edge - float(edge.envelope(0.0)))

        # 6. PR #4 A4 extreme-scale ellipse tangent: contact must not falsely claim separated.
        a4_p = Plate("p", (0, 0, 0), outline="ellipse", opening="solid", outer=(0.0001, 0.0001))
        a4_b = Beam("b", (0, 10000000.0, -9999999.999858579), (0, -10000000.0, 10000000.000141421))
        r_a4 = clearance_report(a4_b, a4_p)
        self.assertEqual(r_a4.axis_contact, "unresolved")
        self.assertIsNone(r_a4.axis_intersects)
        self.assertEqual(r_a4.status, "gaussian_violation")

        # 7. Near-parallel slab crossing must never report definite separation.
        for h in (2.0**-20, 2.0**-50):
            a = (1.0 + h, -1.0, 0.0)
            b = (1.0 - h / 4.0, 1.0, 0.0)
            for s, e in ((a, b), (b, a)):
                r_np = clearance_report(Beam("B", s, e), p)
                if h == 2.0**-20:
                    self.assertEqual(r_np.axis_contact, "contact")
                    self.assertIs(r_np.axis_intersects, True)
                    self.assertEqual(r_np.status, "axis_contact")
                else:
                    self.assertIn(r_np.axis_contact, ("contact", "unresolved"))
                    self.assertNotEqual(r_np.axis_contact, "separated")
                    self.assertIsNot(r_np.axis_intersects, False)
        # Genuinely separated near-parallel segment outside the slab remains separated.
        r_sep = clearance_report(
            Beam("B", (1.0 + 1e-6, -1.0, 0.0), (1.0 + 1e-6 + 2.0**-54, 1.0, 0.0)), p
        )
        self.assertEqual(r_sep.axis_contact, "separated")
        self.assertIs(r_sep.axis_intersects, False)

    def test_circle_box_solid_and_unresolved_diagnostics(self):
        b = Beam("Signal", (-30, 0, 0), (30, 0, 0), waist=0.65, reserve=0.15)
        # Circle exact check.
        p_cir = Plate("Circle", (0, 0, 0), az=45, hole=(3, 3), thickness=0)
        r_cir = clearance_report(b, p_cir)
        self.assertEqual(r_cir.geometry_bound, "exact_plate_distance")
        self.assertAlmostEqual(
            r_cir.lower_bound_mm, 3 / math.sqrt(2) - b.envelope(30), delta=0.003
        )
        # Box opening exact inside check (rotated by 90 deg roll).
        p_box = Plate("Slot", (0, 0, 0), roll=90, opening="box", hole=(4, 2.5), thickness=2)
        r_box = clearance_report(b, p_box)
        self.assertEqual(r_box.geometry_bound, "exact_plate_distance")
        self.assertAlmostEqual(r_box.lower_bound_mm, 2.5 - b.envelope(30), delta=0.003)
        # Beam passing outside a box outer corner uses exact Euclidean hypot distance.
        p_outer = Plate("Tab", (0, 0, 0), outline="box", outer=(5, 5), opening="solid", thickness=0)
        env_mid = float(b.envelope(30))
        d_gap = env_mid * 0.85
        b_corner = replace(
            b, start=(-30, 5 + d_gap, 5 + d_gap), end=(30, 5 + d_gap, 5 + d_gap)
        )
        r_corner = clearance_report(b_corner, p_outer)
        self.assertEqual(r_corner.geometry_bound, "exact_plate_distance")
        self.assertEqual(r_corner.status, "clear")
        self.assertAlmostEqual(
            r_corner.upper_bound_mm, math.sqrt(2) * d_gap - env_mid, delta=0.003
        )
        # Direct hit on solid plate flags axis_intersects=True and axis_contact.
        r_hit = clearance_report(b, p_outer)
        self.assertIs(r_hit.axis_intersects, True)
        self.assertEqual(r_hit.axis_contact, "contact")
        self.assertEqual(r_hit.status, "axis_contact")
        # Forced max_points stop near boundary reports unresolved and not converged.
        d = demo()
        p_edge = replace(d.plates[0], az=-43)
        r_unres = clearance_report(d.beams[1], p_edge, max_points=4)
        self.assertFalse(r_unres.converged)
        self.assertLessEqual(r_unres.max_active_points, 4)
        self.assertEqual(r_unres.stop_reason, "max_points")
        self.assertEqual(r_unres.status, "unresolved")
        # Forced max_depth=1 stops unresolved without crashing.
        r_depth = clearance_report(d.beams[1], p_edge, max_depth=1)
        self.assertFalse(r_depth.converged)
        self.assertEqual(r_depth.stop_reason, "max_depth")
        self.assertEqual(r_depth.status, "unresolved")
        # Coarse precision straddling zero reports converged=True yet status="unresolved".
        r_straddle = clearance_report(d.beams[1], replace(d.plates[0], az=-40), precision=1.0)
        self.assertTrue(r_straddle.converged)
        self.assertEqual(r_straddle.stop_reason, "precision")
        self.assertEqual(r_straddle.status, "unresolved")
        self.assertLess(r_straddle.lower_bound_mm, 0.0)
        self.assertGreaterEqual(r_straddle.upper_bound_mm, 0.0)
        # analyse() checks include diagnostics and remain strictly finite JSON.
        res = analyse(d, order=8)
        self.assertEqual(res["clearance_status"], "clear")
        for key in (
            "status",
            "reserved_status",
            "alignment_status",
            "gaussian_status",
            "axis_contact",
            "converged",
            "gap_mm",
            "roundoff_bound_mm",
            "subdivision_bound_mm",
        ):
            self.assertIn(key, res["checks"][0])
        json.dumps(res, allow_nan=False)

    def test_rolled_elevated_invariance_and_fixed_power(self):
        base_p = Plate("p", (0, 0, 0), outer=(12, 8), opening="ellipse", hole=(6, 3), thickness=2)
        base_b = Beam("b", (-30, 1.5, 0.5), (30, 1.5, 0.5), waist=0.7, pointing_mrad=0.3)
        moved_p = replace(base_p, center=(42, -17, 91), az=46, el=33, roll=72)
        a_m = (np.asarray(base_b.start) @ base_p.axes @ moved_p.axes.T + moved_p.center).tolist()
        b_m = (np.asarray(base_b.end) @ base_p.axes @ moved_p.axes.T + moved_p.center).tolist()
        moved_b = replace(base_b, start=a_m, end=b_m)
        cr0 = clearance_report(base_b, base_p)
        cr1 = clearance_report(moved_b, moved_p)
        self.assertEqual(cr0.status, "clear")
        self.assertEqual(cr1.status, "clear")
        self.assertAlmostEqual(cr0.lower_bound_mm, cr1.lower_bound_mm, places=10)
        self.assertAlmostEqual(cr0.upper_bound_mm, cr1.upper_bound_mm, places=10)
        self.assertAlmostEqual(cr0.gaussian_lower_bound_mm, cr1.gaussian_lower_bound_mm, places=10)
        self.assertEqual(cr0.axis_contact, cr1.axis_contact)
        # Fixed-geometry power invariance against VALIDATION.md demo baseline (order 16, seed 17).
        d = demo()
        p35 = replace(d, plates=(replace(d.plates[0], az=-35),))
        r_pair = analyse(p35, order=16, seed=17)["pairs"][0]
        self.assertAlmostEqual(r_pair["bare_mw"] * 1e6, 475.367, delta=0.05)
        self.assertAlmostEqual(r_pair["remaining_mw"] * 1e6, 8.624, delta=0.05)


if __name__ == "__main__":
    unittest.main()
