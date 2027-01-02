"""Analytical, traceability, conservation, and regression tests for baffle illumination."""

from __future__ import annotations

import json
import math
import unittest
from dataclasses import replace
from unittest import mock

import numpy as np

import baffle_profile
import bench
import optical_trace
from baffle_profile import AxisymmetricProfile, ProfileBaffle
from optical_trace import (
    ILLUMINATION_SCHEMA,
    Absorber,
    BaffleDiagnostics,
    Detector,
    Face,
    Frame,
    Laser,
    Mirror,
    Scene,
    Settings,
    trace,
)
from optical_trace.example import experiment


def _sink(report: dict, name: str) -> float:
    return report["accounting"]["sinks"][name]["power_w"]


def _assert_diagnostics_invariant(test: unittest.TestCase, scene: Scene, settings: Settings, map_cfg: BaffleDiagnostics):
    base = trace(scene, settings)
    diag = trace(scene, settings, baffle_diagnostics=True)
    mapped = trace(scene, settings, baffle_diagnostics=map_cfg)
    for key in (
        "model",
        "scene",
        "scene_sha256",
        "settings",
        "samples_per_replicate",
        "scramble_seeds",
        "engine_sha256",
        "accounting",
        "detectors",
        "families",
        "diagnostics",
    ):
        test.assertEqual(base[key], diag[key], msg=f"region diagnostics changed {key}")
        test.assertEqual(base[key], mapped[key], msg=f"spatial maps changed {key}")
    for key in ("baffle_illumination_schema", "baffle_illumination_config", "absorbers"):
        test.assertNotIn(key, base)
        test.assertIn(key, diag)
        test.assertIn(key, mapped)
    return base, diag, mapped


def _assert_absorber_conservation(test: unittest.TestCase, report: dict):
    emitted = report["accounting"]["emitted_w"]
    replicates = report["settings"]["replicates"]
    tol = 1e-13 * max(emitted, 1.0)
    total_abs = np.zeros(replicates, dtype=float)

    for aid, comp in report["absorbers"].items():
        cw = np.asarray(comp["replicate_w"], dtype=float)
        test.assertEqual(len(cw), replicates)
        test.assertAlmostEqual(comp["absorbed_w"], comp["incident_w"], places=15)
        test.assertAlmostEqual(comp["absorbed_w"], float(cw.mean()), places=15)

        unsc = np.asarray(comp["unscattered"]["replicate_w"], dtype=float)
        sc1 = np.asarray(comp["first_scattered"]["replicate_w"], dtype=float)
        np.testing.assert_allclose(unsc + sc1, cw, atol=tol, rtol=0)
        test.assertEqual(comp["unscattered"]["branches"] + comp["first_scattered"]["branches"], comp["branches"])

        reg_sum = np.zeros(replicates, dtype=float)
        reg_branches = 0
        for rkey in comp["region_ids"]:
            reg = comp["regions"][rkey]
            rw = np.asarray(reg["replicate_w"], dtype=float)
            reg_sum += rw
            reg_branches += reg["branches"]
            test.assertAlmostEqual(reg["absorbed_w"], reg["incident_w"], places=15)
            test.assertAlmostEqual(reg["absorbed_w"], float(rw.mean()), places=15)
            r_unsc = np.asarray(reg["unscattered"]["replicate_w"], dtype=float)
            r_sc1 = np.asarray(reg["first_scattered"]["replicate_w"], dtype=float)
            np.testing.assert_allclose(r_unsc + r_sc1, rw, atol=tol, rtol=0)
            test.assertEqual(
                reg["unscattered"]["branches"] + reg["first_scattered"]["branches"], reg["branches"]
            )
            fam_sum = np.zeros(replicates, dtype=float)
            fam_br = 0
            for fam in reg["families"]:
                fam_sum += np.asarray(fam["replicate_w"], dtype=float)
                fam_br += fam["branches"]
            np.testing.assert_allclose(fam_sum, rw, atol=tol, rtol=0)
            test.assertEqual(fam_br, reg["branches"])

            smap = reg["spatial_map"]
            if smap is not None:
                p_arr = np.asarray(smap["power_w"], dtype=float)
                a_arr = np.asarray(smap["area_m2"], dtype=float)
                b_arr = np.asarray(smap["branches"], dtype=np.int64)
                irr = np.asarray(smap["irradiance_w_m2"], dtype=float)
                test.assertAlmostEqual(float(p_arr.sum()), reg["absorbed_w"], delta=tol)
                test.assertEqual(int(b_arr.sum()), reg["branches"])
                test.assertAlmostEqual(float(a_arr.sum()), reg["surface_area_m2"], places=14)
                test.assertAlmostEqual(float(np.nansum(irr * a_arr)), reg["absorbed_w"], delta=tol)
            if not reg["has_unique_normal"]:
                test.assertIsNone(reg["incidence_angle_deg"]["weighted_mean"])
                test.assertIsNone(reg["incidence_angle_deg"]["min"])
                test.assertIsNone(reg["incidence_angle_deg"]["max"])
                for ex in reg["examples"]:
                    test.assertIsNone(ex["normal_local"])
                    test.assertIsNone(ex["normal_world"])
                    test.assertIsNone(ex["incidence_angle_deg"])

        np.testing.assert_allclose(reg_sum, cw, atol=tol, rtol=0)
        test.assertEqual(reg_branches, comp["branches"])
        test.assertLessEqual(max(abs(x) for x in comp["surface_conservation_residual_w"]), tol)
        test.assertLessEqual(max(abs(x) for x in comp["ledger_absorber_residual_w"]), tol)

        # Cross-check against scene families independently.
        ledger_fam = np.zeros(replicates, dtype=float)
        ledger_br = 0
        for fam in report["families"]:
            if fam["path"][-1] == {"component": aid, "face": "material", "event": "absorb"}:
                ledger_fam += np.asarray(fam["replicate_w"], dtype=float)
                ledger_br += fam["branches"]
        np.testing.assert_allclose(ledger_fam, cw, atol=tol, rtol=0)
        test.assertEqual(ledger_br, comp["branches"])
        total_abs += cw

    # Verify absorber total never exceeds total scene absorb sink.
    sink_abs = np.asarray(report["accounting"]["sinks"]["absorb"]["replicate_w"], dtype=float)
    test.assertTrue(np.all(total_abs <= sink_abs + tol))


