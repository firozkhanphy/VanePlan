"""Tests for parametric axisymmetric baffles, intersections, distances, clearance and schema."""

import json
import math
import unittest
import warnings
from dataclasses import replace
from fractions import Fraction
from unittest import mock

import numpy as np

import baffle_profile as bp
from baffle_profile import (
    NORMAL_EDGE,
    NORMAL_INTERIOR,
    NORMAL_NONE,
    NORMAL_SMOOTH,
    PROFILE_SCHEMA,
    REGION_BACK_FACE,
    REGION_BORE_BASE,
    REGION_FRONT_FACE,
    REGION_INTERIOR,
    REGION_MISS,
    REGION_OUTER_WALL,
    AxisymmetricProfile,
    ProfileBaffle,
    intersect_profile,
    profile_distance,
    profile_first_hit,
    segment_profile_contact,
)
from bench import (
    SCHEMA,
    SCHEMA_PROFILES,
    Beam,
    Bench,
    Disk,
    Plate,
    Source,
    analyse,
    clearance,
    clearance_report,
    first_hit,
    illuminate,
    read_scene,
    sweep,
)


def _oracle_profile_hit_dense(baffle: ProfileBaffle, a_w, b_w, steps: int = 2000):
    """Independent point-sampling oracle over t in [0, 1] for sanity cross-checks."""
    a = np.asarray(a_w, dtype=float)
    b = np.asarray(b_w, dtype=float)
    ts = np.linspace(0.0, 1.0, steps)
    pts = a[None, :] + ts[:, None] * (b - a)[None, :]
    loc = (pts - np.asarray(baffle.center, dtype=float)) @ baffle.axes
    z = loc[:, 2]
    rho = np.hypot(loc[:, 0], loc[:, 1])
    prof = baffle.profile
    zs = np.array([s[0] for s in prof.stations])
    rs = np.array([s[1] for s in prof.stations])
    in_z = (z >= prof.z_min) & (z <= prof.z_max)
    r_in = np.interp(np.clip(z, prof.z_min, prof.z_max), zs, rs)
    inside = in_z & (rho >= r_in) & (rho <= prof.outer_radius)
    idx = np.flatnonzero(inside)
    return float(ts[idx[0]]) if idx.size else math.inf


