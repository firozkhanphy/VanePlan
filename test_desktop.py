"""Desktop smoke and state tests. The numerical package needs no Qt installation."""

import importlib.util
import json
import os
import unittest
from time import monotonic
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def wait_for(predicate, timeout=60):
    """Pump the real event loop, including QProcess signals, with a bounded wait."""
    from PySide6.QtTest import QTest

    deadline = monotonic() + timeout
    while not predicate():
        if monotonic() >= deadline:
            raise AssertionError("Timed out waiting for the desktop")
        QTest.qWait(10)


def idle(window):
    wait_for(lambda: not window.jobs.busy)
    if window.retry_job:
        raise AssertionError(window.activity.message.text())


@unittest.skipUnless(
    importlib.util.find_spec("PySide6"), "Install the desktop extra to exercise Qt"
)
class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import bench_desktop as ui

        cls.ui = ui
        cls.app = ui.QApplication.instance() or ui.QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(ui.STYLE)

    def setUp(self):
        self.w = self.ui.Window()
        self.w.show()
        self.app.processEvents()

    def tearDown(self):
        self.w.saved = self.w.scene.json()
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()

    def test_sweep_undo_and_render(self):
        w = self.w
        original = w.scene.json()
        w.scan()
        idle(w)
        self.assertEqual(len(w.rows), 57)
        w.apply_row()
        self.assertFalse(w.rows)
        self.assertNotEqual(w.scene.json(), original)
        w.revert()
        self.assertEqual(w.scene.json(), original)
        self.assertFalse(w.dirty())
        w.view.orient(0, 0)
        self.assertFalse(w.grab().isNull())

    def test_shape_change(self):
        w = self.w
        w.angles.setText("-10 10 5")
        w.compare.setChecked(True)
        w.scan()
        idle(w)
        self.assertEqual(len(w.rows), 45)
        j = next(
            i for i, row in enumerate(w.rows) if row["clear"] and row["shape"] == "box"
        )
        w.sweep_table.selectRow(j)
        w.apply_row()
        self.assertEqual(w.scene.plates[0].opening, "box")

    def test_edit_return_and_toggle(self):
        w = self.w
        d = self.ui.Editor(w, w.scene, "plates", 0, w.scene.plates[0])
        d.controls["az"].setText("32")
        d.controls["opening"].setCurrentText("box")
        d.accept()
        w.commit(d.new, "plates", 0)
        self.assertEqual(w.scene.plates[0].az, 32)
        w.enable()
        idle(w)
        self.assertFalse(w.results["checks"])
        self.assertEqual(w.results["pairs"][0]["transmission"], 1)
        w.select("beams", 1)
        w.remove()
        self.assertEqual(len(w.scene.beams), 1)
        w.revert()
        self.assertEqual(len(w.scene.beams), 2)

    def test_save_reload_and_reports(self):
        w = self.w
        with TemporaryDirectory() as tmp:
            scene = Path(tmp) / "bench.json"
            report = Path(tmp) / "report.json"
            csv = Path(tmp) / "sweep.csv"
            w.scan()
            idle(w)
            with patch.object(
                self.ui.QFileDialog,
                "getSaveFileName",
                side_effect=[(str(p), "") for p in (scene, report, csv)],
            ):
                w.save()
                w.export()
                w.csv()
            self.assertEqual(len(csv.read_text().splitlines()), 58)
            self.assertEqual(
                json.loads(report.read_text())["results"]["samples_per_pair"], 4096
            )
            w.reset(self.ui.Bench())
            self.assertFalse(w.scene.beams)
            with patch.object(
                self.ui.QFileDialog, "getOpenFileName", return_value=(str(scene), "")
            ):
                w.open()
            self.assertEqual(w.scene.json(), scene.read_text())

    def test_reject_profile_baffles_preserves_state(self):
        from dataclasses import replace
        from baffle_profile import AxisymmetricProfile, ProfileBaffle
        from bench import demo, SCHEMA_PROFILES

        w = self.w
        with TemporaryDirectory() as tmp:
            valid_path = Path(tmp) / "valid.json"
            valid_path.write_text(w.scene.json(), encoding="utf-8")
            with patch.object(
                self.ui.QFileDialog, "getOpenFileName", return_value=(str(valid_path), "")
            ):
                w.open()
            w.scan()
            idle(w)

            # Create unsaved change and undo history on the currently loaded scene.
            d = self.ui.Editor(w, w.scene, "plates", 0, w.scene.plates[0])
            d.controls["az"].setText("28")
            d.accept()
            w.commit(d.new, "plates", 0)
            idle(w)

            snap_scene = w.scene.json()
            snap_saved = w.saved
            snap_file = w.file
            snap_dirty = w.dirty()
            snap_history = list(w.history)
            snap_results = w.results
            snap_rows = list(w.rows)
            self.assertTrue(snap_dirty)
            self.assertTrue(snap_history)
            self.assertIsNotNone(snap_results)

            # Exact acceptance reproduction: bench/2 scene containing one ProfileBaffle.
            hidden = replace(
                demo(),
                plates=(),
                baffles=(
                    ProfileBaffle(
                        "Hidden", (118, 0, 0), AxisymmetricProfile(40, ((-2, 0.5), (2, 0.5)))
                    ),
                ),
            )
            bad_path = Path(tmp) / "profile_baffle.json"
            bad_path.write_text(hidden.json(), encoding="utf-8")
            with (
                patch.object(self.ui.QFileDialog, "getOpenFileName", return_value=(str(bad_path), "")),
                patch.object(w, "warn") as warn_mock,
            ):
                w.open()

            warn_mock.assert_called_once()
            msg = str(warn_mock.call_args.args[0]).lower()
            self.assertIn("profile baffle", msg)
            self.assertIn("headless", msg)
            self.assertEqual(w.scene.json(), snap_scene)
            self.assertEqual(w.saved, snap_saved)
            self.assertEqual(w.file, snap_file)
            self.assertEqual(w.dirty(), snap_dirty)
            self.assertEqual(w.history, snap_history)
            self.assertIs(w.results, snap_results)
            self.assertEqual(w.rows, snap_rows)

            # Empty bench/2 scene (no profile baffles) still opens cleanly.
            empty_v2 = json.loads(valid_path.read_text(encoding="utf-8"))
            empty_v2["schema"] = SCHEMA_PROFILES
            empty_v2["baffles"] = []
            empty_v2_path = Path(tmp) / "empty_v2.json"
            empty_v2_path.write_text(json.dumps(empty_v2), encoding="utf-8")
            w.saved = w.scene.json()
            with patch.object(
                self.ui.QFileDialog, "getOpenFileName", return_value=(str(empty_v2_path), "")
            ):
                w.open()
            self.assertEqual(w.file, empty_v2_path)
            self.assertFalse(w.scene.baffles)

            # Legacy v0.2 tube import continues working.
            tube_path = Path(tmp) / "tube.json"
            tube_data = {
                "design": {
                    "length": 320.0,
                    "radius": 25.0,
                    "thickness": 2.0,
                    "waist": 1.15,
                    "waist_z": 95.0,
                    "wavelength_nm": 1064.0,
                    "clip_ppm": 1.0,
                    "offset": 0.2,
                    "pointing_mrad": 0.45,
                    "reserve": 0.15,
                    "pivot_z": 0.0,
                },
                "layout": [[120.0, 10.0]],
            }
            tube_path.write_text(json.dumps(tube_data), encoding="utf-8")
            with (
                patch.object(self.ui.QFileDialog, "getOpenFileName", return_value=(str(tube_path), "")),
                patch.object(self.ui.QMessageBox, "information") as info_mock,
            ):
                w.open()
            info_mock.assert_called_once()
            self.assertIsNone(w.file)
            self.assertEqual(len(w.scene.plates), 1)
            self.assertFalse(w.scene.baffles)


if __name__ == "__main__":
    unittest.main()
