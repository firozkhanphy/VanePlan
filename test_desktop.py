"""Desktop smoke and state tests. The numerical package needs no Qt installation."""

import importlib.util
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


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


if __name__ == "__main__":
    unittest.main()