class ProfileValidationAndMetadata(unittest.TestCase):
    def test_constructors_and_metadata(self):
        cyl = AxisymmetricProfile.cylinder(20, 2, 4)
        self.assertEqual(cyl.stations, ((-2.0, 2.0), (2.0, 2.0)))
        self.assertTrue(cyl.is_centered)
        self.assertEqual(cyl.thickness, 4.0)
        self.assertEqual(cyl.segment_count, 1)
        self.assertEqual(cyl.regions()[3].kind, "bore_cylinder")

        cone = AxisymmetricProfile.cone(20, 2, 4, 4)
        self.assertEqual(cone.stations, ((-2.0, 2.0), (2.0, 4.0)))
        self.assertEqual(cone.regions()[3].kind, "bore_cone")
        self.assertAlmostEqual(cone.regions()[3].slope, 0.5)
        self.assertAlmostEqual(cone.bore_radius(0.0), 3.0)
        np.testing.assert_allclose(cone.bore_radius([-2.0, 0.0, 2.0]), [2.0, 3.0, 4.0])

        sb = AxisymmetricProfile.single_bevel(20, 2, 4, 4, bevel_length=1.5, side="back")
        self.assertEqual(sb.stations, ((-2.0, 2.0), (0.5, 2.0), (2.0, 4.0)))
        sf = AxisymmetricProfile.single_bevel(20, 2, 4, 4, bevel_length=1.5, side="front")
        self.assertEqual(sf.stations, ((-2.0, 4.0), (-0.5, 2.0), (2.0, 2.0)))

        db = AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)
        self.assertEqual(db.stations, ((-2.0, 4.0), (-0.25, 2.0), (0.25, 2.0), (2.0, 4.0)))
        self.assertEqual(db.segment_count, 3)

        ke = AxisymmetricProfile.knife_edge(20, 2, 4, 4, edge_thickness=0.2)
        self.assertEqual(ke.stations, ((-2.0, 4.0), (-0.1, 2.0), (0.1, 2.0), (2.0, 4.0)))
        ke_sharp = AxisymmetricProfile.knife_edge(20, 2, 4, 4, edge_thickness=0.0)
        self.assertEqual(ke_sharp.stations, ((-2.0, 4.0), (0.0, 2.0), (2.0, 4.0)))

        shifted = AxisymmetricProfile.custom(15, [(0, 2), (2, 3), (4, 3)])
        self.assertFalse(shifted.is_centered)
        self.assertEqual(shifted.centered().stations, ((-2.0, 2.0), (0.0, 3.0), (2.0, 3.0)))
        self.assertEqual(len(db.meridional_polygon()), 6)
        self.assertEqual(db.bounds_local(), ((-20.0, -20.0, -2.0), (20.0, 20.0, 2.0)))

        mesh = db.tessellate(radial_segments=24)
        self.assertEqual(mesh["vertices"].shape[1], 3)
        self.assertEqual(mesh["faces"].shape[1], 3)
        self.assertEqual(len(mesh["region_ids"]), len(mesh["faces"]))
        self.assertFalse(mesh["provenance"]["analysis_authoritative"])
        np.testing.assert_allclose(np.linalg.norm(mesh["face_normals"], axis=1), 1.0, atol=1e-12)

    def test_validation_rejects_invalid_inputs(self):
        bad_cases = [
            lambda: AxisymmetricProfile(0, [(-1, 0.5), (1, 0.5)]),
            lambda: AxisymmetricProfile(-5, [(-1, 1), (1, 1)]),
            lambda: AxisymmetricProfile(math.nan, [(-1, 1), (1, 1)]),
            lambda: AxisymmetricProfile(math.inf, [(-1, 1), (1, 1)]),
            lambda: AxisymmetricProfile(True, [(-1, 1), (1, 1)]),
            lambda: AxisymmetricProfile(2e8, [(-1, 1), (1, 1)]),
            lambda: AxisymmetricProfile(20, [(-1, 2)]),  # < 2 stations
            lambda: AxisymmetricProfile(20, [(0, 2), (0, 4)]),  # vertical step / zero thickness
            lambda: AxisymmetricProfile(20, [(1, 2), (-1, 2)]),  # decreasing z
            lambda: AxisymmetricProfile(20, [(-2, 2), (0, 2), (0, 3), (2, 3)]),  # duplicate z
            lambda: AxisymmetricProfile(20, [(-1, 0), (1, 2)]),  # zero bore radius
            lambda: AxisymmetricProfile(20, [(-1, -1), (1, 2)]),  # negative bore radius
            lambda: AxisymmetricProfile(20, [(-1, 20), (1, 2)]),  # bore == outer
            lambda: AxisymmetricProfile(20, [(-1, 21), (1, 2)]),  # bore > outer
            lambda: AxisymmetricProfile.cylinder(20, 2, 0),
            lambda: AxisymmetricProfile.cylinder(20, 2, -2),
            lambda: AxisymmetricProfile.single_bevel(20, 2, 4, 4, side="left"),
            lambda: AxisymmetricProfile.single_bevel(20, 2, 4, 4, bevel_length=5),
            lambda: AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=4),
            lambda: AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, front_bevel_length=1, back_bevel_length=1),
            lambda: AxisymmetricProfile.knife_edge(20, 2, 4, 4, edge_thickness=-0.1),
            lambda: AxisymmetricProfile.from_dict({"schema": "wrong/1", "outer_radius": 20, "stations": [[-1, 2], [1, 2]]}),
            lambda: AxisymmetricProfile.from_dict({"schema": PROFILE_SCHEMA, "outer_radius": 20, "stations": [[-1, 2], [1, 2]], "extra": 1}),
        ]
        for fn in bad_cases:
            with self.assertRaises((ValueError, TypeError)):
                fn()

        cone = AxisymmetricProfile.cone(20, 2, 4, 4)
        with self.assertRaises(ValueError):
            cone.bore_radius(-2.1)
        with self.assertRaises(ValueError):
            cone.bore_radius(2.1)
        with self.assertRaises(ValueError):
            cone.tessellate(radial_segments=4)
        with self.assertRaises(ValueError):
            ProfileBaffle("", (0, 0, 0), cone)
        with self.assertRaises(ValueError):
            ProfileBaffle("B", (0, 0, 0), cone, enabled=1)
        with self.assertRaises(TypeError):
            ProfileBaffle("B", (0, 0, 0), "not_a_profile")


