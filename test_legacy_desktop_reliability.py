"""Offscreen regressions for the prescribed-source Window and its shared sweep table."""

import importlib.util
import json
import os
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HAS_QT = importlib.util.find_spec("PySide6") is not None
if HAS_QT:
    import bench
    import bench_desktop as ui
    import bench_explorer as explorer
    from test_desktop import idle


@unittest.skipUnless(HAS_QT, "Install the desktop extra to exercise Qt")
class LegacyDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.w = ui.Window()
        self.w.show()
        self.w.angles.setText("0 0 1")
        self.w.scales.setText("1")

    def tearDown(self):
        self.w.saved = self.w.scene.json()
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()

    def click_file_action(self, caption, path):
        # Exercise the actual button connection, dialog and Window handler.
        button, = [b for b in self.w.findChildren(ui.QPushButton) if b.text() == caption]
        with patch.object(ui.QFileDialog, "getSaveFileName", return_value=(str(path), "")) as dialog:
            button.click()
        dialog.assert_called_once()
        self.assertIs(dialog.call_args.args[0], self.w)

    def edited_bench(self):
        w = self.w
        original = self.folder / "original.json"
        original.write_text(w.scene.json(), encoding="utf-8")
        w.reset(w.scene, original)
        plate = replace(w.scene.plates[0], name="Diaphragme µ", az=25)
        w.commit(w.scene.change("plates", 0, plate), "plates", 0)
        w.scan()
        idle(w)
        w.close_explorer()
        self.assertTrue(w.dirty() and w.history and w.rows)
        self.assertTrue(w.results["pairs"][0]["rays"])

    def analysis_state(self):
        w = self.w
        return (
            w.scene.json(), list(w.history), w.undo.isEnabled(), w.selection(),
            w.analysis_job, w.jobs.number, deepcopy(w.results), deepcopy(w.rows),
        )

    def state(self):
        w = self.w
        return w.file, w.saved, w.windowTitle(), w.dirty(), self.analysis_state()

    def test_cancel_and_failed_replacement_preserve_files_and_state(self):
        self.edited_bench()
        w = self.w
        target = self.folder / "existing.json"
        target.write_bytes(b'{"previous": true}\r\n')
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        snapshot = self.state()
        scene, results = w.scene, w.results
        for caption in ("Save as…", "Export…"):
            for cancel in (True, False):
                with (
                    self.subTest(action=caption, cancel=cancel),
                    patch("bench.os.replace", side_effect=OSError("target locked")) as swap,
                    patch.object(ui.QMessageBox, "warning") as warning,
                ):
                    self.click_file_action(caption, "" if cancel else target)
                    if cancel:
                        swap.assert_not_called()
                        warning.assert_not_called()
                    else:
                        swap.assert_called_once()
                        temp, destination = swap.call_args.args
                        self.assertEqual(Path(temp).parent, self.folder)
                        self.assertEqual(destination, target)
                        warning.assert_called_once()
                        self.assertIn("target locked", warning.call_args.args[2])
                        self.assertIn(target.name, warning.call_args.args[2])
                    self.assertEqual({p: p.read_bytes() for p in self.folder.iterdir()}, before)
                    self.assertEqual(self.state(), snapshot)
                    self.assertIs(w.scene, scene)
                    self.assertIs(w.results, results)
                    self.assertIs(w.view.result, results)

    def test_atomic_report_and_save_use_the_completed_run(self):
        self.edited_bench()
        w = self.w
        snapshot = self.state()
        report = self.folder / "résultats.json"
        scene = self.folder / "banc.json"
        for path in (report, scene):
            path.write_bytes(b"previous")
        expected = deepcopy(w.results)
        for pair in expected["pairs"]:
            del pair["rays"]
        payload = {"scene": json.loads(w.scene.json()), "results": expected}
        with (
            patch("bench.os.replace", wraps=os.replace) as swap,
            patch.object(w.jobs, "submit") as submit,
            patch("bench.analyse") as analyse,
        ):
            self.click_file_action("Export…", report)
            self.assertEqual(self.state(), snapshot)
            self.assertEqual(report.read_text(encoding="utf-8"), json.dumps(payload, indent=2))
            self.click_file_action("Save as…", scene)
            self.assertEqual([c.args[1] for c in swap.call_args_list], [report, scene])
            submit.assert_not_called()
            analyse.assert_not_called()
        self.assertEqual(scene.read_text(encoding="utf-8"), w.scene.json())
        self.assertEqual(w.saved, w.scene.json())
        self.assertFalse(w.dirty())
        self.assertEqual(w.file, scene)
        self.assertTrue(w.windowTitle().endswith(scene.name))
        self.assertEqual(self.analysis_state(), snapshot[-1])
        self.assertEqual(set(self.folder.iterdir()), {report, scene, self.folder / "original.json"})

    def open_file(self, path):
        with (
            patch.object(ui.QFileDialog, "getOpenFileName", return_value=(str(path), "")),
            patch.object(ui.QMessageBox, "information"),
        ):
            self.w.open()
        idle(self.w)

    def test_original_reserve_survives_save_reload_and_nominal_edits(self):
        w = self.w
        tube = self.folder / "tube.json"
        original = b'{"design": {}, "layout": [[160, 6.8]]}'
        tube.write_bytes(original)
        self.open_file(tube)
        self.assertIsNone(w.file)
        text = w.tube_status.text()
        self.assertTrue(w.tube_status.isVisible())
        self.assertIn("Original tube reserve failed", text)
        self.assertIn("+0.0580187 mm before 0.15 mm", text)
        self.assertIn("-0.0919813 mm", text)
        self.assertIn("Requalify edited layouts in the tube solver", text)
        self.assertIn("Tube reserve failed", w.statusBar().currentMessage())
        self.assertNotIn("tube_reserve_failed", w.statusBar().currentMessage())
        self.assertEqual(w.metrics[3].text(), "+0.056916 mm")
        self.assertEqual(w.checks.horizontalHeaderItem(3).text(), "Nominal clearance")
        self.assertEqual(w.checks.item(0, 3).text(), "Clear")
        plate = replace(w.scene.plates[0], hole=(7, 7))
        w.commit(w.scene.change("plates", 0, plate), "plates", 0)
        self.assertEqual(w.tube_status.text(), text)
        idle(w)
        path = self.folder / "bench.json"
        self.click_file_action("Save as…", path)
        self.assertEqual(json.loads(path.read_bytes())["tube_import"]["layout"], [[160, 6.8]])
        w.reset(bench.Bench())
        self.assertFalse(w.tube_status.isVisible())
        self.open_file(path)
        self.assertEqual(tube.read_bytes(), original)
        self.assertEqual(w.tube_status.text(), text)
        self.assertEqual(w.results["clearance_status"], "tube_reserve_failed")
        self.assertEqual(w.metrics[3].text(), "+0.256916 mm")
        w.commit(w.scene.change("plates", 0, replace(plate, opening="solid")), "plates", 0)
        idle(w)
        self.assertEqual(w.checks.item(0, 3).text(), "Axis contact")
        self.assertEqual(w.tube_status.text(), text)

    def sweep_tube(self, bore):
        scene = bench.from_tube({"design": {}, "layout": [[160, bore]]})
        scene = replace(
            scene,
            sources=[bench.Source("Emitter", (0, 0, 0))],
            receivers=[bench.Disk("Detector", (320, 0, 0), az=180)],
        )
        self.w.reset(scene)
        self.w.scales.setText("1.1 0.75")
        self.w.scan()
        idle(self.w)

    def test_tube_sweep_filters_frontier_and_apply(self):
        w, e = self.w, self.w.explorer
        for bore, verdict, state, label in (
            (6.8, "failed", "Tube reserve failed", "Tube reserve failed"),
            (6.8919812616109, "inconclusive", "Unresolved", "Tube reserve inconclusive"),
            (7.0, "passed", "Clear", "Clear"),
        ):
            with self.subTest(bore=bore):
                self.sweep_tube(bore)
                self.assertTrue(w.tube_status.isVisible())
                self.assertIn("Original tube reserve " + verdict, w.tube_status.text())
                self.assertEqual(w.rows[0]["nominal_clearance_status"], "clear")
                self.assertGreater(w.rows[0]["remaining_mw"], 0)
                self.assertEqual(w.sweep_table.item(0, 6).text(), label)
                self.assertEqual(e.badge.text(), state)
                self.assertIn("Nominal bench · Clear", e.diagnostic.text())
                e.state.setCurrentIndex(e.state.findData(state))
                self.assertEqual(e.plot.visible, [0])
                self.assertEqual(e.plot.front, {0} if state == "Clear" else set())
                self.assertEqual(w.apply.isEnabled(), state == "Clear")
                self.assertEqual(e.apply.isEnabled(), state == "Clear")
                if state != "Clear":
                    # Even a stale Boolean must not bypass the Window's direct Apply guard.
                    self.assertFalse(w.rows[0]["clear"])
                    w.rows[0]["clear"] = True
                    before = self.state()
                    with patch.object(w, "warn") as warn:
                        w.apply_row()
                    warn.assert_called_once()
                    self.assertIn(label, warn.call_args.args[0])
                    self.assertEqual(self.state(), before)
                    w.rows[0]["clear"] = False
                    e.only.click()
                    self.assertFalse(e.plot.visible)
                    e.only.click()
                e.state.setCurrentIndex(e.state.findData("Violated"))
                self.assertEqual(e.plot.visible, [1])
                self.assertIn("Gaussian envelope violated", e.diagnostic.text())
                self.assertFalse(e.apply.isEnabled())
                self.assertIn("Original tube reserve " + verdict, w.tube_status.text())
        e.state.setCurrentIndex(e.state.findData("Clear"))
        e.apply.click()
        idle(w)
        self.assertAlmostEqual(w.scene.plates[0].hole[0], 7.7)
        self.assertIn("Requalify", w.tube_status.text())

    def test_explicit_diagnostics_override_legacy_clear_flag(self):
        legacy = dict(shape="circle", clear=True, remaining_mw=0.5, margin_mm=0.1)
        rows = [
            legacy, dict(legacy, clear=False, margin_mm=-0.1),
            dict(legacy, clearance_status="tube_reserve_failed"),
            dict(legacy, tube_reserve_status="failed_reserve", clearance_status="clear"),
            dict(legacy, tube_reserve_status="inconclusive"),
            dict(legacy, nominal_clearance_status="unresolved"),
        ]
        self.assertEqual(explorer.frontier(rows), {0})
        self.assertEqual(explorer.filtered(rows, "", "Unresolved", False, set()), [1, 4, 5])
        self.assertEqual(explorer.filtered(rows, "", "Tube reserve failed", False, set()), [2, 3])


if __name__ == "__main__":
    unittest.main()
