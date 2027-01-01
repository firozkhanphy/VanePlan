"""Desktop acceptance checks against the public optical engine and the folded point limit."""

import importlib.util
import json
import os
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import optical_trace as optical
from test_desktop import idle, wait_for


@unittest.skipUnless(
    importlib.util.find_spec("PySide6"), "Install the desktop extra to exercise Qt"
)
class TraceDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import bench_desktop as ui
        from PySide6.QtTest import QTest
        from PySide6.QtCore import QPointF

        cls.Point = QPointF

        cls.ui = ui
        cls.qt = QTest
        cls.app = ui.QApplication.instance() or ui.QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(ui.STYLE)

    def setUp(self):
        self.w = w = self.ui.TraceWindow()
        w.resize(1280, 720)
        w.show()
        self.app.processEvents()
        self.errors = []
        w.warn = lambda e: self.errors.append(str(e))

    def tearDown(self):
        w = self.w
        w.abandon = lambda: True
        w.close()
        w.deleteLater()
        self.app.processEvents()
        self.assertEqual(self.errors, [])

    def edit(self, **values):
        for key, value in values.items():
            field = self.w.inspector.fields[key]
            field.selectAll()
            self.qt.keyClicks(field, str(value))
        self.assertTrue(self.w.inspector.pending)

    def settings(self, **changes):
        w = self.w
        w.commit(replace(w.project, settings=replace(w.project.settings, **changes)), w.selection)

    def run_trace(self):
        self.w.run_button.click()
        idle(self.w)
        self.assertIsNotNone(self.w.result)
        return self.w.result

    def click_row(self, index):
        table = self.w.results.table
        self.qt.mouseClick(
            table.viewport(),
            self.ui.Qt.MouseButton.LeftButton,
            pos=table.visualItemRect(table.item(index, 0)).center(),
        )
        self.app.processEvents()

    def build(self):
        w = self.w
        w.blank()
        for i in [0, 1]:
            w.add.menu().actions()[i].trigger()
        self.assertFalse(w.add.menu().actions()[0].isEnabled())
        self.edit(name="Fold mirror", Azimuth=135, Roll=180, frontspec=0.99, frontdiff=0.001)
        w.inspector.commit.click()
        w.add.menu().actions()[2].trigger()
        self.edit(name="Science")
        w.copy.click()
        self.edit(name="Stray", X=50, Y=0, Z=50, Azimuth=0, Elevation=-45)
        self.qt.keyClick(w.inspector.fields["Elevation"], self.ui.Qt.Key.Key_Return)
        self.assertFalse(w.inspector.pending)
        self.assertEqual([p.id for p in w.project.parts], ["L", "M", "D1", "D2"])
        self.assertEqual(w.project, self.ui.folded_project())

    def test_blank_build_save_reopen_trace_compare_export(self):
        w = self.w
        self.build()
        original = w.project
        with TemporaryDirectory() as directory:
            project = Path(directory) / "folded.json"
            result = Path(directory) / "run.json"
            w.save_as(project)
            w.blank()
            self.assertFalse(w.project.parts)
            with patch.object(
                self.ui.QFileDialog, "getOpenFileName", return_value=(str(project), "")
            ):
                w.open()
            self.assertEqual(w.project, original)
            self.assertFalse(w.dirty())
            before = self.run_trace()
            saved = json.loads(project.read_text())
            self.assertEqual(
                before,
                optical.trace(
                    optical.scene_from_snapshot(saved["scene"]),
                    optical.Settings(**saved["settings"]),
                ),
            )
            self.assertAlmostEqual(
                before["detectors"]["D1"]["by_scatter_order"][0]["power_w"], 0.99
            )
            self.assertAlmostEqual(before["detectors"]["D2"]["power_w"] * 1e6, 9.8, delta=0.45)
            self.click_row(1)
            self.assertEqual(w.selection, "D2")
            w.results.pin.click()
            w.add.menu().actions()[3].trigger()
            self.assertIsNone(w.result)
            self.assertIsNone(w.view.path)
            self.assertEqual(json.loads(w.reference), before)
            after = self.run_trace()
            self.assertEqual(
                after,
                optical.trace(optical.scene_from_snapshot(w.project.inputs()), original.settings),
            )
            self.assertEqual(w.results.tabs.currentIndex(), 2)
            self.assertEqual(w.selection, "D2")
            self.assertAlmostEqual(after["detectors"]["D2"]["power_w"] * 1e6, 1.6, delta=0.3)
            self.assertIn("100.000%", w.results.table.item(0, 4).text())
            a, b = (np.asarray(r["detectors"]["D2"]["replicate_w"]) for r in (before, after))
            ratio = b.mean() / a.mean()
            # Independent propagation with explicit sample covariance.
            grad = np.array([-ratio, 1]) / a.mean()
            se = np.sqrt(grad @ np.cov([a, b]) @ grad / len(a))
            self.assertEqual(
                w.results.table.item(3, 4).text(), f"{1-ratio:.3%}   ± {100*se:.3g} pp"
            )
            with patch.object(
                self.ui.QFileDialog, "getSaveFileName", return_value=(str(result), "")
            ):
                w.export()
            report = json.loads(result.read_text())
            self.assertEqual(report.pop("baseline"), before)
            self.assertEqual(report, after)
            self.assertEqual(self.ui.TraceProject.read(report).job(), w.project.job())
            w.undo.click()
            self.assertEqual(w.project, original)
            self.assertFalse(w.dirty())
            self.assertIsNone(w.result)

    def test_chief_path_power_scatter_back_and_truncation(self):
        w = self.w
        self.build()
        self.settings(order=10, replicates=2, launch="chief")
        w.select("D1")
        run = self.run_trace()
        steps = w.view.path["steps"]
        self.assertEqual([s["component"] for s in steps], ["L", "M", "D1"])
        np.testing.assert_allclose(steps[1]["outgoing"], [0, 1, 0], atol=1e-14)
        self.assertAlmostEqual(w.view.path["path_length_mm"], 200)
        w.select("L")
        self.edit(power=2)
        self.assertIsNone(w.result)
        self.assertFalse(w.results.isVisible())
        doubled = self.run_trace()
        for uid, d in run["detectors"].items():
            self.assertAlmostEqual(doubled["detectors"][uid]["power_w"], 2 * d["power_w"])
        w.select("M")
        self.edit(frontdiff=0)
        clean = self.run_trace()
        self.assertEqual(clean["detectors"]["D2"]["hits"], 0)
        self.assertIn("extinction", w.notice.text())
        w.select("D1")
        self.edit(Azimuth=90)
        reversed_run = self.run_trace()
        self.assertIn("inactive back", w.notice.text())
        self.assertFalse(reversed_run["detectors"]["D1"]["hits"])
        self.assertIsNone(w.view.path)
        self.assertAlmostEqual(reversed_run["accounting"]["sinks"]["absorb"]["power_w"], 2)
        self.settings(max_specular=0)
        truncated = self.run_trace()
        self.assertIn("truncated", w.notice.text())
        w.results.tabs.setCurrentIndex(3)
        self.assertEqual(w.results.table.item(0, 3).text(), "1.98 W")
        self.assertAlmostEqual(truncated["accounting"]["sinks"]["specular_limit"]["power_w"], 1.98)

    def test_real_path_selection_and_oriented_pixels(self):
        w = self.w
        self.settings(order=11, replicates=3)
        r = self.run_trace()
        self.click_row(0)
        self.assertEqual(w.results.tabs.currentIndex(), 1)
        self.assertEqual(len(w.results.families), 2)
        for i, f in enumerate(w.results.families):
            self.click_row(i)
            self.assertIn(w.view.path, f["examples"])
            self.assertEqual(
                [s["event"] for s in w.view.path["steps"]], [s["event"] for s in f["path"]]
            )
        w.maps.sensor.setCurrentIndex(1)
        self.assertEqual(w.selection, "D2")
        self.assertEqual(w.tree.currentItem(), w.items["D2"])
        d = r["detectors"]["D2"]
        m = w.maps.map
        self.assertIs(m.layer, d)
        power = np.asarray(d["pixel_w"])
        self.assertAlmostEqual(power.sum(), d["power_w"], places=17)
        w.maps.units.setCurrentIndex(1)
        density = np.asarray(d["irradiance_w_m2"], float)
        self.assertAlmostEqual(m.peak, np.nanmax(density))
        self.assertAlmostEqual(np.nansum(density * d["area_m2"]), d["power_w"], places=17)
        example = w.view.path
        v, u = next(
            (v, u)
            for v, u in np.argwhere(power > 0)
            if [v, u] != example["pixel_vu"] and abs(u - 7.5) < 5 and abs(v - 7.5) < 5
        )
        rct = m.square()
        point = self.Point(
            rct.x() + (u + 0.5) * rct.width() / 16, rct.bottom() - (v + 0.5) * rct.height() / 16
        )
        self.qt.mouseClick(m, self.ui.Qt.MouseButton.LeftButton, pos=point.toPoint())
        self.assertEqual(w.results.pixel, (v, u))
        self.assertIn("Different pixel", w.caption.text())
        self.assertEqual(w.view.path, example)
        self.assertIn(f"U {u}   V {v}", w.maps.readout.text())
        self.assertEqual(w.results.families[0]["pixel_w_by_index"][str(v * 16 + u)], power[v, u])
        w.maps.clear.click()
        self.assertIsNone(w.results.pixel)
        self.assertNotIn("Different pixel", w.caption.text())
        self.assertIs(w.result, r)
        self.assertFalse(w.grab().isNull())

    def test_edit_validation_pose_undo_draft_and_measurement(self):
        w = self.w
        w.blank()
        w.create(optical.Mirror)
        self.edit(X=4, Y=3, Azimuth=-24.25, Elevation=71.1, Roll=129.7, frontdiff=0.1)
        w.inspector.commit.click()
        self.assertIn("sum", self.errors.pop())
        self.assertTrue(w.inspector.pending)
        self.assertEqual(w.project.part("M").optic.front.specular, 1)
        self.edit(frontspec=0.8, backspec=0.7, backdiff=0.05)
        w.inspector.commit.click()
        for angle in [(-24.25, 71.1, 129.7), (120, 90, 35), (30, -90, 12)]:
            obj = replace(w.project.part("M").optic, frame=self.ui.pose((4, 3, 0), angle))
            pose = self.ui.pose((4, 3, 0), self.ui.angles_of(obj))
            np.testing.assert_allclose(pose.u, obj.frame.u, atol=1e-14)
            np.testing.assert_allclose(pose.normal, obj.frame.normal, atol=1e-14)
        w.create(optical.Absorber)
        self.edit(thick=3.5, outer=22, hole=1.5, Roll=27)
        w.inspector.commit.click()
        draft = self.ui.TraceProject.read(json.loads(json.dumps(w.project.document())))
        self.assertEqual(draft, w.project)
        self.assertNotIn("scene", draft.document())
        with self.assertRaisesRegex(ValueError, "laser"):
            draft.job()
        w.create(optical.Laser)
        self.edit(waist=1.5, station=-8, pol=12, wave=532)
        self.assertIn("launch radius", w.inspector.derived.text())
        self.app.processEvents()
        self.qt.mouseClick(
            w.tree.viewport(),
            self.ui.Qt.MouseButton.LeftButton,
            pos=w.tree.visualItemRect(w.items["M"]).center(),
        )
        self.assertEqual(w.project.part("L").optic.waist_position_mm, -8)
        self.assertEqual(w.selection, "M")
        w.measure.setCurrentIndex(w.measure.findData("L"))
        self.assertIn("5 mm", w.reading.text())
        self.assertIsNotNone(w.view.measure)
        before = w.project
        w.remove.click()
        self.assertIsNone(w.project.part("M"))
        w.undo.click()
        self.assertEqual(w.project, before)
        self.assertEqual(w.selection, "M")
        self.edit(name="Changed")
        w.inspector.discard.click()
        self.assertFalse(w.inspector.pending)
        self.assertEqual(w.project, before)
        self.assertEqual(
            self.ui.TraceProject.read(json.loads(json.dumps(before.document()))), before
        )
        self.app.processEvents()
        target = next(region for uid, region in reversed(w.view.targets) if uid == "L")
        self.qt.mouseClick(
            w.view, self.ui.Qt.MouseButton.LeftButton, pos=target.boundingRect().center().toPoint()
        )
        self.assertEqual(w.inspector.part.id, "L")
        self.assertEqual(w.tree.currentItem(), w.items["L"])

    def test_refuse_unsupported_files_without_discarding_work(self):
        w = self.w
        self.settings(order=8, replicates=1)
        r = self.run_trace()
        w.capture()
        before = (w.project, w.selection, w.filename, w.reference, list(w.history))
        profile = dict(
            kind="Absorber",
            id="B",
            geometry="profile",
            baffle=dict(
                name="Stop",
                center=[75, 0, 25],
                az=180,
                el=45,
                roll=0,
                enabled=True,
                profile=dict(
                    schema="vaneplan.profile/1", outer_radius=20, stations=[[-2, 2], [-2, 4]]
                ),
            ),
        )
        bad = dict(r["scene"], surfaces=r["scene"]["surfaces"] + [profile])
        unknown = dict(w.project.document(), format="vaneplan.desktop-trace/2")
        invalid = dict(w.project.document(), settings={"seed": -1})
        with TemporaryDirectory() as directory:
            file = Path(directory) / "file.json"
            with (
                patch.object(self.ui.QFileDialog, "getOpenFileName", return_value=(str(file), "")),
                patch.object(w, "abandon") as discard,
            ):
                for data in [
                    bad,
                    {"scene": bad},
                    dict(w.project.document(), scene=bad),
                    json.loads(self.ui.demo().json()),
                    unknown,
                    invalid,
                    {"settings": {}},
                    ["malformed"],
                ]:
                    file.write_text(json.dumps(data))
                    w.open()
                    error = self.errors.pop()
                    self.assertIn("unchanged", error)
                    if data is bad:
                        self.assertIn("strictly increasing", error)
                    self.assertIs(w.result, r)
                    self.assertEqual(
                        (w.project, w.selection, w.filename, w.reference, w.history), before
                    )
                discard.assert_not_called()
        w.bench(1)
        self.assertEqual(w.legacy.tabs.currentIndex(), 1)
        w.bench(0)
        self.assertEqual(w.legacy.tabs.currentIndex(), 0)
        self.assertIs(w.result, r)

    def test_weak_signal_incompatible_comparisons_and_no_examples(self):
        from bench_explorer import comparison_issue, paired_change

        w = self.w
        self.settings(order=8, replicates=1, examples_per_family=0)
        a = self.run_trace()
        self.assertIsNone(w.view.path)
        self.assertIn("SE n/a", w.results.table.item(0, 1).text())
        self.assertIn("No retained", w.caption.text())
        w.capture()
        w.create(optical.Absorber)
        b = self.run_trace()
        self.assertFalse(comparison_issue(a, b))
        self.assertIn("SE n/a", w.results.table.item(0, 4).text())
        self.assertIn("no hits", paired_change({"replicate_w": [1]}, {"replicate_w": [0]}, True))
        self.assertIn(
            "Weak",
            paired_change({"replicate_w": [0, 0, 0, 1]}, {"replicate_w": [1, 1, 1, 1]}, True),
        )
        self.settings(seed=91)
        self.run_trace()
        self.assertIn("Settings", w.results.info.text())
        self.assertEqual(w.results.table.rowCount(), 0)
        self.settings(seed=17)
        w.select("D2")
        self.edit(pixels=5)
        self.run_trace()
        self.assertIn("detectors changed", w.results.info.text())
        self.assertEqual(w.maps.map.n, 5)
        self.assertEqual(w.result["samples_per_replicate"], 256)
        self.assertEqual(json.loads(w.reference), a)
        w.remove.click()
        w.select("D1")
        w.remove.click()
        self.run_trace()
        w.results.tabs.setCurrentIndex(0)
        self.assertIn("No detectors", w.results.info.text())
        self.assertFalse(w.side.isTabEnabled(1))
        self.assertFalse(w.results.tabs.isTabEnabled(1))

    def test_edit_supersedes_cancel_retry_and_close(self):
        w = self.w
        self.settings(order=17, replicates=32)
        w.run()
        wait_for(lambda: w.jobs.sent is not None)
        old = w.submitted
        w.view.orient(24, 60)
        self.assertTrue(w.activity.isVisible())
        self.assertIn("131,072", w.activity.message.text())
        w.activity.stop.click()
        self.assertIsNone(w.result)
        self.assertEqual(w.retry_job, old)
        w.activity.again.click()
        wait_for(lambda: w.jobs.sent is not None)
        self.edit(power=3)
        self.assertIsNone(w.submitted)
        self.assertIsNone(w.jobs.current)
        w.inspector.commit.click()
        self.settings(order=8, replicates=2)
        w.run()
        w.completed(old, {})
        idle(w)
        self.assertEqual(w.result["accounting"]["emitted_w"], 3)
        w.completed(old, {})
        self.assertEqual(w.result["accounting"]["emitted_w"], 3)
        self.settings(order=17, replicates=32)
        w.run()
        wait_for(lambda: w.jobs.sent is not None)
        w.saved = w.project
        w.close()
        self.assertTrue(w.jobs.closed)
        self.assertFalse(w.jobs.busy)

    def test_solver_failure_recovery(self):
        w = self.w
        self.settings(order=8, replicates=2)
        w.select("M")
        w.copy.click()
        w.run()
        wait_for(lambda: not w.jobs.busy)
        self.assertIn("coincident", w.activity.message.text().lower())
        self.assertIsNone(w.result)
        self.assertTrue(w.activity.again.isVisible())
        w.undo.click()
        self.assertTrue(self.run_trace()["detectors"]["D1"]["hits"])

    def test_trace_settings_dialog_and_snapshot_priority(self):
        w = self.w
        dialog = self.ui.TraceOptions(w, w.project.settings)
        dialog.mode.setCurrentIndex(1)
        dialog.order.setCurrentIndex(8)
        dialog.fields["replicates"].setText("4")
        dialog.fields["seed"].setText("42")
        dialog.fields["max_specular"].setText("3")
        dialog.fields["examples_per_family"].setText("2")
        dialog.accept()
        self.assertEqual(dialog.settings, optical.Settings(9, 4, 42, 3, "chief", 2))
        w.commit(replace(w.project, settings=dialog.settings), "M")
        self.assertIn("512 launches", w.setup.text())
        w.run()
        w.select("D2")
        idle(w)
        original = w.result
        self.assertEqual(w.selection, "D2")
        self.assertEqual(original["samples_per_replicate"], 512)
        self.assertEqual(original["launch_radius_mm"], 0)
        self.assertEqual(original["settings"]["seed"], 42)
        scene = self.ui.TraceProject.read(original["scene"])
        self.assertEqual(scene.inputs(), w.project.inputs())
        self.assertEqual(scene.settings, optical.Settings())
        self.assertIsNone(w.filename)
        job = w.project.job()
        w.run()
        w.jobs.cancel()
        w.completed(job, dict(original, settings={}))
        self.assertIsNone(w.result)
        self.assertIn("mismatched", w.activity.message.text())