class ProfilePhysicsAndEquivalence(unittest.TestCase):
    def test_cylindrical_equivalence_with_plate(self):
        R, r, t = 20.0, 4.0, 4.0
        prof = AxisymmetricProfile.cylinder(R, r, t)
        baf = ProfileBaffle("CylBaf", (10, -3, 2), prof, az=17, el=-9, roll=31)
        plt = Plate(
            "CylPlt",
            (10, -3, 2),
            az=17,
            el=-9,
            roll=31,
            outline="ellipse",
            outer=(R, R),
            opening="ellipse",
            hole=(r, r),
            thickness=t,
        )
        rng = np.random.default_rng(1234)
        a = rng.uniform([-10, -25, -25], [30, 25, 25], (1024, 3))
        b = rng.uniform([-10, -25, -25], [30, 25, 25], (1024, 3))
        tb = first_hit(baf, a, b)
        tp = first_hit(plt, a, b)
        np.testing.assert_array_equal(np.isfinite(tb), np.isfinite(tp))
        hits = np.isfinite(tb)
        np.testing.assert_allclose(tb[hits], tp[hits], atol=1e-12, rtol=1e-12)

        # Clearance comparison against equivalent circular Plate.
        beam = Beam("B", (-20, -2, 1.5), (40, -1, 2.2), waist=0.7, waist_s=30, offset=0.1, pointing_mrad=0.2)
        cr_b = clearance_report(beam, baf)
        cr_p = clearance_report(beam, plt)
        self.assertEqual(cr_b.status, cr_p.status)
        self.assertEqual(cr_b.axis_contact, cr_p.axis_contact)
        self.assertEqual(cr_b.geometry_bound, "exact_profile_distance")
        self.assertAlmostEqual(cr_b.lower_bound_mm, cr_p.lower_bound_mm, places=4)
        self.assertAlmostEqual(cr_b.gaussian_lower_bound_mm, cr_p.gaussian_lower_bound_mm, places=4)
        self.assertEqual(clearance(beam, baf), cr_b.lower_bound_mm)

        # Direct optical power equivalence.
        src = Source("S", (-10, 0, 2), radius=2, power_mw=1.0)
        rec = Disk("R", (30, 0, 2), az=180, radius=2)
        res_b = analyse(Bench((beam,), (), (src,), (rec,), (baf,)), order=10, seed=17)
        res_p = analyse(Bench((beam,), (plt,), (src,), (rec,)), order=10, seed=17)
        self.assertEqual(res_b["pairs"][0]["visible_samples"], res_p["pairs"][0]["visible_samples"])
        self.assertAlmostEqual(res_b["pairs"][0]["remaining_mw"], res_p["pairs"][0]["remaining_mw"], places=14)

    def test_conical_wall_hit_and_euclidean_distance(self):
        # Section 7B & 7C reference fixture: (-2, 2) -> (+2, 4), R = 20.
        cone = AxisymmetricProfile.cone(20, 2, 4, 4)
        b_cone = ProfileBaffle("Cone", (0, 0, 0), cone)
        # Default normal +X: local (u, v, z) = world (y, z, x).
        fwd = intersect_profile(b_cone, (3, 3, 0), (-3, 3, 0))
        rev = intersect_profile(b_cone, (-3, 3, 0), (3, 3, 0))
        self.assertEqual(fwd.t[0], 0.5)
        self.assertEqual(fwd.region_names[fwd.region_id[0]], "bore_0")
        self.assertEqual(fwd.segment_index[0], 0)
        self.assertEqual(fwd.normal_kind[0], NORMAL_SMOOTH)
        inv_n = 1.0 / math.sqrt(1.25)
        np.testing.assert_allclose(fwd.normal_local[0], [-inv_n, 0.0, 0.5 * inv_n], atol=1e-14)
        np.testing.assert_allclose(fwd.normal_world[0], [0.5 * inv_n, -inv_n, 0.0], atol=1e-14)

        self.assertAlmostEqual(rev.t[0], float(Fraction(1, 6)), places=15)
        self.assertEqual(rev.region_names[rev.region_id[0]], "front_face")
        self.assertEqual(rev.segment_index[0], -1)
        self.assertEqual(rev.normal_kind[0], NORMAL_SMOOTH)
        np.testing.assert_allclose(rev.normal_local[0], [0.0, 0.0, -1.0], atol=1e-15)

        # Euclidean distance at z = 0, rho = 2 -> 1 / sqrt(1 + 0.5^2).
        d_res = profile_distance(b_cone, (0, 2, 0))
        self.assertAlmostEqual(d_res.distance_mm[0], 1.0 / math.sqrt(1.25), places=14)
        self.assertAlmostEqual(d_res.signed_distance_mm[0], 1.0 / math.sqrt(1.25), places=14)
        self.assertFalse(d_res.inside_material[0])
        self.assertEqual(d_res.region_names[d_res.region_id[0]], "bore_0")
        self.assertEqual(d_res.segment_index[0], 0)
        np.testing.assert_allclose(d_res.closest_zr[0], [-0.4, 2.8], atol=1e-14)

        # Check front face, back face, outer wall, and interior point distances.
        d_front = profile_distance(b_cone, (-5, 10, 0))
        self.assertAlmostEqual(d_front.distance_mm[0], 3.0, places=14)
        self.assertEqual(d_front.region_names[d_front.region_id[0]], "front_face")
        d_back = profile_distance(b_cone, (5, 10, 0))
        self.assertAlmostEqual(d_back.distance_mm[0], 3.0, places=14)
        self.assertEqual(d_back.region_names[d_back.region_id[0]], "back_face")
        d_out = profile_distance(b_cone, (0, 23, 0))
        self.assertAlmostEqual(d_out.distance_mm[0], 3.0, places=14)
        self.assertEqual(d_out.region_names[d_out.region_id[0]], "outer_wall")
        d_in = profile_distance(b_cone, (0, 10, 0))
        self.assertEqual(d_in.distance_mm[0], 0.0)
        self.assertTrue(d_in.inside_material[0])
        self.assertLess(d_in.signed_distance_mm[0], 0.0)

    def test_corners_lands_edges_and_special_rays(self):
        # Double bevel with 0.5 mm cylindrical land: (-2, 4), (-0.25, 2), (0.25, 2), (2, 4).
        db = AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)
        b_db = ProfileBaffle("DB", (0, 0, 0), db)

        # Distance to cylindrical land midpoint.
        d_land = profile_distance(b_db, (0, 1.5, 0))
        self.assertAlmostEqual(d_land.distance_mm[0], 0.5, places=14)
        self.assertEqual(d_land.region_names[d_land.region_id[0]], "bore_1")
        self.assertEqual(d_land.segment_index[0], 1)

        # Distance to internal corner (-0.25, 2) from a point in its normal fan.
        d_corner = profile_distance(b_db, (-0.3, 1.5, 0))
        self.assertAlmostEqual(d_corner.distance_mm[0], math.hypot(0.05, 0.5), places=14)
        self.assertTrue(d_corner.is_corner_tie[0])
        self.assertEqual(d_corner.region_id[0], -1)

        # Exact outer corner tie (-2, 20).
        d_out_corner = profile_distance(b_db, (-3, 21, 0))
        self.assertAlmostEqual(d_out_corner.distance_mm[0], math.sqrt(2.0), places=14)
        self.assertTrue(d_out_corner.is_corner_tie[0])

        # Exact ray hitting internal transition vertex (-0.25, 2) -> ambiguous edge normal.
        r_edge = intersect_profile(b_db, (-0.25, 0, 0), (-0.25, 4, 0))
        self.assertEqual(r_edge.t[0], 0.5)
        self.assertEqual(r_edge.normal_kind[0], NORMAL_EDGE)
        self.assertTrue(np.all(np.isnan(r_edge.normal_local[0])))

        # Ray entering front bevel opening at rho=3 strikes bore_0 (expanding/contracting transition).
        r_b0 = intersect_profile(b_db, (-3, 3, 0), (3, 3, 0))
        # bore_0 goes (-2, 4) -> (-0.25, 2); rho=3 hits z = -1.125 -> t = (-1.125 - (-3))/6 = 1.875/6 = 5/16.
        self.assertAlmostEqual(r_b0.t[0], 5.0 / 16.0, places=14)
        self.assertEqual(r_b0.region_names[r_b0.region_id[0]], "bore_0")

        # Ray starting strictly inside material returns t=0 with REGION_INTERIOR / NORMAL_INTERIOR.
        r_int = intersect_profile(b_db, (0, 10, 0), (0, 12, 0))
        self.assertEqual(r_int.t[0], 0.0)
        self.assertEqual(r_int.region_id[0], REGION_INTERIOR)
        self.assertEqual(r_int.normal_kind[0], NORMAL_INTERIOR)
        self.assertTrue(np.all(np.isnan(r_int.normal_local[0])))

        # Ray passing cleanly through open bore returns inf / REGION_MISS / NORMAL_NONE.
        r_miss = intersect_profile(b_db, (-5, 1, 0), (5, 1, 0))
        self.assertTrue(math.isinf(r_miss.t[0]))
        self.assertFalse(r_miss.hit[0])
        self.assertEqual(r_miss.region_id[0], REGION_MISS)
        self.assertEqual(r_miss.normal_kind[0], NORMAL_NONE)

        # Ray entering bore_0 opening at (-2, 0) clears bore_0 (rho=1.944 < 2 at z=-0.25)
        # and strikes the cylindrical land bore_1 at rho=2 (t=0.8).
        r_cross = intersect_profile(b_db, (-2, 0.0, 0), (0.25, 2.5, 0))
        self.assertTrue(r_cross.hit[0])
        self.assertAlmostEqual(r_cross.t[0], 0.8, places=14)
        self.assertEqual(r_cross.region_names[r_cross.region_id[0]], "bore_1")

        # Ray hitting outer wall, front face, back face, zero-length segments, and endpoint contacts.
        self.assertEqual(intersect_profile(b_db, (0, 25, 0), (0, 15, 0)).region_id[0], REGION_OUTER_WALL)
        self.assertEqual(intersect_profile(b_db, (5, 10, 0), (-5, 10, 0)).region_id[0], REGION_BACK_FACE)
        self.assertEqual(intersect_profile(b_db, (0, 10, 0), (0, 10, 0)).t[0], 0.0)
        self.assertTrue(math.isinf(intersect_profile(b_db, (0, 0, 0), (0, 0, 0)).t[0]))
        self.assertEqual(intersect_profile(b_db, (-5, 10, 0), (-2, 10, 0)).t[0], 1.0)
        self.assertEqual(intersect_profile(b_db, (-2, 10, 0), (-5, 10, 0)).t[0], 0.0)

        # Parallel ray strictly along cone generator (A == 0): (-2, 2) -> (2, 4).
        b_cone = ProfileBaffle("C", (0, 0, 0), AxisymmetricProfile.cone(20, 2, 4, 4))
        r_gen = intersect_profile(b_cone, (-2, 2, 0), (2, 4, 0))
        self.assertEqual(r_gen.t[0], 0.0)
        self.assertEqual(r_gen.normal_kind[0], NORMAL_EDGE)

        # Parallel to cone generator, strictly inside bore (miss).
        self.assertTrue(math.isinf(first_hit(b_cone, (-2, 1.5, 0), (2, 3.5, 0))[0]))

        # Tangent to outer cylindrical wall at (z=0, y=20, w=0) hits smoothly at t = 0.5.
        r_otan = intersect_profile(b_cone, (0, 20, -25), (0, 20, 25))
        self.assertEqual(r_otan.t[0], 0.5)
        self.assertEqual(r_otan.region_names[r_otan.region_id[0]], "outer_wall")
        self.assertEqual(r_otan.normal_kind[0], NORMAL_SMOOTH)
        # Line tangent to conical bore wall at (z=0, y=3, w=0) stays in solid material:
        # starting at (0, 3, -5) (rho=sqrt(34)>3) returns t=0.0; starting on the rim hits bore_0.
        self.assertEqual(intersect_profile(b_cone, (0, 3, -5), (0, 3, 5)).t[0], 0.0)
        r_btan = intersect_profile(b_cone, (0, 3, 0), (0, 3, 5))
        self.assertEqual(r_btan.t[0], 0.0)
        self.assertEqual(r_btan.region_names[r_btan.region_id[0]], "bore_0")
        self.assertEqual(r_btan.normal_kind[0], NORMAL_SMOOTH)

    def test_rigid_transforms_roll_invariance_and_oracle(self):
        prof = AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)
        base = ProfileBaffle("Base", (0, 0, 0), prof)
        moved = ProfileBaffle("Moved", (37, -14, 52), prof, az=41, el=-27, roll=68)

        # Cardinal-normal roll invariance on bore wall (analogous to PR #7 Issue 1).
        for az, el, a, b in (
            (0, 0, (-2, 2, 0), (2, 2, 0)),
            (0, 90, (2, 0, -2), (2, 0, 2)),
            (90, 0, (2, -2, 0), (2, 2, 0)),
        ):
            for roll in (0, 10, 15, 35, 45, 75, 85):
                br = ProfileBaffle("R", (0, 0, 0), AxisymmetricProfile.cylinder(20, 2, 4), az=az, el=el, roll=roll)
                self.assertEqual(first_hit(br, a, b)[0], 0.0)
                self.assertEqual(first_hit(br, b, a)[0], 0.0)

        rng = np.random.default_rng(77)
        s_loc = rng.normal(size=(300, 3)) * 10.0
        e_loc = rng.normal(size=(300, 3)) * 10.0
        a_m = s_loc @ base.axes @ moved.axes.T + moved.center
        b_m = e_loc @ base.axes @ moved.axes.T + moved.center

        t_base = first_hit(base, s_loc, e_loc)
        t_moved = first_hit(moved, a_m, b_m)
        t_rev = first_hit(moved, b_m, a_m)
        np.testing.assert_allclose(t_moved, t_base, atol=1e-11)
        np.testing.assert_array_equal(np.isfinite(t_moved), np.isfinite(t_rev))

        d_base = profile_distance(base, s_loc).distance_mm
        d_moved = profile_distance(moved, a_m).distance_mm
        np.testing.assert_allclose(d_moved, d_base, atol=1e-11)

        # Cross-check smooth normals are unit vectors and match an independent dense oracle.
        hit_res = intersect_profile(moved, a_m, b_m)
        smooth = hit_res.normal_kind == NORMAL_SMOOTH
        np.testing.assert_allclose(np.linalg.norm(hit_res.normal_world[smooth], axis=1), 1.0, atol=1e-12)
        for j in range(40):
            t_or = _oracle_profile_hit_dense(base, s_loc[j], e_loc[j], steps=4000)
            if math.isfinite(t_base[j]) and math.isfinite(t_or):
                self.assertLessEqual(t_base[j], t_or + 1e-10)
                self.assertAlmostEqual(t_base[j], t_or, delta=1e-3)
            elif math.isinf(t_base[j]):
                self.assertTrue(math.isinf(t_or))

        # Vectorized vs scalar parity, empty batch, and zero RuntimeWarnings.
        with warnings.catch_warnings(record=True) as ws:
            warnings.simplefilter("always", RuntimeWarning)
            indiv = np.array([profile_first_hit(base, s_loc[i], e_loc[i])[0] for i in range(50)])
            batch = profile_first_hit(base, s_loc[:50], e_loc[:50])
            empty = intersect_profile(base, np.empty((0, 3)), np.empty((0, 3)))
        self.assertEqual(len(ws), 0, [str(w.message) for w in ws])
        self.assertEqual(empty.t.shape, (0,))
        np.testing.assert_array_equal(batch, indiv)

    def test_local_normal_matches_component_frame_with_roll(self):
        # Acceptance reproduction: rolled cardinal cone bore contact.
        cone = AxisymmetricProfile(20, ((-2, 2), (2, 4)))
        inv_n = 1.0 / math.sqrt(1.25)
        p90 = ProfileBaffle("Cone", (0, 0, 0), cone, roll=90)
        r = intersect_profile(p90, (3, 3, 0), (-3, 3, 0))
        self.assertEqual(r.t[0], 0.5)
        self.assertEqual(r.normal_kind[0], NORMAL_SMOOTH)
        np.testing.assert_allclose(r.normal_world[0], [0.5 * inv_n, -inv_n, 0.0], atol=1e-12)
        np.testing.assert_allclose(r.normal_local[0], [0.0, inv_n, 0.5 * inv_n], atol=1e-12)
        np.testing.assert_allclose(r.normal_local[0], r.normal_world[0] @ p90.axes, atol=1e-14)

        # Verify both vectorized fast path and exact fallback across rolled cardinal poses,
        # covering bore cone, bore cylinder, outer wall, faces, on-surface starts, edges,
        # strict interior starts, and misses.
        db = AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)
        orig_exact = bp._exact_profile_hit
        poses = (
            (0, 0, 0),
            (0, 0, 90),
            (0, 0, 180),
            (0, 0, 270),
            (0, 0, 15),
            (90, 90, 0),
            (0, 90, 37),
            (90, 0, 45),
            (180, 0, 90),
            (0, -90, 60),
        )
        # Canonical rays in the unrotated world frame (u, v, z) = (y, z, x).
        local_starts = np.array(
            [
                [3.0, 3.0, 0.0],     # smooth bore cone (vectorized)
                [-3.0, 3.0, 0.0],    # smooth front face (vectorized)
                [3.0, 10.0, 0.0],    # smooth back face (vectorized)
                [0.0, 25.0, 0.0],    # smooth outer wall (vectorized)
                [0.0, 20.0, -25.0],  # outer wall tangent (exact fallback)
                [0.0, 3.0, 0.0],     # start exactly on bore cone (exact fallback)
                [-2.0, 2.0, 0.0],    # edge vertex (NORMAL_EDGE -> NaN)
                [0.0, 10.0, 0.0],    # strict interior start (NORMAL_INTERIOR -> NaN)
                [-5.0, 1.0, 0.0],    # clean miss (NORMAL_NONE -> NaN)
            ]
        )
        local_ends = np.array(
            [
                [-3.0, 3.0, 0.0],
                [3.0, 3.0, 0.0],
                [-3.0, 10.0, 0.0],
                [0.0, 15.0, 0.0],
                [0.0, 20.0, 25.0],
                [0.0, 3.0, 5.0],
                [2.0, 4.0, 0.0],
                [0.0, 12.0, 0.0],
                [5.0, 1.0, 0.0],
            ]
        )
        # Also include a bore cylinder hit on the double bevel.
        ref_p = ProfileBaffle("Ref", (0, 0, 0), cone)
        ref_res = intersect_profile(ref_p, local_starts, local_ends)

        for az, el, roll in poses:
            baf = ProfileBaffle("RC", (0, 0, 0), cone, az=az, el=el, roll=roll)
            # Build world rays that share the same physical orientation relative to the
            # component normal (ignoring roll) to test roll invariance of t and normal_world.
            n_int = bp._cardinal_normal(az, el)
            n_basis = bp._axisymmetric_basis_for_cardinal_normal(n_int)
            a_w = local_starts @ ref_p.axes @ n_basis.T
            b_w = local_ends @ ref_p.axes @ n_basis.T
            with mock.patch("baffle_profile._exact_profile_hit", wraps=orig_exact) as spy:
                res = intersect_profile(baf, a_w, b_w)
            self.assertGreater(spy.call_count, 0)
            np.testing.assert_allclose(res.t, ref_res.t, atol=1e-13)
            np.testing.assert_array_equal(res.normal_kind, ref_res.normal_kind)
            smooth = res.normal_kind == NORMAL_SMOOTH
            non_smooth = ~smooth
            self.assertTrue(np.any(smooth))
            self.assertTrue(np.any(res.normal_kind == NORMAL_EDGE))
            self.assertTrue(np.any(res.normal_kind == NORMAL_INTERIOR))
            self.assertTrue(np.any(res.normal_kind == NORMAL_NONE))
            np.testing.assert_allclose(
                res.normal_local[smooth], res.normal_world[smooth] @ baf.axes, atol=1e-13
            )
            np.testing.assert_allclose(
                res.normal_world[smooth], res.normal_local[smooth] @ baf.axes.T, atol=1e-13
            )
            self.assertTrue(np.all(np.isnan(res.normal_local[non_smooth])))
            self.assertTrue(np.all(np.isnan(res.normal_world[non_smooth])))

        # Smooth bore-cylinder start and hit on rolled double bevel (roll=90).
        db90 = ProfileBaffle("DB90", (0, 0, 0), db, roll=90)
        r_cyl = intersect_profile(db90, [[-2.0, 0.0, 0.0], [0.0, 2.0, 0.0]], [[0.25, 2.5, 0.0], [0.0, 2.0, 3.0]])
        self.assertTrue(np.all(r_cyl.normal_kind == NORMAL_SMOOTH))
        np.testing.assert_allclose(
            r_cyl.normal_local, r_cyl.normal_world @ db90.axes, atol=1e-13
        )
        np.testing.assert_allclose(r_cyl.normal_local[1], [0.0, 1.0, 0.0], atol=1e-13)

    def test_clearance_states_on_profile_baffle(self):
        cone = AxisymmetricProfile.cone(20, 2, 4, 4)
        b_cone = ProfileBaffle("Cone", (0, 0, 0), cone)
        # Clear beam through center of conical bore (min radius 2 mm).
        beam_ok = Beam("OK", (-10, 0, 0), (10, 0, 0), waist=0.3, waist_s=10, tail_ppm=100.0, reserve=0.1)
        cr_ok = clearance_report(beam_ok, b_cone)
        self.assertEqual(cr_ok.status, "clear")
        self.assertEqual(cr_ok.axis_contact, "separated")
        self.assertFalse(cr_ok.axis_intersects)
        self.assertTrue(cr_ok.converged)
        self.assertEqual(cr_ok.geometry_bound, "exact_profile_distance")
        self.assertGreater(cr_ok.lower_bound_mm, 0.0)
        self.assertLessEqual(cr_ok.lower_bound_mm, cr_ok.alignment_lower_bound_mm + 1e-12)
        self.assertLessEqual(cr_ok.alignment_lower_bound_mm, cr_ok.gaussian_lower_bound_mm + 1e-12)

        # Axis contact on conical wall.
        beam_hit = Beam("Hit", (3, 3, 0), (-3, 3, 0), waist=0.3, waist_s=3)
        cr_hit = clearance_report(beam_hit, b_cone)
        self.assertEqual(cr_hit.status, "axis_contact")
        self.assertEqual(cr_hit.axis_contact, "contact")
        self.assertTrue(cr_hit.axis_intersects)

        # Reserve exceeded (Gaussian & alignment clear, reserved negative).
        beam_res = Beam("Res", (-10, 0, 0), (10, 0, 0), waist=0.3, waist_s=10, tail_ppm=100.0, reserve=1.6)
        cr_res = clearance_report(beam_res, b_cone)
        self.assertEqual(cr_res.status, "reserve_exceeded")
        self.assertEqual(cr_res.alignment_status, "clear")
        self.assertEqual(cr_res.reserved_status, "violated")

        # Non-cardinal grazing reports contact or unresolved (never falsely separated).
        b_tilt = ProfileBaffle("Tilt", (0, 0, 0), cone, az=23, el=11, roll=17)
        a_l = np.array([3.0, 3.0, 0.0]) @ b_tilt.axes.T
        b_l = np.array([-3.0, 3.0, 0.0]) @ b_tilt.axes.T
        self.assertIn(segment_profile_contact(b_tilt, a_l, b_l), ("contact", "unresolved"))


