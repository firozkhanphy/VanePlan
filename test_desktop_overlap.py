"""Spatial measurements through the technical workstation and its real Qt worker."""

import importlib.util
import json
import os
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from optical_trace import Settings, SpatialOverlap, compare_spatial_overlap, trace
from technical_view.example import drawing_bench
from test_desktop import idle, wait_for


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "desktop extra required")
class DesktopOverlap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from technical_view.workbench import Workbench

        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.workbench = Workbench

    def setUp(self):
        self.w = self.workbench()
        self.w.abandon = lambda: True
        self.w.warn = self.fail
        self.addCleanup(self.w.close)
        self.region = SpatialOverlap("D2", 0, 0, 3)
        self.project = replace(
            self.w.project,
            settings=Settings(15, 8, seed=17),
            overlap=self.region,
            science_detector_id="D1",
        )

    def verify(self, scene, settings, region):
        w = self.w
        w.run_button.click()
        job = w.jobs.current
        self.assertEqual(job.overlap, region)
        self.assertEqual(job.science_detector_id, "D1")
        idle(w)
        expected = trace(scene, settings, overlap=region, baffle_diagnostics=True)
        self.assertEqual(w.result, expected)
        return w.result

    def test_horizontal_worker_exclusion_export_and_replay(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        from bench_jobs import TraceProject

        w = self.w
        w.reset(self.project)
        scene = drawing_bench()
        bare = replace(scene, surfaces=tuple(s for s in scene.surfaces if s.id != "S1"))
        w.items["S1"].setCheckState(1, Qt.CheckState.Unchecked)
        baseline = self.verify(bare, self.project.settings, self.region)
        w.capture()
        with TemporaryDirectory() as tmp:
            assembly = Path(tmp) / "assembly.json"
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                w.save_as(assembly)
            self.assertEqual(TraceProject.read(json.loads(assembly.read_text())), self.project)
            self.assertNotIn("S1", w.project.job().scene)
            w.items["S1"].setCheckState(1, Qt.CheckState.Checked)
            self.assertIsNone(w.result)
            candidate = self.verify(scene, self.project.settings, self.region)
            expected = compare_spatial_overlap(baseline, candidate, science_detector_id="D1")
            self.assertEqual(w.overlap_comparison, expected)
            pair = expected["overlap_scattered"]
            self.assertEqual((pair["baseline"]["hits"], pair["candidate"]["hits"]), (32, 15))
            self.assertAlmostEqual(pair["decrease_w"]["power_w"] * 1e9, 64.85, places=2)
            self.assertAlmostEqual(pair["decrease_w"]["standard_error_w"] * 1e9, 13.45, places=2)
            self.assertTrue(expected["flags"]["weak_baseline_overlap"])
            self.assertEqual(expected["science_unscattered"]["transmission_ratio"], 1.0)
            w.select("S1")
            w.toggle_visibility()
            self.assertIs(w.result, candidate)
            self.assertEqual(w.project.job(), self.project.job())

            output = Path(tmp) / "pair.json"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(output), "")):
                w.export()
            data = json.loads(output.read_text())
            self.assertEqual(data.pop("spatial_overlap_comparison"), expected)
            for record, original in ((data.pop("baseline"), baseline), (data, candidate)):
                restored = TraceProject.read(record)
                self.assertEqual(restored.science_detector_id, record.pop("science_detector_id"))
                self.assertEqual(record, original)
                w.reset(restored)
                w.run()
                idle(w)
                self.assertEqual(w.result, original)

    def test_cancel_retry_late_result_and_incompatible_baseline(self):
        w = self.w
        w.reset(replace(self.project, settings=Settings(12, 2)))
        w.run()
        wait_for(lambda: w.jobs.sent is not None)
        w.cancel()
        self.assertIsNone(w.result)
        w.activity.again.click()
        idle(w)
        original = w.result
        old = w.project.job()
        w.capture()
        for change in (dict(overlap=replace(self.region, u_mm=1)), dict(science_detector_id="D2")):
            w.run()
            w.commit(replace(w.project, **change), "D2")
            self.assertNotEqual(old, w.project.job())
            self.assertIsNone(w.jobs.current)
            self.assertIsNone(w.result)
            self.assertIsNone(w.overlap_comparison)
            w.run()
            w.completed(old, original)
            self.assertIsNone(w.result)
            idle(w)
            self.assertIsNone(w.overlap_comparison)
            self.assertIsNone(w.results.baseline)
            self.assertTrue(w.overlap_issue)
            if "overlap" in change:
                self.assertFalse(w.project.job().matches(original))
            w.revert()
            self.assertEqual(w.project.job(), old)
            self.assertIsNone(w.result)

    def test_old_projects_drafts_and_invalid_inputs(self):
        from PySide6.QtWidgets import QFileDialog

        from bench_jobs import TraceProject

        w = self.w
        legacy = w.project.document()
        self.assertNotIn("overlap", legacy)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.json"
            path.write_text(json.dumps(legacy))
            w.reset(self.project)
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                w.open()
            self.assertIsNone(w.project.overlap)
            self.assertIsNone(w.project.job().science_detector_id)
            self.assertEqual(w.project.document(), legacy)
        draft = replace(self.project, parts=self.project.parts[1:])
        self.assertEqual(TraceProject.read(draft.document()), draft)
        valid = self.project.document()
        for key, value in (
            ("radius_mm", 0),
            ("v_mm", float("nan")),
            ("units", "m"),
            ("detector_id", "S1"),
        ):
            with self.assertRaises(ValueError):
                TraceProject.read(dict(valid, overlap={**valid["overlap"], key: value}))
        for uid in (None, "M1", "missing"):
            with self.assertRaises(ValueError):
                TraceProject.read(dict(valid, science_detector_id=uid))
        w.reset(self.project)
        for uid in ("D1", "D2"):
            w.select(uid)
            with patch.object(w, "warn") as warning:
                w.delete()
                warning.assert_called_once()
            self.assertEqual(w.project, self.project)

    def test_dialog_commit_cancel_disable_and_undo(self):
        from PySide6.QtCore import QTimer

        from technical_view.footprint import FootprintDialog

        w = self.w
        w.reset(replace(w.project, settings=Settings(10, 2)))
        w.select("D2")
        errors = []

        def enter():
            dialog = self.app.activeModalWidget()
            try:
                self.assertIsInstance(dialog, FootprintDialog)
                self.assertFalse(dialog.enabled.isChecked())
                dialog.enabled.click()
                self.assertFalse(dialog.apply.isEnabled())
                dialog.receiver.setCurrentIndex(dialog.receiver.findData("D2"))
                dialog.science.setCurrentIndex(dialog.science.findData("D1"))
                for invalid in ("", "0", "-1", "1e10", "nan", "inf", "x"):
                    dialog.radius.setText(invalid)
                    self.assertFalse(dialog.apply.isEnabled())
                dialog.u.setText("1.123456789012345")
                dialog.v.setText("-2.5")
                dialog.radius.setText("3")
                self.assertTrue(dialog.apply.isEnabled())
                dialog.apply.click()
            except Exception as error:
                errors.append(error)
                dialog.reject()

        QTimer.singleShot(0, enter)
        w.edit_region.click()
        if errors:
            raise errors[0]
        region = SpatialOverlap("D2", 1.123456789012345, -2.5, 3)
        self.assertEqual(w.project.overlap, region)
        run = self.verify(drawing_bench(), w.project.settings, region)

        def change(apply):
            dialog = self.app.activeModalWidget()
            dialog.enabled.click()
            if apply:
                dialog.apply.click()
            else:
                dialog.reject()

        QTimer.singleShot(0, lambda: change(False))
        w.footprint_action.trigger()
        self.assertIs(w.result, run)
        QTimer.singleShot(0, lambda: change(True))
        w.footprint_action.trigger()
        self.assertIsNone(w.project.overlap)
        self.assertIsNone(w.overlay.region)
        self.assertIsNone(w.result)
        self.assertEqual(w.footprint.grid.rowCount(), 0)
        w.revert()
        self.assertEqual(w.project.overlap, region)

    def folded(self, settings, radius, stop=None):
        from bench_desktop import folded_project
        from bench_jobs import Part
        from optical_trace.example import experiment

        region = replace(self.region, radius_mm=radius)
        bare = replace(
            folded_project(), settings=settings, overlap=region, science_detector_id="D1"
        )
        scene = experiment()
        if stop:
            self.w.commit(replace(bare, parts=(*bare.parts, Part("Stop", stop))), "D2")
            scene = replace(scene, surfaces=(*scene.surfaces, stop))
        else:
            self.w.reset(bare)
        return self.verify(scene, settings, region)

    def test_point_launch_thin_reference_aperture(self):
        from optical_trace.example import experiment

        settings = Settings(order=12, replicates=8, seed=17, launch="chief")
        thin = next(s for s in experiment(True).surfaces if s.id == "B")
        for radius in (3, 5):
            self.folded(settings, radius)
            self.w.capture()
            self.folded(settings, radius, thin)
            comparison = self.w.overlap_comparison
            self.assertEqual(comparison["detector"]["radius_mm"], 10)
            pair = comparison["overlap_scattered"]
            # Independent integral for point illumination. The halfway R2 stop
            # projects to an R4 disk, leaving the full R3 footprint unchanged.
            for key, r in (("baseline", radius), ("candidate", min(4, radius))):
                reference = 500e-6 * r**2 / (5000 + r**2)
                stat = pair[key]
                self.assertAlmostEqual(stat["power_w"], reference, delta=stat["standard_error_w"])
            if radius == 3:
                self.assertEqual(pair["decrease_w"]["power_w"], 0)
                self.assertGreater(comparison["total_scattered"]["decrease_w"]["power_w"], 7e-6)
            else:
                decrease = pair["decrease_w"]
                reference = 500e-6 * (25 / 5025 - 16 / 5016)
                self.assertAlmostEqual(
                    decrease["power_w"], reference, delta=decrease["standard_error_w"]
                )

    def test_gaussian_finite_cylinder_and_moved_clear(self):
        from test_baffle_editor import Profile, folded_stop

        settings = Settings(15, 8, seed=17)
        baseline = self.folded(settings, 5)
        self.w.capture()
        cylinder = Profile.cylinder(20, 2, 4)
        intercept = self.folded(settings, 5, folded_stop(cylinder))
        self.assertGreater(
            self.w.overlap_comparison["overlap_scattered"]["decrease_w"]["power_w"], 0
        )
        clear = self.folded(settings, 5, folded_stop(cylinder, center=(175, 0, 25)))
        self.assertEqual(clear["spatial_overlap"], baseline["spatial_overlap"])
        self.assertNotEqual(intercept["spatial_overlap"], baseline["spatial_overlap"])
        for run in (baseline, intercept, clear):
            self.assertAlmostEqual(run["detectors"]["D1"]["by_scatter_order"][0]["power_w"], 0.99)

    def test_rotated_offset_clipping_map_and_resolution_independence(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from bench_jobs import Part, TraceProject
        from optical_trace.example import experiment
        from technical_view.footprint import footprint_rect

        w = self.w
        w.resize(1280, 760)
        w.show()
        region = SpatialOverlap("D2", 8, 4, 5)
        settings = Settings(12, 4, launch="chief", examples_per_family=2)
        scene = experiment()
        sensor = next(s for s in scene.surfaces if s.id == "D2")
        rolled = replace(sensor, frame=replace(sensor.frame, u=sensor.frame.v))

        def measure(pixels):
            surfaces = tuple(
                replace(rolled, pixels=pixels) if s.id == "D2" else s for s in scene.surfaces
            )
            parts = tuple(Part(s.id, s) for s in (scene.laser, *surfaces))
            w.commit(TraceProject(parts, settings, overlap=region, science_detector_id="D1"), "D2")
            return self.verify(replace(scene, surfaces=surfaces), settings, region)

        run = measure(16)
        self.assertEqual(run["spatial_overlap"]["clipping"]["status"], "partial")
        self.assertIn("Clipped", w.footprint.notes.text())
        self.app.processEvents()
        sensor_map = w.maps.map
        square = sensor_map.square()
        disk = footprint_rect(square, sensor_map.radius, w.overlay.region)
        self.assertAlmostEqual(disk.width(), square.width() / 2)
        self.assertAlmostEqual(disk.center().x(), square.x() + 0.9 * square.width())
        self.assertAlmostEqual(disk.center().y(), square.y() + 0.3 * square.height())
        # Inspect the actual amber stroke on the active face, well away from the rim.
        image = sensor_map.grab().toImage()
        x = round(disk.left() * image.devicePixelRatio())
        y = round(disk.center().y() * image.devicePixelRatio())
        stripe = [image.pixelColor(i, y) for i in range(x - 2, x + 3)]
        self.assertTrue(
            any(c.red() > 195 and 110 < c.green() < 210 and c.blue() < 100 for c in stripe)
        )
        w.capture()
        job = w.project.job()
        w.maps.units.setCurrentIndex(1)
        w.view.fit(55, 30)
        QTest.mouseClick(sensor_map, Qt.MouseButton.LeftButton, pos=square.center().toPoint())
        self.assertIsNotNone(w.results.pixel)
        w.results.tabs.setCurrentIndex(w.summary)
        w.overview.units.setCurrentIndex(1)
        self.assertEqual(w.overview.map.measurement, run["spatial_overlap"])
        w.overview.target.setCurrentText("D1")
        self.assertIsNone(w.overview.map.measurement)
        w.select("D1")
        self.assertIsNone(w.overlay.region)
        self.assertEqual(w.project.job(), job)
        self.assertIs(w.result, run)
        one = measure(1)
        self.assertEqual(one["spatial_overlap"], run["spatial_overlap"])
        self.assertTrue(w.overlap_issue)
        self.assertIsNone(w.overlap_comparison)
        self.assertIn("blocked", w.footprint.notes.text())
        self.assertIn("blocked", w.notice.text())
        w.capture()
        self.assertNotIn("blocked", w.notice.text())
        self.assertIn("eight scrambles", w.notice.text())
        self.assertTrue(w.overlap_comparison["flags"]["clipped_region"])

    def test_no_hits_science_loss_and_truncation(self):
        from optical_trace.example import experiment

        w = self.w
        thin = next(s for s in experiment(True).surfaces if s.id == "B")
        # Off-center bore misses the incident axis. Material blocks the science beam.
        blocker = replace(thin, plate=replace(thin.plate, center=(50, 5, 0), az=0, el=0))
        settings = Settings(12, 4, launch="chief")
        self.folded(settings, 5)
        w.capture()
        self.folded(settings, 5, blocker)
        self.assertTrue(w.overlap_comparison["flags"]["science_loss_sampled"])
        self.assertIn("Science unresolved", w.footprint.notes.text())
        self.assertIn("Unresolved", w.footprint.grid.item(0, 4).text())
        self.assertNotIn("100%", w.footprint.grid.item(0, 4).text())
        self.assertIsNone(w.overlap_comparison["overlap_scattered"]["reduction_fraction"])
        limited = replace(settings, max_specular=0, replicates=1)
        self.folded(limited, 5)
        w.capture()
        self.folded(limited, 5, thin)
        self.assertTrue(w.overlap_comparison["flags"]["truncated_interaction_limit"])
        self.assertIn("Truncated", w.footprint.grid.item(0, 4).text())
        self.assertIn("Single scramble", w.footprint.notes.text())
