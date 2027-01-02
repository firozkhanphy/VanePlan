"""Technical drawing acceptance checks. Qt remains optional."""

import importlib.util
import os
import unittest
from dataclasses import replace
from time import monotonic

import numpy as np
from test_baffle_editor import BaffleFixture, Profile, folded_stop


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "desktop extra required")
class TechnicalViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from optical_trace import Settings, trace
        from optical_trace.example import experiment

        cls.app = QApplication.instance() or QApplication([])
        cls.scene = experiment(True)
        cls.result = trace(cls.scene, Settings(12, 2, examples_per_family=2))

    def test_scatter_transition_and_end(self):
        from technical_view.viewport import segments

        steps = [
            {"event": e, "position_mm": (i, 0, 0)}
            for i, e in enumerate(("launch", "specular", "lambertian", "specular", "absorb"))
        ]
        lines = list(segments({"steps": steps}))
        self.assertEqual([x[1] for x in lines], [False, False, True, True])
        self.assertEqual(lines[-1][0][1].tolist(), [4, 0, 0])
        steps[-1].update(event="escape", position_mm=None)
        self.assertEqual(len(list(segments({"steps": steps}))), 3)

    def test_camera_plate_opening_and_pick(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        from optical_trace import Absorber
        from technical_view.viewport import TechnicalView

        plate = next(o for o in self.scene.surfaces if isinstance(o, Absorber))
        scene = replace(self.scene, surfaces=(plate,))
        v = TechnicalView()
        v.resize(690, 440)
        v.set_layer("mounts", False)
        v.set_layer("labels", False)
        v.set_scene(scene)
        v.fit(180, 45)
        v.show()
        self.app.processEvents()
        v.grab()

        def pos(offset):
            screen = v.camera().project(
                np.array(plate.plate.center) + plate.plate.axes[:, 0] * offset
            )
            return QPoint(*np.rint(screen).astype(int).tolist())

        def owner(offset):
            point = pos(offset)
            x, y = np.floor(np.array(point.toTuple()) * v._draft.sampling).astype(int)
            return v._draft.owner[y, x]

        self.assertEqual(owner(0), 0)
        self.assertEqual(owner(6), 2)
        keys = []
        v.picked.connect(keys.append)
        QTest.mouseClick(v, Qt.MouseButton.LeftButton, pos=pos(6))
        self.assertEqual(keys, [plate.id])
        larger = replace(plate, plate=replace(plate.plate, hole=(9, 9), thickness=3))
        v.set_scene(replace(scene, surfaces=(larger,)))
        v.grab()
        self.assertEqual(owner(6), 0)
        self.assertEqual(owner(12), 2)
        v.close()

    def test_layers_and_maps_never_change_results(self):
        import json

        from technical_view.readout import Overview
        from technical_view.viewport import TechnicalView

        v = TechnicalView()
        v.resize(700, 470)
        v.set_scene(self.scene)
        v.set_result(self.result)
        reference = json.dumps(self.result, sort_keys=True)
        for az, el in [(-34, 29), (90, 0), (0, 90)]:
            v.fit(az, el)
            v.set_layer("mounts", el != 0)
            v.set_layer("normals", True)
            v.select("B")
            v.set_visible("M", el != 90)
            v.grab()
        r = Overview()
        r.populate(self.result, self.result)
        r.target.setCurrentText("D2")
        r.units.setCurrentIndex(1)
        self.assertAlmostEqual(
            np.nansum(r.map.array * np.asarray(r.map.data["area_m2"])),
            self.result["detectors"]["D2"]["power_w"],
            places=14,
        )
        self.assertEqual(json.dumps(self.result, sort_keys=True), reference)
        v.set_scene(replace(self.scene, laser=replace(self.scene.laser, power_w=0.1)))
        self.assertIsNone(v.result)
        with self.assertRaises(ValueError):
            v.set_result(self.result)
        v.close()
        r.close()

    def workbench(self):
        from technical_view.workbench import Workbench

        w = Workbench()
        w.abandon = lambda: True
        self.addCleanup(w.close)
        return w

    def edit(self, window, key, value):
        from PySide6.QtTest import QTest

        field = window.inspector.fields[key]
        field.selectAll()
        QTest.keyClicks(field, str(value))

    def test_inspector_undo_and_snapshot(self):
        from bench_jobs import TraceProject

        w = self.workbench()
        original = w.view.scene
        self.assertEqual(TraceProject.read(w.project.document()), w.project)
        w.select("M1")
        self.edit(w, "Azimuth", 41)
        self.edit(w, "X", -10)
        self.edit(w, "radius", 18)
        self.assertTrue(w.apply())
        obj = w.inspector.part.optic
        self.assertEqual(obj.frame.center_mm[0], -10)
        self.assertEqual(obj.radius_mm, 18)
        np.testing.assert_allclose(
            obj.frame.normal, [np.cos(np.radians(41)), np.sin(np.radians(41)), 0]
        )
        w.undo.trigger()
        self.assertEqual(w.view.scene, original)

    def test_trace_cancel_retry_and_stale(self):
        from PySide6.QtTest import QTest

        from optical_trace import Settings

        w = self.workbench()
        w.reset(replace(w.project, settings=Settings(13, 2, examples_per_family=2)))
        w.run()
        self.assertTrue(w.stop.isEnabled())
        w.cancel()
        self.assertIsNone(w.jobs.current)
        w.run()
        deadline = monotonic() + 60
        while w.jobs.busy and monotonic() < deadline:
            QTest.qWait(20)
        self.assertIsNotNone(w.view.result, w.statusBar().currentMessage())
        self.assertFalse(w.stop.isEnabled())
        self.assertEqual(w.overview.totals.rowCount(), 2)
        w.select("D2")
        self.assertIsNone(w.view.path)
        self.assertIn("hits", w.sampling.text())
        w.choose_row(0, 0)
        self.assertIsNotNone(w.view.path)
        self.assertEqual(w.view.path["steps"][-1]["component"], "D2")
        w.pick_pixel((0, 0))
        self.assertIsNone(w.view.path)
        w.all_paths()
        self.assertFalse(w.view.suppress_paths)
        job = w.project.job()
        w.select("S1")
        w.toggle_visibility()
        self.assertIn("S1", w.view.hidden)
        self.assertEqual(w.project.job(), job)
        w.toggle_visibility()
        self.edit(w, "thick", 1.0)
        self.assertIsNone(w.view.result)
        self.assertEqual(w.overview.totals.rowCount(), 0)
        self.assertTrue(w.apply())
        self.assertEqual(w.project.part("S1").optic.plate.thickness, 1.0)
        w.undo.trigger()

    def test_stop_inclusion_and_replay(self):
        from PySide6.QtCore import Qt

        from optical_trace import Settings, trace
        from technical_view.records import RayInspector

        w = self.workbench()
        w.reset(replace(w.project, settings=Settings(13, 2, examples_per_family=2)))

        def replay():
            job = w.project.job()
            w.submitted = job
            report = trace(w.view.scene, job.settings)
            w.completed(job, report)
            self.assertIs(w.result, report)
            return report

        original = w.project.job()
        first = replay()
        w.select("S1")
        w.toggle_visibility()
        self.assertIn("Hidden but still traced", w.state_note.text())
        self.assertIs(w.result, first)
        self.assertEqual(w.project.job(), original)
        w.items["S1"].setCheckState(1, Qt.CheckState.Unchecked)
        self.assertIsNone(w.view.result)
        self.assertIsNone(w.result)
        self.assertIn("Excluded", w.state_note.text())
        self.assertNotIn("S1", w.project.job().scene)
        self.assertIsNotNone(w.project.part("S1"))
        w.completed(original, first)
        self.assertIsNone(w.result)
        second = replay()
        self.assertNotEqual(first["scene_sha256"], second["scene_sha256"])
        self.assertGreater(second["detectors"]["D2"]["hits"], first["detectors"]["D2"]["hits"])
        self.assertEqual(second["detectors"]["D1"]["pixel_w"], first["detectors"]["D1"]["pixel_w"])
        w.undo.trigger()
        self.assertIsNone(w.result)
        self.assertEqual(w.project.job(), original)
        self.assertEqual(replay(), first)
        w.select("D2")
        self.assertIsNone(w.view.path)
        f = w.results.families[0]
        used = {tuple(x["pixel_vu"]) for x in f["examples"]}
        missing = next(
            divmod(int(k), 16) for k in f["pixel_w_by_index"] if divmod(int(k), 16) not in used
        )
        w.pick_pixel(missing)
        w.choose_row(0, 0)
        self.assertTrue(w.view.suppress_paths)
        self.assertIsNone(w.view.path)
        w.pick_pixel(next(iter(used)))
        self.assertIsNone(w.view.path)
        w.choose_row(0, 0)
        self.assertEqual(tuple(w.view.path["pixel_vu"]), w.results.pixel)
        dialog = RayInspector(w, first, w.view.path)
        self.assertEqual(dialog.record, w.view.path)
        self.assertEqual(dialog.table.rowCount(), 3)
        self.assertIn("Lambertian", dialog.note.text())
        dialog.close()

    def test_shift_drag_keeps_camera_angle(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        w = self.workbench()
        v = w.view
        start = (v.az, v.el)
        shift = Qt.KeyboardModifier.ShiftModifier
        QTest.mousePress(v, Qt.MouseButton.LeftButton, shift, QPoint(3, 5))
        QTest.mouseMove(v, QPoint(23, 16))
        QTest.mouseRelease(v, Qt.MouseButton.LeftButton, shift, QPoint(23, 16))
        self.assertEqual(start, (v.az, v.el))
        np.testing.assert_array_equal(v.pan, [20, 11])

    def test_incomplete_documents(self):
        from optical_trace import Mirror

        w = self.workbench()
        w.blank()
        w.view.grab()
        w.create(Mirror)
        self.assertIsNone(w.view.scene)
        w.view.grab()
        self.assertEqual(len(w.view.objects), 1)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "desktop extra required")
class DrawingBaffles(BaffleFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import bench_desktop as ui
        from technical_view.theme import font

        cls.ui = ui
        cls.app = ui.QApplication.instance() or ui.QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setFont(font())

    def setUp(self):
        from technical_view.workbench import Workbench

        self.w = w = Workbench()
        w.abandon = lambda: True
        self.addCleanup(w.close)
        w.resize(1280, 760)
        w.example()
        w.show()
        self.app.processEvents()
        self.assertTrue(w.baffle_action.isEnabled())

    def test_worker_inclusion_visibility_and_undo(self):
        from PySide6.QtCore import Qt
        from optical_trace import Settings
        from test_desktop import wait_for

        w = self.w
        absent = self.verify_trace()
        w.capture()
        self.dialog(lambda d: self.assertEqual(d.kind, "cylinder"))
        self.assert_cleared()
        stop = folded_stop(Profile.cylinder(20, 2, 4))
        intercepted = self.verify_trace(stop)
        self.assertEqual(intercepted["detectors"]["D2"]["hits"], 364)
        self.assertEqual(absent["detectors"]["D2"]["hits"], 2579)
        w.results.tabs.setCurrentIndex(2)  # Compare
        self.assertIn("85.886%", w.results.table.item(3, 4).text())
        w.select("D2")
        self.assertIsNone(w.view.path)
        w.choose_row(0, 0)
        record = w.view.path
        self.assertIsNotNone(record)
        w.view.grab()
        self.assertIs(w.view._legs[0], record)
        # Compare the endpoint arrays used for drawing directly with the
        # worker record, independently of the segment generator.
        for i, group in enumerate(w.view._legs[1]):
            expected = [s["position_mm"] for s in record["steps"][i : i + 2]]
            np.testing.assert_array_equal(group[0], expected)
        self.assertEqual([s["component"] for s in record["steps"]], ["L", "M", "D2"])
        checked = 0
        for f in intercepted["families"]:
            for rec in f["examples"]:
                if rec["steps"][-1]["component"] == "B":
                    w.inspect_example(rec)
                    w.view.grab()
                    np.testing.assert_array_equal(
                        w.view._legs[1][1][-1, 1], rec["steps"][-1]["position_mm"]
                    )
                    self.assertEqual(rec["steps"][-1]["event"], "absorb")
                    checked += 1
        self.assertGreater(checked, 0)

        w.select("B")
        job = w.project.job()
        w.toggle_visibility()
        self.assertIn("B", w.view.hidden)
        self.assertIs(w.view.result, intercepted)
        self.assertEqual(w.project.job(), job)
        self.assertEqual(self.verify_trace(stop), intercepted)
        w.items["B"].setCheckState(1, Qt.CheckState.Unchecked)
        self.assert_cleared()
        self.assertEqual(w.view.excluded, {"B"})
        self.assertNotIn("B", w.view.hidden)
        self.assertIsNotNone(w.project.part("B"))
        self.assertEqual(self.verify_trace(), absent)
        w.undo.trigger()
        self.assert_cleared()
        self.assertEqual(w.project.job(), job)
        w.commit(replace(w.project, settings=Settings(order=17, replicates=32)), "B")
        w.run()
        wait_for(lambda: w.jobs.sent is not None)
        stale = w.submitted
        self.dialog(lambda d: d.fields["X"].setText("175"), new=False)
        self.assert_cleared()
        self.assertIsNone(w.view.result)
        w.commit(replace(w.project, settings=Settings(order=15, replicates=8, seed=17)), "B")
        w.completed(stale, intercepted)
        self.assertIsNone(w.view.result)
        clear = self.verify_trace(folded_stop(stop.plate.profile, (175, 0, 25)))
        self.assertEqual(clear["detectors"], absent["detectors"])
        self.assertEqual(clear["accounting"], absent["accounting"])
        self.assertEqual(len({r["scene_sha256"] for r in (absent, intercepted, clear)}), 3)
        w.delete()
        self.assert_cleared()
        self.assertEqual(self.verify_trace(), absent)
        w.undo.trigger()
        self.assertEqual(w.project.part("B").optic.plate.center, (175, 0, 25))

    def test_profile_sweep_and_report_import(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json
        from unittest.mock import patch

        w = self.w
        self.dialog(lambda d: self.choose(d, "cone"))
        for profile in (Profile.cone(20, 2, 4, 4), Profile.cone(20, 4, 2, 4)):
            if profile.stations[0][1] == 4:
                self.dialog(lambda d: d.flip.click(), new=False)
            self.verify_trace(folded_stop(profile))
            w.select("B")
        self.dialog(lambda d: self.choose(d, "double"), new=False)
        self.verify_trace(folded_stop(Profile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)))
        w.select("B")
        stations = ((-2, 6), (-1, 1.5), (0.75, 1.5), (2, 3))

        def custom(d):
            d.copy.click()
            for i, (z, r) in enumerate(stations):
                d.table.cellWidget(i, 0).setText(str(z))
                d.table.cellWidget(i, 1).setText(str(r))

        self.dialog(custom, new=False)
        report = self.verify_trace(folded_stop(Profile(20, stations)))
        with TemporaryDirectory() as folder:
            self.reopen(Path(folder) / "custom.json", report)
            path = Path(folder) / "report.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            with patch.object(self.ui.QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                w.open()
            self.assert_cleared()
            self.assertEqual(w.project.part("B").optic.plate.profile.stations, stations)
            w.select("B")
            w.duplicate()
            self.assertEqual(w.selection, "B2")
            self.assertEqual(w.project.part("B2").optic.plate, w.project.part("B").optic.plate)
            w.undo.trigger()
            self.assertIsNone(w.project.part("B2"))
            self.assertEqual(json.loads(w.project.job().scene), report["scene"])

    def test_profile_depth_against_analytical_sightlines(self):
        # Trace from the camera only as an independent test oracle. Production
        # rendering uses station disks and never calls the intersection engine.
        from bench import first_hit
        from technical_view.viewport import TechnicalView
        from technical_view.parts import body_pose, foot

        v = TechnicalView()
        v.resize(440, 340)
        v.set_layer("mounts", False)
        profiles = [
            Profile.cylinder(20, 4, 4),
            Profile.cone(20, 2, 8, 4),
            Profile.cone(20, 8, 2, 4),
            Profile.single_bevel(20, 3, 7, 4, bevel_length=2, side="back"),
            Profile.double_bevel(20, 2, 7, 8, 4, land_thickness=0.5),
            Profile.knife_edge(20, 2, 8, 4, 0.125, side="front"),
            Profile(20, ((50, 8), (51, 3), (52, 5), (53, 4), (54, 7))),
        ]
        for profile in profiles:
            obj = folded_stop(profile, (8, 18, -7), (29, 14, 61))
            v.set_scene(None, draft=(obj,))
            centre, axes = body_pose(obj)
            np.testing.assert_allclose(
                centre, obj.plate.center + axes[:, 2] * (profile.z_min + profile.z_max) / 2
            )
            anchor, base, _ = foot(obj, v.floor)
            local = (anchor - obj.plate.center) @ axes
            self.assertAlmostEqual(np.linalg.norm(local[:2]), 20)
            self.assertAlmostEqual(local[2], profile.z_min)
            self.assertLess(base[2], anchor[2])
            for az, el in [(29, 14), (-151, -14), (42, 26), (145, 39)]:
                with self.subTest(stations=profile.stations, direction=(az, el)):
                    v.fit(az, el)
                    v._render()
                    d = v._draft
                    cam = d.camera
                    y, x = np.mgrid[5 : d.z.shape[0] : 11, 7 : d.z.shape[1] : 13]
                    pixels = np.column_stack((x.ravel(), y.ravel()))
                    plane = (
                        cam.origin
                        + (((pixels + 0.5) / d.sampling - cam.offset) / cam.scale)
                        @ cam.basis[:, :2].T
                    )
                    ahead = 100 * cam.basis[:, 2]
                    hit = first_hit(obj.plate, plane + ahead, plane - ahead)
                    owners = d.owner[y, x].ravel()
                    np.testing.assert_array_equal(owners, np.isfinite(hit))
                    use = np.isfinite(hit)
                    np.testing.assert_allclose(
                        d.z[y, x].ravel()[use], 100 - 200 * hit[use], atol=2e-8, rtol=0
                    )
                    self.assertTrue(use.any())
        v.close()

    def test_offset_pick_occlusion_fit_measure_and_navigation(self):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtTest import QTest
        from optical_trace import Detector, Frame
        from technical_view.parts import pose, body_pose
        from bench_jobs import TraceProject, Part

        obj = folded_stop(Profile(20, ((50, 3), (51, 2), (54, 6))), (13, -3, 21), (32, 103, -13))
        origin, axes = pose(obj)
        mid, _ = body_pose(obj)
        detector = Detector("D", Frame(mid - 10 * axes[:, 2], axes[:, 2], axes[:, 0]), 15, 8)
        w = self.w
        w.reset(TraceProject((Part("Offset", obj), Part("Behind", detector))))
        w.select("B")
        v = w.view
        w.buttons["mounts"].setChecked(False)
        w.buttons["labels"].setChecked(False)
        w.measure.setCurrentIndex(w.measure.findData("D"))
        self.assertIn("Origins   42 mm", w.reading.text())
        v.fit(32, 103)
        v.grab()
        for pt in (origin, mid, mid + 19 * axes[:, 1]):
            x, y = v.camera().project(pt)
            self.assertTrue(0 < x < v.width() and 0 < y < v.height())
        w.frame_selected.trigger()
        v._settle.stop()
        v.grab()
        self.assertEqual(v.framed, "B")
        np.testing.assert_allclose(v.camera().project(mid), v.camera().offset, atol=1e-8)

        def click(r):
            pos = v.camera().project(mid + r * axes[:, 0])
            QTest.mouseClick(
                v, Qt.MouseButton.LeftButton, pos=QPoint(*np.rint(pos).astype(int).tolist())
            )

        click(0)
        self.assertEqual(w.selection, "D")
        click(4)
        self.assertEqual(w.selection, "B")  # inner taper occludes the detector here
        click(13)
        self.assertEqual(w.selection, "B")
        v.fit()
        self.assertIsNone(v.framed)
        start = v.az
        for button in (Qt.MouseButton.RightButton, Qt.MouseButton.LeftButton):
            QTest.mousePress(v, button, pos=QPoint(30, 40))
            QTest.mouseMove(v, QPoint(65, 49))
            QTest.mouseRelease(v, button, pos=QPoint(65, 49))
        np.testing.assert_array_equal(v.pan, [35, 9])
        self.assertNotEqual(v.az, start)
        self.app.sendEvent(
            v,
            QWheelEvent(
                QPointF(90, 90),
                QPointF(90, 90),
                QPoint(),
                QPoint(0, 120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.ScrollUpdate,
                False,
            ),
        )
        self.assertGreater(v.zoom, 1)
        QTest.keyClick(v, Qt.Key.Key_F)
        self.assertEqual(v.zoom, 1)
        np.testing.assert_array_equal(v.pan, [0, 0])
        self.assertEqual(w.project.part("B").optic, obj)
