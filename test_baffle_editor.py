"""Desktop profile design, active worker scenes and headless replay."""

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
from baffle_profile import AxisymmetricProfile as Profile, ProfileBaffle
from optical_trace.example import experiment
from test_desktop import idle, wait_for


def folded_stop(profile, center=(75, 0, 25), angles=(180, 45, 0)):
    return optical.Absorber("B", ProfileBaffle("Stop", center, profile, *angles))


@unittest.skipUnless(
    importlib.util.find_spec("PySide6"), "Install the desktop extra to exercise Qt"
)
class BaffleDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import bench_desktop as ui
        from PySide6.QtTest import QTest

        cls.ui, cls.qt = ui, QTest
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
        self.w.abandon = lambda: True
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()
        self.assertEqual(self.errors, [])

    def test_import_off_center_snapshot_and_report(self):
        from bench_view import BaffleDisplay

        w = self.w
        stations = ((50.0, 2.0), (50.125, 2.1), (53.0, 5.0), (54.0, 3.0))
        part = folded_stop(Profile(20, stations), (18, 73, -9), (32, 103, -13))
        base = experiment()
        report = optical.trace(
            optical.Scene(base.laser, (*base.surfaces, part)),
            optical.Settings(order=8, replicates=2),
        )
        for data in (report["scene"], report):
            project = self.ui.TraceProject.read(data)
            self.assertEqual(json.loads(project.job().scene), report["scene"])
            self.assertEqual(project.part("B").optic, part)
        w.reset(project)
        w.select("B")
        self.assertEqual(w.inspector.value(), w.project.part("B"))
        w.measure.setCurrentIndex(w.measure.findData("L"))
        self.assertIn("Origins", w.reading.text())
        display = BaffleDisplay.of(part.plate)
        self.assertEqual(display.stations, stations)
        rims = display.outer_rims(
            np.array(part.plate.center), part.plate.axes, np.linspace(0, 2 * np.pi, 33)
        )
        for z, rim in zip((50, 54), rims):
            uvz = (rim - part.plate.center) @ part.plate.axes
            np.testing.assert_allclose(uvz[:, 2], z, atol=1e-12)
            np.testing.assert_allclose(np.linalg.norm(uvz[:, :2], axis=1), 20)
        for az, el in [(32, 77), (0, 90), (-55, 15)]:
            w.view.orient(az, el)
            self.assertFalse(w.grab().isNull())
            self.assertIn("B", [uid for uid, _ in w.view.targets])
        w.duplicate()
        self.assertEqual(w.project.part("B2").optic.plate, part.plate)
        w.delete()
        w.revert()
        self.assertEqual(w.selection, "B2")
        w.revert()
        self.assertEqual(w.project, project)
        w.run()
        idle(w)
        self.assertEqual(w.result, report)
        draft = replace(project, parts=(project.part("B"),))
        self.assertEqual(self.ui.TraceProject.read(draft.document()), draft)
