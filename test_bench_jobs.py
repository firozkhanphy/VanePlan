"""Integration tests with real child processes and the application's Qt event loop."""

import importlib.util
import json
import os
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_desktop import idle, wait_for

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HAS_QT = importlib.util.find_spec("PySide6") is not None
if HAS_QT:
    from PySide6.QtCore import QProcess, QTimer
    from PySide6.QtTest import QTest

    import bench
    import bench_desktop as ui


@unittest.skipUnless(HAS_QT, "Install the desktop extra to exercise Qt")
class SimulationDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(ui.STYLE)

    def setUp(self):
        self.w = ui.Window()
        self.w.show()

    def tearDown(self):
        w = self.w
        w.saved = w.scene.json()
        w.close()
        self.assertEqual(w.jobs.process.state(), QProcess.ProcessState.NotRunning)
        w.deleteLater()
        self.app.processEvents()

    def launch_large_grid(self):
        w = self.w
        w.order.setCurrentIndex(3)
        w.compare.setChecked(True)
        w.scan()
        wait_for(lambda: w.jobs.current and w.jobs.current.grid and w.jobs.sent)
        self.assertTrue(w.activity.isVisible())

    def test_analysis_sweep_and_cached_export_match_direct_solver(self):
        w = self.w
        w.angles.setText("-10 10 10")
        w.scales.setText("1")
        w.scan()  # During startup. Wait for the comparison analysis before the sweep.
        w.scan()
        idle(w)
        self.assertEqual(w.jobs.number, 2)
        direct = bench.analyse(w.scene, w.samples(), draw=28)
        self.assertEqual(w.results, json.loads(json.dumps(direct)))
        self.assertIs(w.results, w.view.result)
        self.assertEqual(w.rows, bench.sweep(w.scene, 0, [-10.0, 0.0, 10.0], order=w.samples()))
        w.close_explorer()
        w.scan()
        self.assertEqual(w.jobs.number, 2)
        self.assertTrue(w.explorer.isVisible())
        with TemporaryDirectory() as folder:
            dest = Path(folder) / "report.json"
            with patch.object(ui.QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
                w.export()
            self.assertEqual(
                json.loads(dest.read_text())["results"], bench.analyse(w.scene, w.samples())
            )
        self.assertIn("rays", w.results["pairs"][0])

    def test_viewport_and_cancellation_during_sweep(self):
        self.launch_large_grid()
        w = self.w
        result = w.results
        rendered = []

        def navigate():
            w.view.orient(-90, 0)
            rendered.append(w.jobs.busy and not w.view.grab().isNull())

        QTimer.singleShot(15, navigate)
        QTest.qWait(120)
        self.assertEqual(rendered, [True])
        self.assertEqual(w.view.az, -90)
        self.assertTrue(w.jobs.busy)
        w.activity.stop.click()
        wait_for(lambda: not w.jobs.busy)
        self.assertTrue(w.activity.again.isVisible())
        self.assertEqual(w.activity.title.text(), "Cancelled")
        self.assertFalse(w.rows)
        self.assertIs(w.results, result)
        self.assertIs(w.view.result, result)
        w.angles.setText("0 0 1")
        w.scales.setText("1")
        w.scan()
        idle(w)
        self.assertEqual(len(w.rows), 3)

    def test_scene_edit_supersedes_running_and_rapid_jobs(self):
        self.launch_large_grid()
        w = self.w
        delivered = []
        w.jobs.completed.connect(lambda job, data: delivered.append(job))
        for a in range(10, 26):
            plate = replace(w.scene.plates[0], az=a)
            w.commit(w.scene.change("plates", 0, plate), "plates", 0)
        self.assertIsNone(w.results)
        self.assertIsNone(w.view.result)
        self.assertFalse(w.rows)
        idle(w)
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0].scene, w.scene.json())
        self.assertEqual(w.scene.plates[0].az, 25)
        self.assertEqual(w.results, json.loads(json.dumps(bench.analyse(w.scene, 16, draw=28))))
        self.assertFalse(w.rows)
        self.assertFalse(w.explorer.isVisible())

    def test_grid_edit_discards_only_sweep(self):
        self.launch_large_grid()
        w = self.w
        result = w.results
        w.angles.setText("-15 15 15")
        w.scan()
        w.angles.setText("5 5 5")
        w.scan()
        idle(w)
        self.assertIs(result, w.results)
        self.assertEqual(len(w.rows), 9)
        self.assertEqual({row["degrees"] for row in w.rows}, {5})
        self.assertIs(w.rows, w.explorer.plot.rows)

    def test_worker_exception_can_recover(self):
        w = self.w
        s = w.scene
        invalid = replace(s.sources[0], center=s.receivers[0].center)
        w.commit(s.change("sources", 0, invalid), "sources", 0)
        wait_for(lambda: not w.jobs.busy)
        self.assertIn("bounding spheres", w.activity.message.text())
        self.assertTrue(w.activity.again.isVisible())
        self.assertIsNone(w.results)
        self.assertIsNone(w.view.result)
        pid = w.jobs.process.processId()
        w.revert()
        idle(w)
        self.assertEqual(pid, w.jobs.process.processId())
        self.assertTrue(w.results["pairs"])
        self.assertFalse(w.activity.isVisible())

    def test_cancel_before_dispatch_and_retry(self):
        w = self.w
        w.scan()
        self.assertIn("Sweep queued", w.activity.message.text())
        w.activity.stop.click()
        self.assertFalse(w.jobs.busy)
        self.assertIsNone(w.results)
        w.angles.setText("0 10 5")
        self.assertTrue(w.activity.again.isVisible())
        w.activity.again.click()
        idle(w)
        self.assertIsNotNone(w.results)
        self.assertFalse(w.rows)

    def test_invalid_grid_never_dispatches(self):
        w = self.w
        w.scales.setText("1 nan")
        with patch.object(w, "warn") as warn:
            w.scan()
            warn.assert_called_once()
            self.assertIn("finite", str(warn.call_args.args[0]))
        self.assertIsNone(w.sweep_job)
        idle(w)
        self.assertTrue(w.results)

    def test_close_during_startup(self):
        w = self.w
        wait_for(lambda: w.jobs.process.state() != QProcess.ProcessState.NotRunning)
        self.assertTrue(w.close())
        self.assertEqual(w.jobs.process.state(), QProcess.ProcessState.NotRunning)

    def test_abrupt_exit_is_recoverable(self):
        self.launch_large_grid()
        w = self.w
        w.jobs.process.kill()
        wait_for(lambda: not w.jobs.busy)
        self.assertIn("failed", w.activity.title.text())
        self.assertFalse(w.rows)
        w.angles.setText("0 0 1")
        w.scan()
        idle(w)
        self.assertTrue(w.rows)

    def test_close_while_running(self):
        self.launch_large_grid()
        w = self.w
        self.assertTrue(w.close())
        self.assertEqual(w.jobs.process.state(), QProcess.ProcessState.NotRunning)
        self.assertFalse(w.rows)