class OpticalBenchmarkAndSchema(unittest.TestCase):
    def test_section_8_optical_benchmark(self):
        src = Source("S", (-10, 6, 0), radius=2, power_mw=1)
        rec = Disk("R", (10, -2, 0), az=180, radius=2)
        a, b, w = illuminate(src, rec, order=12, seed=17)
        cases = (
            (AxisymmetricProfile.cylinder(20, 2, 4), 469, 0.86297055998),
            (AxisymmetricProfile.cone(20, 2, 4, 4), 469, 0.86297055998),
            (AxisymmetricProfile.cone(20, 4, 2, 4), 3240, 5.785212843),
            (AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5), 1549, 2.789890269),
        )
        orig = bp._exact_profile_hit
        for prof, exp_n, exp_uw in cases:
            baf = ProfileBaffle("B", (0, 0, 0), prof)
            with mock.patch("baffle_profile._exact_profile_hit", wraps=orig) as spy:
                t = first_hit(baf, a, b)
            self.assertEqual(spy.call_count, 0)
            vis = np.isinf(t)
            self.assertEqual(int(vis.sum()), exp_n)
            self.assertAlmostEqual(float(w[vis].sum() * 1e3), exp_uw, places=8)

    def test_schema_persistence_and_mixed_scene_sweep(self):
        beam = Beam("B", (-20, 0, 0), (20, 0, 0), waist=0.3, waist_s=20, tail_ppm=100.0)
        plate = Plate("P1", (-5, 0, 0), outline="ellipse", outer=(20, 20), hole=(6, 6), thickness=2)
        prof = AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)
        baffle = ProfileBaffle("Cone1", (5, 0, 0), prof, az=10, el=-5, roll=15)
        src = Source("S", (-15, 0, 0), radius=1, power_mw=1.0)
        rec = Disk("R", (15, 0, 0), az=180, radius=1)

        # v1 scene stays strictly vaneplan.bench/1 with no baffles key.
        s1 = Bench((beam,), (plate,), (src,), (rec,))
        d1 = json.loads(s1.json())
        self.assertEqual(d1["schema"], SCHEMA)
        self.assertNotIn("baffles", d1)
        self.assertEqual(json.loads(read_scene(d1).json()), d1)

        # Passing baffles inside vaneplan.bench/1 must be rejected.
        bad_v1 = dict(d1, baffles=[baffle.to_dict()])
        with self.assertRaises(ValueError):
            read_scene(bad_v1)

        # v2 scene preserves baffles and round-trips cleanly.
        s2 = Bench((beam,), (plate,), (src,), (rec,), (baffle,))
        d2 = json.loads(s2.json())
        self.assertEqual(d2["schema"], SCHEMA_PROFILES)
        self.assertNotEqual(d2["schema"], SCHEMA)
        s2_back = read_scene(d2)
        self.assertEqual(json.loads(s2_back.json()), d2)
        self.assertEqual(s2_back.baffles, s2.baffles)

        # Mixed scene analyse and sweep account for fixed ProfileBaffle.
        rep = analyse(s2, order=8, seed=17)
        self.assertEqual(len(rep["checks"]), 2)
        self.assertIn("Cone1", rep["pairs"][0]["blocked_mw"])
        rows = sweep(s2, 0, [0], [1.0], order=8, seed=17)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]["remaining_mw"], rep["pairs"][0]["remaining_mw"], places=14)

        # Unique names enforced across plates and baffles.
        with self.assertRaises(ValueError):
            Bench((beam,), (plate,), (src,), (rec,), (replace(baffle, name="P1"),))

        # Disabled baffle ignored by analyse.
        s_off = Bench((beam,), (), (src,), (rec,), (replace(baffle, enabled=False),))
        rep_off = analyse(s_off, order=8, seed=17)
        self.assertEqual(rep_off["checks"], [])
        self.assertEqual(rep_off["pairs"][0]["blocked_mw"], {})


if __name__ == "__main__":
    unittest.main()