class BaffleIlluminationValidation(unittest.TestCase):
    def test_config_validation_and_revision(self):
        for bad in (
            lambda: BaffleDiagnostics(spatial_maps="yes"),
            lambda: BaffleDiagnostics(radial_bins=0),
            lambda: BaffleDiagnostics(axial_bins=257),
            lambda: BaffleDiagnostics(azimuth_bins=-1),
            lambda: BaffleDiagnostics(examples_per_region=9),
        ):
            with self.assertRaises(ValueError):
                bad()
        with self.assertRaises(TypeError):
            trace(experiment(True), Settings(order=4, replicates=1), baffle_diagnostics="on")

        # _revision() covers illumination.py.
        orig_rev = optical_trace._revision()
        orig_read = optical_trace.Path.read_bytes

        def fake_read(path_obj):
            if path_obj.name == "illumination.py":
                return b"changed-illumination"
            return orig_read(path_obj)

        with mock.patch.object(optical_trace.Path, "read_bytes", fake_read):
            self.assertNotEqual(orig_rev, optical_trace._revision())

    def test_four_ray_traceability_edges_back_outer_interior_and_zero_hit(self):
        # Contracting cone at (10, 0, 0), +X normal, z in [-2, 2] -> x in [8, 12],
        # r(z) = 3 - 0.5*z, so front face (x=8) has r=4 and back face (x=12) has r=2.
        cone = AxisymmetricProfile.cone(outer_radius=10.0, front_radius=4.0, back_radius=2.0, thickness=4.0)
        baffle = Absorber("B", ProfileBaffle("ContractingCone", (10.0, 0.0, 0.0), cone))
        det = Detector("D", Frame((20.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 6.0)
        settings = Settings(order=2, replicates=2, seed=17, launch="chief")
        map_cfg = BaffleDiagnostics(spatial_maps=True, radial_bins=4, axial_bins=4, azimuth_bins=6)
        unit_weight = 1.0 / (2**settings.order)

        # 1. Open bore pass (y=0): hits detector D, B absorbs 0 W.
        s_bore = Scene(Laser("L", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (baffle, det))
        _, r_bore, rm_bore = _assert_diagnostics_invariant(self, s_bore, settings, map_cfg)
        _assert_absorber_conservation(self, rm_bore)
        self.assertEqual(r_bore["detectors"]["D"]["power_w"], 1.0)
        self.assertEqual(r_bore["absorbers"]["B"]["absorbed_w"], 0.0)
        self.assertEqual(r_bore["absorbers"]["B"]["branches"], 0)
        self.assertIsNone(r_bore["absorbers"]["B"]["standard_error_w"])
        self.assertIn("zero physical illumination", " ".join(r_bore["absorbers"]["B"]["diagnostics"]))
        self.assertEqual(r_bore["baffle_illumination_schema"], ILLUMINATION_SCHEMA)

        # 2. Front face strike (y=6, x=8): normal (-1, 0, 0), incidence 0 deg.
        s_front = Scene(Laser("L", Frame((0.0, 6.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (baffle, det))
        _, r_front, rm_front = _assert_diagnostics_invariant(self, s_front, settings, map_cfg)
        _assert_absorber_conservation(self, rm_front)
        self.assertEqual(r_front["detectors"]["D"]["power_w"], 0.0)
        reg_f = r_front["absorbers"]["B"]["regions"]["front_face"]
        self.assertEqual(reg_f["absorbed_w"], 1.0)
        self.assertEqual(reg_f["branches"], 8)
        ex_f = reg_f["examples"][0]
        self.assertEqual(ex_f["weight_w"], unit_weight)
        np.testing.assert_allclose(ex_f["position_world_mm"], [8.0, 6.0, 0.0], atol=1e-12)
        np.testing.assert_allclose(ex_f["normal_world"], [-1.0, 0.0, 0.0], atol=1e-12)
        self.assertAlmostEqual(ex_f["incidence_angle_deg"], 0.0, places=12)
        self.assertEqual(ex_f["branch"], "0/0/launch/absorb")

        # 3. Enter bore (rho=3 < r(-2)=4) and strike sloped bore_0 wall at x=10 (z=0).
        s_wall = Scene(Laser("L", Frame((0.0, 3.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (baffle, det))
        _, r_wall, rm_wall = _assert_diagnostics_invariant(self, s_wall, settings, map_cfg)
        _assert_absorber_conservation(self, rm_wall)
        self.assertEqual(r_wall["detectors"]["D"]["power_w"], 0.0)
        reg_b0 = r_wall["absorbers"]["B"]["regions"]["bore_0"]
        self.assertEqual(reg_b0["absorbed_w"], 1.0)
        self.assertEqual(reg_b0["slope_dr_dz"], -0.5)
        expected_n_world = np.array([-0.5, -1.0, 0.0]) / math.sqrt(1.25)
        expected_inc = math.degrees(math.acos(1.0 / math.sqrt(5.0)))
        ex_w = reg_b0["examples"][0]
        self.assertEqual(ex_w["weight_w"], unit_weight)
        np.testing.assert_allclose(ex_w["position_world_mm"], [10.0, 3.0, 0.0], atol=1e-12)
        np.testing.assert_allclose(ex_w["normal_world"], expected_n_world, atol=1e-12)
        self.assertAlmostEqual(ex_w["incidence_angle_deg"], expected_inc, places=10)
        self.assertAlmostEqual(reg_b0["incidence_angle_deg"]["weighted_mean"], expected_inc, places=10)
        # Exact conical frustum area: pi * (4 + 2) * sqrt(4^2 + 2^2) * 1e-6 m^2.
        expected_cone_area = math.pi * 6.0 * math.hypot(4.0, 2.0) * 1e-6
        self.assertAlmostEqual(reg_b0["surface_area_m2"], expected_cone_area, places=15)
        self.assertAlmostEqual(
            rm_wall["absorbers"]["B"]["regions"]["bore_0"]["spatial_map"]["total_area_m2"],
            expected_cone_area,
            places=15,
        )

        # 4. Miss finite geometry entirely (y=12 > outer_radius=10): escapes 1 W.
        s_miss = Scene(Laser("L", Frame((0.0, 12.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (baffle, det))
        _, r_miss, rm_miss = _assert_diagnostics_invariant(self, s_miss, settings, map_cfg)
        _assert_absorber_conservation(self, rm_miss)
        self.assertEqual(_sink(r_miss, "escape"), 1.0)
        self.assertEqual(r_miss["absorbers"]["B"]["absorbed_w"], 0.0)
        self.assertEqual(r_miss["absorbers"]["B"]["branches"], 0)

        # 5. Reverse illumination of back face (from x=20 along -X at y=6 -> hits x=12).
        s_back = Scene(Laser("L", Frame((20.0, 6.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (baffle,))
        _, r_back, rm_back = _assert_diagnostics_invariant(self, s_back, settings, map_cfg)
        _assert_absorber_conservation(self, rm_back)
        reg_bk = r_back["absorbers"]["B"]["regions"]["back_face"]
        self.assertEqual(reg_bk["absorbed_w"], 1.0)
        np.testing.assert_allclose(reg_bk["examples"][0]["position_world_mm"], [12.0, 6.0, 0.0], atol=1e-12)
        np.testing.assert_allclose(reg_bk["examples"][0]["normal_world"], [1.0, 0.0, 0.0], atol=1e-12)
        self.assertAlmostEqual(reg_bk["examples"][0]["incidence_angle_deg"], 0.0, places=12)

        # 6. Outer cylindrical wall hit (from (10, 15, 0) along -Y -> hits (10, 10, 0)).
        s_out = Scene(Laser("L", Frame((10.0, 15.0, 0.0), (0.0, -1.0, 0.0), (1.0, 0.0, 0.0))), (baffle,))
        _, r_out, rm_out = _assert_diagnostics_invariant(self, s_out, settings, map_cfg)
        _assert_absorber_conservation(self, rm_out)
        reg_ow = r_out["absorbers"]["B"]["regions"]["outer_wall"]
        self.assertEqual(reg_ow["absorbed_w"], 1.0)
        np.testing.assert_allclose(reg_ow["examples"][0]["normal_world"], [0.0, 1.0, 0.0], atol=1e-12)
        self.assertAlmostEqual(reg_ow["surface_area_m2"], 2.0 * math.pi * 10.0 * 4.0 * 1e-6, places=15)

        # 7. Exact front bore rim (y=4 at x=8): recorded in edges, no fabricated normal.
        s_rim = Scene(Laser("L", Frame((0.0, 4.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (baffle,))
        _, r_rim, rm_rim = _assert_diagnostics_invariant(self, s_rim, settings, map_cfg)
        _assert_absorber_conservation(self, rm_rim)
        reg_ed = r_rim["absorbers"]["B"]["regions"]["edges"]
        self.assertEqual(reg_ed["absorbed_w"], 1.0)
        self.assertEqual(reg_ed["examples"][0]["normal_kind"], "edge")
        self.assertEqual(reg_ed["examples"][0]["contact_detail"], "bore_0_front_rim")
        self.assertIn("bore_0_front_rim", reg_ed["edge_breakdown"])
        self.assertIsNone(reg_ed["examples"][0]["normal_world"])
        self.assertIsNone(reg_ed["examples"][0]["incidence_angle_deg"])
        self.assertIsNone(rm_rim["absorbers"]["B"]["regions"]["edges"]["spatial_map"])

        # 8. Start inside solid material (10, 6, 0): recorded in interior, no fabricated normal.
        s_int = Scene(Laser("L", Frame((10.0, 6.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (baffle,))
        _, r_int, rm_int = _assert_diagnostics_invariant(self, s_int, settings, map_cfg)
        _assert_absorber_conservation(self, rm_int)
        reg_in = r_int["absorbers"]["B"]["regions"]["interior"]
        self.assertEqual(reg_in["absorbed_w"], 1.0)
        self.assertEqual(reg_in["examples"][0]["normal_kind"], "interior")
        self.assertIsNone(reg_in["examples"][0]["normal_local"])
        self.assertIsNone(reg_in["examples"][0]["incidence_angle_deg"])
        np.testing.assert_allclose(reg_in["examples"][0]["position_world_mm"], [10.0, 6.0, 0.0], atol=1e-12)

        # JSON serializable without NaN/Inf.
        self.assertEqual(json.loads(json.dumps(rm_wall, allow_nan=False)), rm_wall)

    def test_centered_gaussian_beam_on_finite_annular_face(self):
        # Launch at x=0 with waist w0=1.0 mm, lambda=1064 nm, waist at x=0.
        # Put front annular face at x = z_R so w(z_R) = sqrt(2) * w0.
        w0 = 1.0
        lam_nm = 1064.0
        z_r = math.pi * w0 * w0 / (lam_nm * 1e-6)
        r_in = 1.0
        r_out = 2.0
        thickness = 4.0
        prof = AxisymmetricProfile.cylinder(r_out, r_in, thickness)
        baffle = Absorber("Ann", ProfileBaffle("Annulus", (z_r + 0.5 * thickness, 0.0, 0.0), prof))
        laser = Laser("L", Frame((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 1.0, lam_nm, w0)
        det = Detector("D", Frame((z_r + thickness + 10.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0)), 1.5)
        settings = Settings(order=13, replicates=8, seed=31, launch="gaussian")
        map_cfg = BaffleDiagnostics(spatial_maps=True, radial_bins=8, axial_bins=4, azimuth_bins=12)

        _, _, report = _assert_diagnostics_invariant(self, Scene(laser, (baffle, det)), settings, map_cfg)
        _assert_absorber_conservation(self, report)

        w_plane = laser.radius_mm(z_r)
        # Analytic fraction in [r_in, r_out] at the front face plane x = z_R:
        expected_front = math.exp(-2.0 * r_in**2 / w_plane**2) - math.exp(-2.0 * r_out**2 / w_plane**2)
        expected_escape = math.exp(-2.0 * r_out**2 / w_plane**2)
        reg_f = report["absorbers"]["Ann"]["regions"]["front_face"]
        self.assertAlmostEqual(
            reg_f["absorbed_w"],
            expected_front,
            delta=max(5.0 * reg_f["standard_error_w"], 0.005),
        )
        self.assertAlmostEqual(
            _sink(report, "escape"),
            expected_escape,
            delta=0.005,
        )
        # Radial ring irradiance matches analytic average over ring area within sampling noise.
        smap = reg_f["spatial_map"]
        r_edges = np.asarray(smap["rho_edges_mm"])
        ring_power = np.asarray(smap["power_w"]).sum(axis=1)
        expected_rings = np.exp(-2.0 * r_edges[:-1] ** 2 / w_plane**2) - np.exp(
            -2.0 * r_edges[1:] ** 2 / w_plane**2
        )
        np.testing.assert_allclose(ring_power, expected_rings, atol=0.006)
        # Exact annular area sum.
        self.assertAlmostEqual(
            smap["total_area_m2"], math.pi * (r_out**2 - r_in**2) * 1e-6, places=15
        )

    def test_translated_rotated_and_rolled_cardinal_frames(self):
        # Cardinal normal with roll=90: local normal must follow baffle.axes (PR #9 contract).
        cone = AxisymmetricProfile.cone(20.0, 2.0, 4.0, 4.0)
        b_roll = ProfileBaffle("Rolled", (0.0, 0.0, 0.0), cone, roll=90.0)
        s_roll = Scene(
            Laser("L", Frame((3.0, 3.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0))),
            (Absorber("B", b_roll),),
        )
        r_roll = trace(s_roll, Settings(order=2, replicates=1, launch="chief"), baffle_diagnostics=True)
        _assert_absorber_conservation(self, r_roll)
        ex = r_roll["absorbers"]["B"]["regions"]["bore_0"]["examples"][0]
        expected_nw = np.array([0.5, -1.0, 0.0]) / math.sqrt(1.25)
        expected_nl = expected_nw @ b_roll.axes
        np.testing.assert_allclose(ex["normal_world"], expected_nw, atol=1e-12)
        np.testing.assert_allclose(ex["normal_local"], expected_nl, atol=1e-12)
        self.assertAlmostEqual(ex["incidence_angle_deg"], math.degrees(math.acos(1.0 / math.sqrt(5.0))), places=10)

        # Arbitrary rigid translation + rotation preserves hit region, incidence angle, and normal_local.
        c = np.array([15.0, -9.0, 7.0])
        b_rot = ProfileBaffle("Tilted", c.tolist(), cone, az=33.0, el=-22.0, roll=47.0)
        ax = b_rot.axes
        origin_w = c + np.array([3.0, 0.0, 3.0]) @ ax.T
        dir_w = np.array([0.0, 0.0, -1.0]) @ ax.T
        u_w = np.array([1.0, 0.0, 0.0]) @ ax.T
        s_rot = Scene(
            Laser("L", Frame(tuple(origin_w), tuple(dir_w), tuple(u_w))),
            (Absorber("B", b_rot),),
        )
        r_rot = trace(s_rot, Settings(order=2, replicates=1, launch="chief"), baffle_diagnostics=True)
        _assert_absorber_conservation(self, r_rot)
        ex_r = r_rot["absorbers"]["B"]["regions"]["bore_0"]["examples"][0]
        self.assertAlmostEqual(ex_r["incidence_angle_deg"], ex["incidence_angle_deg"], places=10)
        np.testing.assert_allclose(
            np.asarray(ex_r["normal_local"]), np.asarray(ex_r["normal_world"]) @ ax, atol=1e-12
        )

    def test_plate_surface_diagnostics_and_unsupported_case(self):
        settings = Settings(order=10, replicates=2, seed=17, launch="gaussian")
        map_cfg = BaffleDiagnostics(spatial_maps=True, radial_bins=4, axial_bins=4, azimuth_bins=6)
        base = experiment(stop=False)

        # 1. Circular hollow positive-thickness Plate matches equivalent ProfileBaffle cylinder.
        fin_plate = bench.Plate(
            "Stop", (75, 0, 25), az=180, el=45, outline="ellipse", outer=(20, 20), hole=(2, 2), thickness=4
        )
        cyl_baf = ProfileBaffle("Stop", (75, 0, 25), AxisymmetricProfile.cylinder(20, 2, 4), az=180, el=45)
        _, _, r_p = _assert_diagnostics_invariant(
            self, Scene(base.laser, base.surfaces + (Absorber("B", fin_plate),)), settings, map_cfg
        )
        _, _, r_c = _assert_diagnostics_invariant(
            self, Scene(base.laser, base.surfaces + (Absorber("B", cyl_baf),)), settings, map_cfg
        )
        _assert_absorber_conservation(self, r_p)
        _assert_absorber_conservation(self, r_c)
        self.assertEqual(r_p["absorbers"]["B"]["geometry_type"], "circular_plate_hollow")
        self.assertTrue(r_p["absorbers"]["B"]["surface_classification_supported"])
        for rkey in ("front_face", "back_face", "outer_wall", "bore_0"):
            self.assertAlmostEqual(
                r_p["absorbers"]["B"]["regions"][rkey]["absorbed_w"],
                r_c["absorbers"]["B"]["regions"][rkey]["absorbed_w"],
                places=15,
            )

        # 2. Zero-thickness circular Plate (default experiment stop).
        _, _, r_thin = _assert_diagnostics_invariant(self, experiment(stop=True), settings, map_cfg)
        _assert_absorber_conservation(self, r_thin)
        ab_thin = r_thin["absorbers"]["B"]
        self.assertEqual(ab_thin["geometry_type"], "circular_plate_thin")
        self.assertEqual(ab_thin["region_ids"], ["front_face", "back_face", "edges", "interior", "unclassified"])
        self.assertGreater(ab_thin["regions"]["front_face"]["absorbed_w"], 0.0)
        self.assertEqual(ab_thin["regions"]["back_face"]["absorbed_w"], 0.0)

        # 3. Solid circular positive-thickness Plate (front, back, outer wall, rim).
        solid = bench.Plate("Solid", (10, 0, 0), outline="ellipse", outer=(10, 10), opening="solid", thickness=4)
        s_sol = Scene(Laser("L", Frame((0, 3, 0), (1, 0, 0), (0, 1, 0))), (Absorber("B", solid),))
        _, r_sol, rm_sol = _assert_diagnostics_invariant(
            self, s_sol, Settings(order=2, replicates=1, launch="chief"), map_cfg
        )
        _assert_absorber_conservation(self, rm_sol)
        self.assertEqual(r_sol["absorbers"]["B"]["geometry_type"], "circular_plate_solid")
        self.assertEqual(r_sol["absorbers"]["B"]["regions"]["front_face"]["absorbed_w"], 1.0)
        self.assertAlmostEqual(
            rm_sol["absorbers"]["B"]["regions"]["front_face"]["spatial_map"]["total_area_m2"],
            math.pi * 10.0**2 * 1e-6,
            places=15,
        )
        # Hit solid outer wall at (10, 10, 0) from (10, 15, 0).
        s_sol_w = Scene(
            Laser("L", Frame((10, 15, 0), (0, -1, 0), (1, 0, 0))), (Absorber("B", solid),)
        )
        r_sol_w = trace(s_sol_w, Settings(order=2, replicates=1, launch="chief"), baffle_diagnostics=True)
        _assert_absorber_conservation(self, r_sol_w)
        self.assertEqual(r_sol_w["absorbers"]["B"]["regions"]["outer_wall"]["absorbed_w"], 1.0)

        # 4. Non-circular box Plate is honestly flagged unsupported while preserving accounting.
        box = bench.Plate("Box", (10, 0, 0), outline="box", outer=(10, 8), opening="box", hole=(2, 1), thickness=2)
        s_box = Scene(Laser("L", Frame((0, 5, 0), (1, 0, 0), (0, 1, 0))), (Absorber("B", box),))
        _, r_box, rm_box = _assert_diagnostics_invariant(
            self, s_box, Settings(order=2, replicates=1, launch="chief"), map_cfg
        )
        _assert_absorber_conservation(self, rm_box)
        ab_box = r_box["absorbers"]["B"]
        self.assertFalse(ab_box["surface_classification_supported"])
        self.assertEqual(ab_box["geometry_type"], "plate_unsupported")
        self.assertEqual(ab_box["regions"]["unclassified"]["absorbed_w"], 1.0)
        self.assertIsNone(ab_box["regions"]["unclassified"]["examples"][0]["normal_world"])
        self.assertIsNotNone(ab_box["unsupported_reason"])

    def test_seam_wrap_and_folded_mirror_profiles(self):
        # Directly hit azimuth seam at phi = 0, just below 2*pi (bin 7), rounding-to-2*pi wrap (bin 0), and pi (bin 4).
        prof = AxisymmetricProfile.cylinder(10.0, 2.0, 4.0)
        baffle = Absorber("B", ProfileBaffle("Cyl", (10.0, 0.0, 0.0), prof))
        map_cfg = BaffleDiagnostics(spatial_maps=True, radial_bins=4, axial_bins=4, azimuth_bins=8)
        for u_val, v_val, expected_col in (
            (6.0, 0.0, 0),
            (6.0, -1e-12, 7),
            (6.0, -1e-16, 0),
            (-6.0, 0.0, 4),
        ):
            s = Scene(
                Laser("L", Frame((0.0, u_val, v_val), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))),
                (baffle,),
            )
            r = trace(s, Settings(order=1, replicates=1, launch="chief"), baffle_diagnostics=map_cfg)
            _assert_absorber_conservation(self, r)
            b_arr = np.asarray(r["absorbers"]["B"]["regions"]["front_face"]["spatial_map"]["branches"])
            self.assertEqual(int(b_arr[:, expected_col].sum()), 2)

        # End-to-end folded-mirror benchmark across all four profiles with invariance and conservation.
        base = experiment(stop=False, pixels=16)
        settings = Settings(order=12, replicates=4, seed=17, launch="gaussian")
        profiles = (
            ("cylinder", AxisymmetricProfile.cylinder(20, 2, 4)),
            ("expanding_cone", AxisymmetricProfile.cone(20, 2, 4, 4)),
            ("contracting_cone", AxisymmetricProfile.cone(20, 4, 2, 4)),
            (
                "double_bevel",
                AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5),
            ),
        )
        for label, p in profiles:
            with self.subTest(profile=label):
                scene = Scene(
                    base.laser,
                    base.surfaces + (Absorber("B", ProfileBaffle("Stop", (75, 0, 25), p, az=180, el=45)),),
                )
                _, r_diag, r_map = _assert_diagnostics_invariant(self, scene, settings, map_cfg)
                _assert_absorber_conservation(self, r_diag)
                _assert_absorber_conservation(self, r_map)
                # Folded-mirror stop faces mirror M on front_face and receives only first-scattered light.
                ab = r_map["absorbers"]["B"]
                self.assertEqual(ab["unscattered"]["absorbed_w"], 0.0)
                self.assertGreater(ab["first_scattered"]["absorbed_w"], 0.0)
                self.assertGreater(ab["regions"]["front_face"]["absorbed_w"], 0.0)
                self.assertEqual(ab["regions"]["back_face"]["absorbed_w"], 0.0)
                # Region IDs are strictly stable and match profile.region_names + special buckets.
                self.assertEqual(
                    ab["region_ids"],
                    list(p.region_names) + ["edges", "interior", "unclassified"],
                )
                # Double bevel junction / contracting cone bore wall intercepts nonzero light at higher orders.
                if label == "expanding_cone":
                    self.assertEqual(ab["regions"]["bore_0"]["absorbed_w"], 0.0)

        # Double-bevel internal junctions and outer rim report NORMAL_EDGE with no fabricated normal.
        db_prof = AxisymmetricProfile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)
        db_baf = Absorber("B", ProfileBaffle("DB", (10.0, 0.0, 0.0), db_prof))
        for label, origin, direction, expected_detail in (
            ("station_1_bore_junction", (9.75, 0.0, 0.0), (0.0, 1.0, 0.0), "station_1_bore_junction"),
            ("station_2_bore_junction", (10.25, 0.0, 0.0), (0.0, 1.0, 0.0), "station_2_bore_junction"),
            ("front_face_outer_rim", (0.0, 20.0, 0.0), (1.0, 0.0, 0.0), "front_face_outer_rim"),
        ):
            with self.subTest(edge=label):
                s_ed = Scene(Laser("L", Frame(origin, direction, (0.0, 0.0, 1.0))), (db_baf,))
                rr = trace(s_ed, Settings(order=1, replicates=1, launch="chief"), baffle_diagnostics=map_cfg)
                _assert_absorber_conservation(self, rr)
                ed = rr["absorbers"]["B"]["regions"]["edges"]
                self.assertEqual(ed["absorbed_w"], 1.0)
                self.assertIn(expected_detail, ed["edge_breakdown"])
                self.assertEqual(ed["examples"][0]["contact_detail"], expected_detail)
                self.assertIsNone(ed["examples"][0]["normal_world"])
                self.assertIsNone(ed["examples"][0]["incidence_angle_deg"])

        # Solid circular plate exact axis hit (rho = 0) reports phi_rad = None and maps to bin [0, 0].
        solid = bench.Plate("Solid", (10, 0, 0), outline="ellipse", outer=(10, 10), opening="solid", thickness=4)
        rs = trace(
            Scene(Laser("L", Frame((0, 0, 0), (1, 0, 0), (0, 1, 0))), (Absorber("B", solid),)),
            Settings(order=1, replicates=1, launch="chief"),
            baffle_diagnostics=map_cfg,
        )
        _assert_absorber_conservation(self, rs)
        ex0 = rs["absorbers"]["B"]["regions"]["front_face"]["examples"][0]
        self.assertEqual(ex0["local_coords"]["rho_mm"], 0.0)
        self.assertIsNone(ex0["local_coords"]["phi_rad"])
        self.assertEqual(rs["absorbers"]["B"]["regions"]["front_face"]["spatial_map"]["branches"][0][0], 2)

        # Zero-thickness circular plate rims and back face.
        thin = bench.Plate("Thin", (10, 0, 0), outline="ellipse", outer=(10, 10), hole=(2, 2), thickness=0)
        for label, orig, direc, expected_reg, expected_detail in (
            ("outer_rim", (0, 10, 0), (1, 0, 0), "edges", "outer_rim"),
            ("bore_rim", (0, 2, 0), (1, 0, 0), "edges", "bore_rim"),
            ("back_face", (20, 5, 0), (-1, 0, 0), "back_face", None),
        ):
            with self.subTest(thin=label):
                rt = trace(
                    Scene(Laser("L", Frame(orig, direc, (0, 0, 1))), (Absorber("B", thin),)),
                    Settings(order=1, replicates=1, launch="chief"),
                    baffle_diagnostics=map_cfg,
                )
                _assert_absorber_conservation(self, rt)
                reg = rt["absorbers"]["B"]["regions"][expected_reg]
                self.assertEqual(reg["absorbed_w"], 1.0)
                if expected_detail is not None:
                    self.assertIn(expected_detail, reg["edge_breakdown"])
                    self.assertIsNone(reg["examples"][0]["normal_world"])
                else:
                    np.testing.assert_allclose(reg["examples"][0]["normal_world"], [1.0, 0.0, 0.0], atol=1e-12)

        # Translated and tilted solid circular Plate retains smooth/edge classification at large coordinates.
        for dist in (1e3, 1e4, 1e6):
            center = (dist, -0.5 * dist, 0.3 * dist)
            sol_rot = bench.Plate(
                "SolRot", center, az=37.0, el=-23.0, roll=19.0,
                outline="ellipse", outer=(10.0, 10.0), opening="solid", thickness=4.0,
            )
            ax_s = sol_rot.axes
            c_s = np.asarray(center, dtype=float)
            for lbl, r_loc, z_loc, d_loc_v, expected_reg in (
                ("front_face", 5.0, -20.0, (0.0, 0.0, 1.0), "front_face"),
                ("outer_wall", 20.0, 0.0, (-1.0, 0.0, 0.0), "outer_wall"),
            ):
                with self.subTest(solid_dist=dist, hit=lbl):
                    orig_s = c_s + np.array([r_loc, 0.0, z_loc]) @ ax_s.T
                    dir_s = np.asarray(d_loc_v, dtype=float) @ ax_s.T
                    u_s = np.array([0.0, 1.0, 0.0]) @ ax_s.T
                    rs_rot = trace(
                        Scene(Laser("L", Frame(orig_s.tolist(), dir_s.tolist(), u_s.tolist())), (Absorber("B", sol_rot),)),
                        Settings(order=1, replicates=1, launch="chief"),
                        baffle_diagnostics=map_cfg,
                    )
                    _assert_absorber_conservation(self, rs_rot)
                    ab_sr = rs_rot["absorbers"]["B"]
                    self.assertEqual(ab_sr["regions"][expected_reg]["absorbed_w"], 1.0)
                    self.assertEqual(ab_sr["regions"]["unclassified"]["absorbed_w"], 0.0)
            # Exact cardinal outer rim hit (no trig rounding into miss space).
            with self.subTest(solid_dist=dist, hit="cardinal_outer_rim"):
                sol_card = bench.Plate(
                    "SolCard", (dist, 0.0, 0.0),
                    outline="ellipse", outer=(10.0, 10.0), opening="solid", thickness=4.0,
                )
                rc_rim = trace(
                    Scene(Laser("L", Frame((dist - 20.0, 10.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (Absorber("B", sol_card),)),
                    Settings(order=1, replicates=1, launch="chief"),
                    baffle_diagnostics=map_cfg,
                )
                _assert_absorber_conservation(self, rc_rim)
                ab_cr = rc_rim["absorbers"]["B"]
                self.assertEqual(ab_cr["regions"]["edges"]["absorbed_w"], 1.0)
                self.assertEqual(ab_cr["regions"]["unclassified"]["absorbed_w"], 0.0)

        # Back outer rim edge label and zero-thickness circular Plate coplanar rays.
        cone_pb = Absorber("B", ProfileBaffle("Cone", (10.0, 0.0, 0.0), AxisymmetricProfile.cone(20.0, 2.0, 4.0, 4.0)))
        r_brim = trace(
            Scene(Laser("L", Frame((20.0, 20.0, 0.0), (-1.0, 0.0, 0.0), (0.0, 1.0, 0.0))), (cone_pb,)),
            Settings(order=1, replicates=1, launch="chief"),
            baffle_diagnostics=True,
        )
        _assert_absorber_conservation(self, r_brim)
        self.assertIn("back_face_outer_rim", r_brim["absorbers"]["B"]["regions"]["edges"]["edge_breakdown"])

        for lbl, orig_c, dir_c, expected_reg in (
            ("coplanar_interior", (10.0, 5.0, 0.0), (0.0, 0.0, 1.0), "interior"),
            ("coplanar_from_outside", (10.0, 15.0, 0.0), (0.0, -1.0, 0.0), "edges"),
        ):
            with self.subTest(thin_coplanar=lbl):
                rc = trace(
                    Scene(Laser("L", Frame(orig_c, dir_c, (1.0, 0.0, 0.0))), (Absorber("B", thin),)),
                    Settings(order=1, replicates=1, launch="chief"),
                    baffle_diagnostics=True,
                )
                _assert_absorber_conservation(self, rc)
                self.assertEqual(rc["absorbers"]["B"]["regions"][expected_reg]["absorbed_w"], 1.0)
                self.assertIsNone(rc["absorbers"]["B"]["regions"][expected_reg]["examples"][0]["normal_world"])

        # Off-center ProfileBaffle spatial map uses actual station axial bounds.
        off_prof = AxisymmetricProfile.custom(20.0, [(10.0, 4.0), (14.0, 2.0)])
        r_off = trace(
            Scene(
                Laser("L", Frame((0.0, 3.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))),
                (Absorber("B", ProfileBaffle("Off", (0.0, 0.0, 0.0), off_prof)),),
            ),
            Settings(order=1, replicates=1, launch="chief"),
            baffle_diagnostics=map_cfg,
        )
        _assert_absorber_conservation(self, r_off)
        bore_off = r_off["absorbers"]["B"]["regions"]["bore_0"]
        self.assertEqual(bore_off["absorbed_w"], 1.0)
        self.assertEqual(bore_off["spatial_map"]["z_edges_mm"][0], 10.0)
        self.assertEqual(bore_off["spatial_map"]["z_edges_mm"][-1], 14.0)

        # Ensure empty-absorber scene also works cleanly.
        r_no_abs = trace(base, Settings(order=4, replicates=1), baffle_diagnostics=map_cfg)
        self.assertEqual(r_no_abs["absorbers"], {})

    def test_cardinal_spatial_map_boundaries_and_center_hits(self):
        prof = AxisymmetricProfile.cylinder(10.0, 2.0, 4.0)
        cfg = BaffleDiagnostics(spatial_maps=True)  # defaults: 8 radial, 8 axial, 12 azimuth
        s_opt = Settings(order=1, replicates=1, launch="chief")

        # Coordinator minimal reproduction: 0 deg vs 180 deg rotation about world Z.
        results = []
        for az, orig, direc, u_ax in (
            (0.0, (-10.0, 3.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            (180.0, (10.0, -3.0, 0.0), (-1.0, 0.0, 0.0), (0.0, -1.0, 0.0)),
        ):
            baf = ProfileBaffle("B", (0.0, 0.0, 0.0), prof, az=az)
            r = trace(Scene(Laser("L", Frame(orig, direc, u_ax)), (Absorber("B", baf),)), s_opt, baffle_diagnostics=cfg)
            _assert_absorber_conservation(self, r)
            reg = r["absorbers"]["B"]["regions"]["front_face"]
            sm = reg["spatial_map"]
            occ = np.argwhere(np.asarray(sm["branches"]) > 0).tolist()
            self.assertEqual(occ, [[1, 0]])
            self.assertEqual(reg["examples"][0]["local_coords"]["rho_mm"], 3.0)
            results.append(sm["irradiance_w_m2"][1][0])
        self.assertAlmostEqual(results[0], 545674.090600784, places=6)
        self.assertEqual(results[0], results[1])

        # Radial boundaries (r = 3..9 mm, exact bin edges) and azimuth boundaries (0, 90, 180, 270 deg)
        # across cardinal orientations and rolls.
        poses = (
            (0.0, 0.0, 0.0),
            (90.0, 0.0, 0.0),
            (180.0, 0.0, 0.0),
            (270.0, 0.0, 0.0),
            (0.0, 90.0, 0.0),
            (0.0, -90.0, 0.0),
            (0.0, 0.0, 90.0),
            (180.0, 0.0, 180.0),
            (90.0, 0.0, 270.0),
            (0.0, 90.0, 90.0),
        )
        for az, el, roll in poses:
            ax = bench._cardinal_axes(az, el, roll)
            baf = ProfileBaffle("B", (0.0, 0.0, 0.0), prof, az=az, el=el, roll=roll)
            n_w = ax[:, 2]
            u_w = ax[:, 0]
            v_w = ax[:, 1]
            for r_bin, rho in ((1, 3.0), (2, 4.0), (3, 5.0), (4, 6.0), (5, 7.0), (6, 8.0), (7, 9.0)):
                for phi_bin, (cu, cv) in ((0, (1.0, 0.0)), (3, (0.0, 1.0)), (6, (-1.0, 0.0)), (9, (0.0, -1.0))):
                    orig = (rho * (cu * u_w + cv * v_w) - 10.0 * n_w).tolist()
                    with self.subTest(pose=(az, el, roll), rho=rho, phi_bin=phi_bin):
                        r = trace(
                            Scene(Laser("L", Frame(orig, n_w.tolist(), u_w.tolist())), (Absorber("B", baf),)),
                            s_opt,
                            baffle_diagnostics=cfg,
                        )
                        reg = r["absorbers"]["B"]["regions"]["front_face"]
                        occ = np.argwhere(np.asarray(reg["spatial_map"]["branches"]) > 0).tolist()
                        self.assertEqual(occ, [[r_bin, phi_bin]])
                        self.assertEqual(reg["examples"][0]["local_coords"]["rho_mm"], rho)

        # Exact centre hits on solid circular Plate under cardinal rotations and rolls.
        for az, el, roll in poses:
            ax = bench._cardinal_axes(az, el, roll)
            n_w = ax[:, 2]
            u_w = ax[:, 0]
            center = (12.0, -8.0, 5.0)
            solid = bench.Plate("S", center, az=az, el=el, roll=roll, outline="ellipse", outer=(10.0, 10.0), opening="solid", thickness=4.0)
            orig = (np.asarray(center) - 10.0 * n_w).tolist()
            with self.subTest(solid_center_pose=(az, el, roll)):
                r = trace(
                    Scene(Laser("L", Frame(orig, n_w.tolist(), u_w.tolist())), (Absorber("B", solid),)),
                    s_opt,
                    baffle_diagnostics=cfg,
                )
                _assert_absorber_conservation(self, r)
                reg = r["absorbers"]["B"]["regions"]["front_face"]
                self.assertEqual(reg["examples"][0]["local_coords"]["rho_mm"], 0.0)
                self.assertIsNone(reg["examples"][0]["local_coords"]["phi_rad"])
                occ = np.argwhere(np.asarray(reg["spatial_map"]["branches"]) > 0).tolist()
                self.assertEqual(occ, [[0, 0]])


if __name__ == "__main__":
    unittest.main()
