"""Source-only drawing acceptance checks. Qt remains optional."""

import importlib.util
import os
import unittest
from dataclasses import replace
from time import monotonic

import numpy as np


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
