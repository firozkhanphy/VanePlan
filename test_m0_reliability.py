"""Regression cases for interrupted saves and audit findings A3 and A6."""

import io
import json
import math
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

import beamtube
import bench
import bench_worker
from baffle_profile import AxisymmetricProfile, ProfileBaffle


class AtomicSaveTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "project.json"
        self.original = b'{"schema":"vaneplan.bench/1"}\r\n'
        self.path.write_bytes(self.original)

    def assert_untouched(self):
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_error_after_partial_write(self):
        create = tempfile.NamedTemporaryFile

        def failing_file(**kwargs):
            stream = create(**kwargs)
            write = stream.write

            def interrupted(text):
                write(text[:len(text) // 2])
                stream.flush()
                self.assertEqual(Path(stream.name).parent, self.path.parent)
                self.assertGreater(Path(stream.name).stat().st_size, 0)
                self.assertEqual(self.path.read_bytes(), self.original)
                raise OSError("mid-write failure")

            stream.write = interrupted
            return stream

        with patch("bench.tempfile.NamedTemporaryFile", failing_file):
            with self.assertRaisesRegex(OSError, "mid-write failure"):
                bench.demo().save(self.path)
        self.assert_untouched()

    def test_sync_and_replace_failures(self):
        for operation in ("fsync", "replace"):
            with self.subTest(operation=operation):
                with patch("bench.os." + operation, side_effect=OSError(operation)):
                    with self.assertRaisesRegex(OSError, operation):
                        bench.demo().save(self.path)
                self.assert_untouched()

    def test_csv_writer_failure_and_newlines(self):
        with self.assertRaises(ValueError):
            bench.write_csv(self.path, [{"a": 1}, {"extra": 2}])
        self.assert_untouched()
        bench.write_csv(self.path, [{"a": 1}])
        self.assertEqual(self.path.read_bytes(), b"a\r\n1\r\n")


class TubeImportTests(unittest.TestCase):
    def test_a3_failed_reserve_despite_positive_nominal_margin(self):
        data = {"design": {}, "layout": [[160, 6.8]]}
        tube = beamtube.run_case(data)
        self.assertFalse(tube["result"]["clearance_ok"])
        self.assertEqual(tube["design"]["reserve"], 0.15)
        before = tube["result"]["vanes"][0]["margin"]
        self.assertAlmostEqual(before, 0.058018738389, places=11)

        scene = bench.from_tube(data)
        report = bench.analyse(scene)
        self.assertAlmostEqual(report["min_margin_mm"], 0.056916028482, places=11)
        self.assertEqual(report["nominal_clearance_status"], "clear")
        self.assertEqual(report["clearance_status"], "tube_reserve_failed")
        source = report["tube_import"]
        self.assertIs(source["clearance_ok"], False)
        self.assertEqual(source["status"], "failed_reserve")
        self.assertEqual(source["reserve_mm"], 0.15)
        vane, = source["vanes"]
        self.assertEqual((vane["z_mm"], vane["bore_mm"]), (160, 6.8))
        self.assertEqual(vane["clearance_before_reserve_mm"], before)
        self.assertAlmostEqual(vane["margin_after_reserve_mm"], -0.091981261611, places=11)
        self.assertIn("decenter", source["not_enforced"])
        self.assertEqual(beamtube.run_case(source["source"]), tube)
        json.dumps(report, allow_nan=False)

    def test_cli_save_and_worker_recheck_the_original_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            tube = Path(folder) / "tube.json"
            path = Path(folder) / "bench.json"
            original = b'{"design": {}, "layout": [[160, 6.8]]}'
            tube.write_bytes(original)
            stdout = io.StringIO()
            with patch("sys.argv", ["bench.py", str(tube), "--save", str(path)]):
                with redirect_stdout(stdout):
                    bench.main()
            self.assertEqual(tube.read_bytes(), original)
            self.assertEqual(set(path.parent.iterdir()), {tube, path})
            output = json.loads(stdout.getvalue())
            self.assertEqual(output["clearance_status"], "tube_reserve_failed")
            saved = path.read_text(encoding="utf-8")
            result = bench_worker.calculate(dict(scene=saved, order=12, seed=17, grid=None))
            self.assertEqual(json.loads(json.dumps(result)), output)
            # An embedded verdict cannot replace validation of the fixed input.
            payload = json.loads(saved)
            payload["tube_import"]["clearance_ok"] = True
            with self.assertRaises(ValueError):
                bench.read_scene(payload)

    def test_clear_empty_and_inconclusive_are_distinct(self):
        def check(layout):
            return bench.analyse(bench.read_scene({"design": {}, "layout": layout}))

        self.assertEqual(check([[160, 7]])["clearance_status"], "clear")
        empty = check([])
        self.assertIsNone(empty["clearance_status"])
        self.assertEqual(empty["tube_import"]["status"], "no_vanes")
        # A shortfall smaller than the tube solver's 1e-12 mm comparison allowance.
        borderline = check([[160, 6.8919812616109]])
        self.assertTrue(borderline["tube_import"]["clearance_ok"])
        self.assertLess(borderline["tube_import"]["vanes"][0]["margin_after_reserve_mm"], 0)
        self.assertEqual(borderline["tube_import"]["status"], "inconclusive")
        self.assertEqual(borderline["clearance_status"], "unresolved")

    def test_numpy_tube_inputs_use_replay_precision_before_checking_reserve(self):
        # The exact value of this float32 waist is slightly larger than 2.2 mm.
        data = {"design": {"waist": np.float32(2.2), "grid": np.int64(19)},
                "layout": [[np.int32(160), 6.891981261611416]]}
        scene = bench.from_tube(data)
        self.assertEqual(scene.tube_import.status, "failed_reserve")
        self.assertEqual(bench.read_scene(json.loads(scene.json())), scene)

    def test_source_history_survives_edits_and_sweep(self):
        data = {"design": {"exclude": [[20, 30]]}, "layout": [[80, 7], [160, 6.8]]}
        imported = bench.read_scene(data)
        data["design"]["exclude"][0][0] = 99
        data["layout"][1][1] = 7
        self.assertEqual(imported.tube_import.design.exclude, ((20, 30),))
        self.assertEqual(imported.tube_import.layout[1], (160, 6.8))
        scene = replace(
            imported,
            sources=[bench.Source("Emitter", (0, 0, 0))],
            receivers=[bench.Disk("Detector", (320, 0, 0), az=180)],
        )
        row, = bench.sweep(scene, 1, [0], scales=[1.1], order=5)
        self.assertEqual(row["nominal_clearance_status"], "clear")
        self.assertEqual(row["tube_reserve_status"], "failed_reserve")
        self.assertFalse(row["clear"])
        solid = replace(scene.plates[1], opening="solid")
        edited = scene.change("plates", 1, solid)
        self.assertEqual(bench.analyse(edited)["clearance_status"], "axis_contact")
        baffle = ProfileBaffle("Profile", (30, 0, 0), AxisymmetricProfile.cylinder(10, 5, 1))
        with_profile = replace(edited, baffles=[baffle])
        self.assertEqual(bench.read_scene(json.loads(with_profile.json())), with_profile)


class NumericAndImmutabilityTests(unittest.TestCase):
    def test_numpy_inputs_are_native_and_serializable(self):
        bench.numbers([np.float64(3), np.float32(2), np.int64(-1), np.uint16(5)])
        base = bench.demo()
        plate = replace(base.plates[0], center=[np.int64(118), 0, 0],
                        hole=[np.float32(10), np.uint32(5)], az=np.float32(20))
        beam = replace(base.beams[0], wavelength_nm=np.int64(1064))
        scene = replace(base, plates=[plate], beams=[beam, base.beams[1]])
        self.assertEqual(json.loads(scene.json()), json.loads(base.json()))
        self.assertIs(type(plate.hole[0]), float)
        self.assertIs(type(beam.wavelength_nm), int)
        opts = dict(order=np.uint8(8), seed=np.int64(17))
        report = bench.analyse(scene, **opts)
        self.assertEqual(report, bench.analyse(base, order=8))
        rows = bench.sweep(scene, np.int32(0), [np.int32(20)], [np.float32(1)], **opts)
        json.dumps([report, rows], allow_nan=False)
        result = bench.clearance_report(beam, plate, precision=np.float64(0.002),
                                        max_depth=np.int32(45), max_points=np.uint16(32768),
                                        ellipse_max_iter=np.int64(64))
        self.assertEqual(result, bench.clearance_report(beam, plate))

    def test_reject_booleans_nonfinite_and_out_of_range_scalars(self):
        invalid = [True, False, np.bool_(True), math.nan, math.inf, -math.inf,
                   np.float32(np.nan), np.float64(np.inf), np.float32(-np.inf)]
        scene = bench.demo()
        for value in invalid + [np.int64(-(2**63)), np.uint64(2**64 - 1), 100000001]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    bench.numbers([value])
                with self.assertRaises(ValueError):
                    replace(scene.beams[0], reserve=value)
                with self.assertRaises(ValueError):
                    replace(scene.plates[0], center=[1, value, 2])
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    bench.clearance_report(scene.beams[0], scene.plates[0], precision=value)
                with self.assertRaises(ValueError):
                    bench.ellipse_signed_distance([[1, 1]], (2, 3), rtol=value)
        for value in invalid + [8.0, np.float64(8)]:
            with self.subTest(count=value):
                with self.assertRaises(ValueError):
                    bench.analyse(scene, order=value)
                with self.assertRaises(ValueError):
                    bench.clearance_report(scene.beams[0], scene.plates[0], max_depth=value)

    def test_vectors_collections_and_json_round_trip(self):
        point, end, outer, hole = [0, 0, 0], [100, 0, 0], [12, 15], [4, 4]
        beam = bench.Beam("B", point, end, enabled=False)
        plate = bench.Plate("P", point, outer=outer, hole=hole)
        baffle = ProfileBaffle("Profile", point, AxisymmetricProfile.cylinder(10, 5, 1))
        lists = [[beam, bench.return_leg(beam)], [plate], [bench.Source("S", point)],
                 [bench.Disk("D", end)], [baffle]]
        scene = bench.Bench(*lists)
        text = scene.json()
        for values in [point, end, outer, hole, *lists]:
            values.clear()
        self.assertEqual(scene.json(), text)
        for original, schema in [(scene, "vaneplan.bench/2"),
                                 (replace(scene, baffles=[]), "vaneplan.bench/1")]:
            payload = json.loads(original.json())
            self.assertEqual(payload["schema"], schema)
            self.assertNotIn("tube_import", payload)
            restored = bench.read_scene(payload)
            self.assertEqual(restored, original)
            self.assertEqual(restored.json(), original.json())
            for obj in (original, restored):
                for seq in (obj.beams, obj.plates, obj.receivers, obj.sources, obj.baffles,
                            obj.beams[0].start, obj.beams[0].end, obj.beams[1].start,
                            obj.beams[1].end, obj.plates[0].center, obj.plates[0].hole,
                            obj.plates[0].outer, obj.sources[0].center, obj.receivers[0].center):
                    with self.assertRaises(TypeError):
                        seq[0] = 0


if __name__ == "__main__":
    unittest.main()
