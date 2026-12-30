"""Focused finite-segment intersection tests and independent exact references."""

import math
import unittest
import warnings
from dataclasses import replace
from decimal import Decimal, localcontext
from fractions import Fraction

import numpy as np

from bench import Plate, first_hit


def _ref_a4_decimal(a, b, r):
    """Independent high-precision Decimal.from_float reference for unrotated circle plate."""
    D = Decimal
    with localcontext() as ctx:
        ctx.prec = 100
        u0, v0 = D.from_float(float(a[1])), D.from_float(float(a[2]))
        du = D.from_float(float(b[1])) - u0
        dv = D.from_float(float(b[2])) - v0
        rr = D.from_float(float(r))
        qa = du * du + dv * dv
        qb = u0 * du + v0 * dv
        qc = u0 * u0 + v0 * v0 - rr * rr
        disc = qb * qb - qa * qc
        if disc < 0:
            return math.inf
        t_lo = (-qb - disc.sqrt()) / qa
        t_hi = (-qb + disc.sqrt()) / qa
        if t_hi < 0 or t_lo > 1:
            return math.inf
        return float(max(D(0), t_lo))


class FiniteSegmentIntersections(unittest.TestCase):
    def setUp(self):
        self.p_ell = Plate("E", (0, 0, 0), outer=(8, 7), hole=(3, 2), thickness=2)
        self.p_box = Plate(
            "B", (0, 0, 0), outline="box", outer=(8, 7), opening="box", hole=(3, 2), thickness=2
        )
        self.p_solid = Plate("S", (0, 0, 0), outer=(8, 7), opening="solid", thickness=2)

    def test_ordinary_face_entry_and_exit(self):
        for p in (self.p_ell, self.p_box, self.p_solid):
            # Enters front face at x = -1 (t = 0.4), exits back face at x = +1 (t = 0.6).
            t_fwd = first_hit(p, (-5, 4, 0), (5, 4, 0))[0]
            t_rev = first_hit(p, (5, 4, 0), (-5, 4, 0))[0]
            self.assertAlmostEqual(t_fwd, 0.4, places=14)
            self.assertAlmostEqual(t_rev, 0.4, places=14)
            # Through a finite material interval [0.4, 0.6], first hits sum to 0.8 < 1.
            self.assertLess(t_fwd + t_rev, 1.0)
            # Misses outside finite outline.
            self.assertTrue(math.isinf(first_hit(p, (-5, 10, 0), (5, 10, 0))[0]))
            self.assertTrue(math.isinf(first_hit(p, (-5, 0, 10), (5, 0, 10))[0]))

    def test_through_opening_and_bore_wall_strike(self):
        for p in (self.p_ell, self.p_box):
            # Clean pass through opening interior.
            self.assertTrue(math.isinf(first_hit(p, (-5, 1.5, 0.5), (5, 1.5, 0.5))[0]))
            # Enters opening at x = -1 (t = 0.5), strikes bore wall u = 3 at t = 0.75.
            t_fwd = first_hit(p, (-1, 0, 0), (1, 4, 0))[0]
            t_rev = first_hit(p, (1, 4, 0), (-1, 0, 0))[0]
            self.assertAlmostEqual(t_fwd, 0.75, places=14)
            self.assertEqual(t_rev, 0.0)  # reverse starts outside bore, inside plate slab

    def test_exact_exit_rim_fixtures_1_and_2(self):
        # Fixture 1: exit rim at t = 2/3.
        p1 = Plate("P", (0, 0, 0), hole=(3, 3))
        a1, b1 = (-3, -5, 0), (3, 7, 0)
        self.assertEqual(first_hit(p1, a1, b1)[0], float(Fraction(2, 3)))
        self.assertEqual(first_hit(p1, b1, a1)[0], float(Fraction(1, 3)))

        # Fixture 2: exit rim at t = 3/4.
        p2 = Plate("P", (0, 0, 0), hole=(5, 5))
        a2, b2 = (-2, -4, 0), (2, 8, 0)
        self.assertEqual(first_hit(p2, a2, b2)[0], float(Fraction(3, 4)))
        self.assertEqual(first_hit(p2, b2, a2)[0], float(Fraction(1, 4)))

        # Box equivalent exit rim at exact t = 3/4.
        p2b = replace(p2, opening="box")
        self.assertEqual(first_hit(p2b, a2, b2)[0], float(Fraction(3, 4)))
        self.assertEqual(first_hit(p2b, b2, a2)[0], float(Fraction(1, 4)))

    def test_exact_rim_outer_edge_and_tangency(self):
        # Exact bore rim parallel to axis counts as material.
        self.assertAlmostEqual(first_hit(self.p_ell, (-5, 3, 0), (5, 3, 0))[0], 0.4, places=14)
        self.assertAlmostEqual(first_hit(self.p_box, (-5, 3, 0), (5, 3, 0))[0], 0.4, places=14)
        # Exact outer edge counts as material.
        self.assertAlmostEqual(first_hit(self.p_solid, (-5, 8, 0), (5, 8, 0))[0], 0.4, places=14)
        self.assertAlmostEqual(first_hit(self.p_solid, (-5, 0, 7), (5, 0, 7))[0], 0.4, places=14)
        # Tangency to outer elliptical boundary counts as hit at t = 0.5.
        p_eo = Plate("EO", (0, 0, 0), outline="ellipse", opening="solid", outer=(4, 2), thickness=2)
        self.assertAlmostEqual(first_hit(p_eo, (0, -4, 2), (0, 4, 2))[0], 0.5, places=14)
        self.assertAlmostEqual(first_hit(p_eo, (0, 4, -2), (0, 4, 2))[0], 0.5, places=14)
        # Line tangent to the elliptical hole rim at (u=0, v=2) stays outside the open hole,
        # so it hits material at the front face (t = 0.4) — and starting at (0, 2) hits at t = 0.0.
        self.assertAlmostEqual(first_hit(self.p_ell, (-5, 0, 2), (5, 0, 2))[0], 0.4, places=14)
        self.assertEqual(first_hit(self.p_ell, (0, 0, 2), (0, 4, 2))[0], 0.0)
        # Just outside outer ellipse (by 1e-12 mm) misses.
        self.assertTrue(math.isinf(first_hit(p_eo, (0, -4, 2 + 1e-12), (0, 4, 2 + 1e-12))[0]))

    def test_a4_extreme_scale_grazing_ellipse(self):
        p = Plate("p", (0, 0, 0), outline="ellipse", opening="solid", outer=(0.0001, 0.0001))
        a = (0, 10000000.0, -9999999.999858579)
        b = (0, -10000000.0, 10000000.000141421)
        ref_fwd = _ref_a4_decimal(a, b, 0.0001)
        ref_rev = _ref_a4_decimal(b, a, 0.0001)
        self.assertTrue(math.isfinite(ref_fwd) and math.isfinite(ref_rev))
        got_fwd = first_hit(p, a, b)[0]
        got_rev = first_hit(p, b, a)[0]
        self.assertAlmostEqual(got_fwd, ref_fwd, places=13)
        self.assertAlmostEqual(got_rev, ref_rev, places=13)

    def test_zero_thickness_coplanar_and_endpoints(self):
        p0 = replace(self.p_ell, thickness=0)
        # Coplanar segment crossing material hits at t = 0.2 (starts at u = 5, outer u = 8).
        self.assertAlmostEqual(first_hit(p0, (0, 10, 0), (0, 0, 0))[0], 0.2, places=14)
        # Coplanar segment strictly inside opening misses.
        self.assertTrue(math.isinf(first_hit(p0, (0, -2, 0), (0, 2, 0))[0]))
        # Coplanar segment outside outline misses.
        self.assertTrue(math.isinf(first_hit(p0, (0, 9, 0), (0, 12, 0))[0]))
        # Segment starting inside material returns 0.0.
        self.assertEqual(first_hit(self.p_ell, (0, 5, 0), (0, 6, 0))[0], 0.0)
        # Zero-length segments in material, hole, and outside.
        self.assertEqual(first_hit(self.p_ell, (0, 5, 0), (0, 5, 0))[0], 0.0)
        self.assertTrue(math.isinf(first_hit(self.p_ell, (0, 0, 0), (0, 0, 0))[0]))
        self.assertTrue(math.isinf(first_hit(self.p_ell, (5, 0, 0), (5, 0, 0))[0]))
        # Exact endpoint contacts at t = 0 and t = 1.
        self.assertEqual(first_hit(p0, (0, 4, 0), (5, 4, 0))[0], 0.0)
        self.assertEqual(first_hit(p0, (5, 4, 0), (0, 4, 0))[0], 1.0)
        self.assertEqual(first_hit(self.p_solid, (-5, 4, 0), (-1, 4, 0))[0], 1.0)
        self.assertEqual(first_hit(self.p_solid, (-1, 4, 0), (-5, 4, 0))[0], 0.0)

    def test_near_parallel_entry_and_citardauq_stability(self):
        # Near-parallel ray entering front face x = 1 from outside and crossing at t = 0.8.
        p_unit = Plate("P", (0, 0, 0), opening="solid", outer=(2, 2), thickness=2)
        for pwr in (20, 47, 50):
            h = 2.0**-pwr
            a, b = (1.0 + h, -1.0, 0.0), (1.0 - h / 4.0, 1.0, 0.0)
            self.assertAlmostEqual(first_hit(p_unit, a, b)[0], 0.8, places=12)
            self.assertEqual(first_hit(p_unit, b, a)[0], 0.0)
        # Near-parallel ray barely above slab face misses.
        self.assertTrue(math.isinf(first_hit(self.p_solid, (1.0 + 1e-9, -1, 0), (1.0 + 1e-10, 1, 0))[0]))
        # Near-parallel elliptical outer entry at h = 2^-47 crosses at t = 0.8.
        p_eo = Plate("EO", (0, 0, 0), outline="ellipse", opening="solid", outer=(1, 1), thickness=2)
        h = 2.0**-47
        self.assertAlmostEqual(first_hit(p_eo, (0.0, 1.0 + h, 0.0), (0.0, 1.0 - h / 4.0, 0.0))[0], 0.8, places=12)
        self.assertEqual(first_hit(p_eo, (0.0, 1.0 - h / 4.0, 0.0), (0.0, 1.0 + h, 0.0))[0], 0.0)
        # Citardauq stability: ray starting just outside a small ellipse far along tangent.
        pe = Plate("CE", (0, 0, 0), outline="ellipse", opening="solid", outer=(1, 1), thickness=2)
        s_pt = (0.0, 1.0 + 1e-10, -1e6)
        e_pt = (0.0, 1.0 - 1e-10, 1e6)
        ref = _ref_a4_decimal(s_pt, e_pt, 1.0)
        got = first_hit(pe, s_pt, e_pt)[0]
        self.assertAlmostEqual(got, ref, places=14)
        self.assertEqual(math.isfinite(got), math.isfinite(first_hit(pe, e_pt, s_pt)[0]))

    def test_circular_aperture_roll_invariance(self):
        # Circular bore wall contact at t = 0.25 must be invariant under plate roll.
        for outline in ("box", "ellipse"):
            for angle in (0, 10, 15, 30, 35, 45, 60, 70, 75, 80, 85):
                p = Plate(
                    "P", (0, 0, 0), roll=angle, outline=outline, outer=(20, 20), hole=(3, 3), thickness=2
                )
                self.assertEqual(first_hit(p, (-2, 3, 0), (2, 3, 0))[0], 0.25)
                self.assertEqual(first_hit(p, (2, 3, 0), (-2, 3, 0))[0], 0.25)
            # Nearby genuinely interior/exterior rays at roll=15 stay distinct.
            p15 = Plate(
                "P", (0, 0, 0), roll=15, outline=outline, outer=(20, 20), hole=(3, 3), thickness=2
            )
            eps_y = 2.0**-50
            self.assertTrue(math.isinf(first_hit(p15, (-2, 3.0 - eps_y, 0), (2, 3.0 - eps_y, 0))[0]))
            self.assertEqual(first_hit(p15, (-2, 3.0 + eps_y, 0), (2, 3.0 + eps_y, 0))[0], 0.25)
        # Repeating slab exit fraction (Fixture 1: t = 2/3, rev = 1/3) under non-cardinal roll.
        for angle in (0, 10, 15, 25, 40, 50, 65, 80):
            p = Plate("P", (0, 0, 0), roll=angle, hole=(3, 3))
            self.assertEqual(first_hit(p, (-3, -5, 0), (3, 7, 0))[0], float(Fraction(2, 3)))
            self.assertEqual(first_hit(p, (3, 7, 0), (-3, -5, 0))[0], float(Fraction(1, 3)))
        # Other cardinal normals (0, 0, 1) and (0, 1, 0) plus circular outer wall under roll.
        for az, el, a, b in (
            (0, 90, (3, 0, -2), (3, 0, 2)),
            (90, 0, (3, -2, 0), (3, 2, 0)),
        ):
            for roll in (15, 75):
                p = Plate(
                    "P", (0, 0, 0), az=az, el=el, roll=roll, outline="box", outer=(20, 20), hole=(3, 3), thickness=2
                )
                self.assertEqual(first_hit(p, a, b)[0], 0.25)
                self.assertEqual(first_hit(p, b, a)[0], 0.25)
        p_og = Plate("OG", (0, 0, 0), roll=15, outline="ellipse", outer=(3, 3), hole=(2, 2), thickness=2)
        self.assertEqual(first_hit(p_og, (-2, 3, 0), (2, 3, 0))[0], 0.25)
        self.assertEqual(first_hit(p_og, (2, 3, 0), (-2, 3, 0))[0], 0.25)

    def test_outer_side_wall_entry_before_bore(self):
        # Segments entering through the outer side wall before reaching the bore must
        # report the earlier outer-wall contact rather than the upper slab endpoint.
        p = Plate("P", (0, 0, 0), outline="ellipse", outer=(20, 20), hole=(3, 3), thickness=2)
        a = (-2, 36, 0)
        self.assertAlmostEqual(first_hit(p, a, (1, 0, 0))[0], float(Fraction(4, 9)), places=15)
        self.assertAlmostEqual(first_hit(p, (1, 0, 0), a)[0], float(Fraction(1, 12)), places=15)
        self.assertAlmostEqual(first_hit(p, a, (1, 3, 0))[0], float(Fraction(16, 33)), places=15)
        self.assertEqual(first_hit(p, (1, 3, 0), a)[0], 0.0)

        # Rotated rectangular outline: roll=45 puts the outer edge at |y| = 10*sqrt(2) on z = 0.
        p_rot = Plate(
            "PR", (0, 0, 0), roll=45, outline="box", outer=(10, 10), hole=(3, 3), thickness=2
        )
        a_r = (-2, 30, 0)
        y_edge = 10.0 * math.sqrt(2.0)
        self.assertAlmostEqual(first_hit(p_rot, a_r, (1, 0, 0))[0], (30.0 - y_edge) / 30.0, places=14)
        self.assertAlmostEqual(first_hit(p_rot, (1, 0, 0), a_r)[0], 0.1, places=14)
        self.assertAlmostEqual(first_hit(p_rot, a_r, (1, 3, 0))[0], (30.0 - y_edge) / 27.0, places=14)
        self.assertEqual(first_hit(p_rot, (1, 3, 0), a_r)[0], 0.0)

    def test_zero_thickness_no_systematic_fallback(self):
        from unittest import mock
        import bench

        rng = np.random.default_rng(42)
        n = 4096
        a = rng.uniform(-15, 15, (n, 3))
        b = rng.uniform(-15, 15, (n, 3))
        a[:, 0] = -30
        b[:, 0] = 30
        p0 = Plate("P", (0, 0, 0), thickness=0)
        mid = 0.5 * (a + b)
        r_out = (mid[:, 1] / p0.outer[0]) ** 2 + (mid[:, 2] / p0.outer[1]) ** 2
        r_hole = (mid[:, 1] / p0.hole[0]) ** 2 + (mid[:, 2] / p0.hole[1]) ** 2
        ref = np.where((r_out <= 1.0) & (r_hole >= 1.0), 0.5, np.inf)
        orig = bench._exact_first_hit
        with mock.patch("bench._exact_first_hit", wraps=orig) as spy:
            got = first_hit(p0, a, b)
        self.assertEqual(spy.call_count, 0)
        self.assertEqual(int(np.isfinite(got).sum()), 2058)
        np.testing.assert_array_equal(got, ref)

    def test_rotation_translation_scale_and_reversal(self):
        # Exact 90° cardinal azimuth and roll puts hole semi-axis 3 along world Z (2 along X).
        p90 = replace(self.p_ell, az=90, roll=90, center=(10, -5, 3))
        self.assertTrue(math.isinf(first_hit(p90, (10, -10, 5.5), (10, 0, 5.5))[0]))
        self.assertAlmostEqual(first_hit(p90, (10, -10, 6.5), (10, 0, 6.5))[0], 0.4, places=14)
        # General rotated & translated plate preserves hit/miss reciprocity and scale invariance.
        base = Plate("R", (0, 0, 0), outer=(8, 7), hole=(3, 2), thickness=2)
        moved = replace(base, center=(42, -17, 91), az=46, el=33, roll=72)
        rng = np.random.default_rng(909)
        s_loc = rng.normal(size=(500, 3)) * 6.0
        e_loc = rng.normal(size=(500, 3)) * 6.0
        a_m = s_loc @ base.axes @ moved.axes.T + moved.center
        b_m = e_loc @ base.axes @ moved.axes.T + moved.center
        t_base = first_hit(base, s_loc, e_loc)
        t_moved = first_hit(moved, a_m, b_m)
        t_rev = first_hit(moved, b_m, a_m)
        np.testing.assert_allclose(t_moved, t_base, atol=1e-11)
        np.testing.assert_array_equal(np.isfinite(t_moved), np.isfinite(t_rev))

        # Scale invariance across 1e-4, 1, and 1e3.
        for scale in (1e-4, 1.0, 1e3):
            ps = Plate(
                "SC",
                (0, 0, 0),
                outer=(8 * scale, 7 * scale),
                hole=(3 * scale, 2 * scale),
                thickness=2 * scale,
            )
            t_s = first_hit(ps, s_loc * scale, e_loc * scale)
            np.testing.assert_allclose(t_s, t_base, atol=1e-12)

    def test_vectorized_matches_scalar_empty_and_no_warnings(self):
        rng = np.random.default_rng(2027)
        a = rng.uniform([-5, -10, -9], [5, 10, 9], (120, 3))
        b = rng.uniform([-5, -10, -9], [5, 10, 9], (120, 3))
        # Inject boundary/parallel/zero-length rays into the batch.
        special_a = np.array(
            [[-3, -5, 0], [-2, -4, 0], [-10, 0, 0], [0, 5, 0], [-5, 3, 0], [0, 9, 0]]
        )
        special_b = np.array(
            [[3, 7, 0], [2, 8, 0], [10, 0, 0], [0, 5, 0], [5, 3, 0], [0, 12, 0]]
        )
        a = np.vstack([a, special_a])
        b = np.vstack([b, special_b])
        p = Plate("MIX", (0, 0, 0), outer=(8, 7), hole=(3, 3), thickness=2)
        with warnings.catch_warnings(record=True) as ws:
            warnings.simplefilter("always", RuntimeWarning)
            batch = first_hit(p, a, b)
            indiv = np.array([first_hit(p, a[i], b[i])[0] for i in range(len(a))])
            empty = first_hit(p, np.empty((0, 3)), np.empty((0, 3)))
        self.assertEqual(len(ws), 0, [str(w.message) for w in ws])
        self.assertEqual(empty.shape, (0,))
        np.testing.assert_array_equal(batch, indiv)


if __name__ == "__main__":
    unittest.main()
