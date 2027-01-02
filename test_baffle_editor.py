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


class BaffleFixture:
    """Common profile dialog and worker assertions for both desktop windows."""

    def dialog(self, configure, *, new=True, apply=True):
        """Drive the real modal editor, surfacing assertion failures outside Qt callbacks."""
        from PySide6.QtCore import QTimer

        w = self.w
        errors = []

        def interact():
            d = self.app.activeModalWidget()
            try:
                self.assertIsInstance(d, self.ui.BaffleEditor)
                configure(d)
                if apply:
                    self.assertTrue(d.save.isEnabled(), d.feedback.text())
                    d.save.click()
            except Exception as e:
                errors.append(e)
            finally:
                if d is not None and d.isVisible():
                    d.reject()

        QTimer.singleShot(0, interact)
        if new:
            w.baffle_action.trigger()
        else:
            w.inspector.design.click()
        if errors:
            raise errors[0]

    def choose(self, d, key):
        d.mode.setCurrentIndex(d.mode.findData(key))
        self.assertEqual(d.kind, key)

    def verify_trace(self, stop=None):
        w = self.w
        scene = experiment()
        if stop is not None:
            scene = optical.Scene(scene.laser, (*scene.surfaces, stop))
        self.assertEqual(w.project.settings, optical.Settings(order=15, replicates=8, seed=17))
        w.run_button.click()
        active = w.jobs.current
        self.assertIsNotNone(active)
        self.assertEqual(optical.scene_from_snapshot(json.loads(active.scene)), scene)
        idle(w)
        self.assertEqual(w.result["scene"], json.loads(active.scene))
        self.assertEqual(w.result, optical.trace(scene, w.project.settings))
        self.assertAlmostEqual(w.result["detectors"]["D1"]["by_scatter_order"][0]["power_w"], 0.99)
        return w.result

    def assert_cleared(self):
        w = self.w
        self.assertIsNone(w.result)
        self.assertIsNone(w.view.path)
        self.assertIsNone(w.maps.data)
        self.assertIsNone(w.results.run)
        self.assertFalse(w.results.isVisible())
        self.assertIsNone(w.jobs.current)

    def reopen(self, filename, run):
        w = self.w
        w.save_as(filename)
        self.assertEqual(json.loads(filename.read_text())["scene"], run["scene"])
        w.blank()
        with patch.object(self.ui.QFileDialog, "getOpenFileName", return_value=(str(filename), "")):
            w.open()
        self.assert_cleared()
        w.run()
        idle(w)
        self.assertEqual(w.result, run)


@unittest.skipUnless(
    importlib.util.find_spec("PySide6"), "Install the desktop extra to exercise Qt"
)
class BaffleDesktop(BaffleFixture, unittest.TestCase):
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

    def test_absent_intercepting_and_clear_are_physical_worker_scenes(self):
        w = self.w
        cylinder = Profile.cylinder(20, 2, 4)
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            absent = self.verify_trace()
            self.reopen(folder / "absent.json", absent)
            w.capture()
            before = w.reference
            # A cancelled draft leaves the original run and undo history intact.
            self.dialog(lambda d: self.choose(d, "cone"), apply=False)
            self.assertEqual(w.result, absent)
            self.assertFalse(w.history)
            self.dialog(lambda d: self.assertEqual(d.kind, "cylinder"))
            self.assert_cleared()
            self.assertEqual(w.reference, before)
            blocked = self.verify_trace(folded_stop(cylinder))
            reduction = (
                1 - blocked["detectors"]["D2"]["power_w"] / absent["detectors"]["D2"]["power_w"]
            )
            self.assertIn(f"{reduction:.3%}", w.results.table.item(3, 4).text())
            self.reopen(folder / "intercept.json", blocked)
            w.select("B")
            self.dialog(lambda d: d.fields["X"].setText("175"), new=False)
            self.assert_cleared()
            clear = self.verify_trace(folded_stop(cylinder, (175, 0, 25)))
            self.reopen(folder / "clear.json", clear)
            self.assertEqual(len({x["scene_sha256"] for x in (absent, blocked, clear)}), 3)
            self.assertEqual(absent["detectors"], clear["detectors"])
            self.assertEqual(absent["accounting"], clear["accounting"])
            self.assertLess(blocked["detectors"]["D2"]["hits"], absent["detectors"]["D2"]["hits"])
            for report, intercepts in ((absent, False), (blocked, True), (clear, False)):
                absorbed = sum(
                    f["power_w"]
                    for f in report["families"]
                    if f["path"][-1]["component"] == "B" and f["path"][-1]["event"] == "absorb"
                )
                self.assertEqual(absorbed > 0, intercepts)
                self.assertAlmostEqual(
                    report["accounting"]["sinks"]["absorb"]["power_w"], 0.009 + absorbed
                )
            w.select("B")
            w.remove.click()
            self.assert_cleared()
            self.assertEqual(json.loads(w.project.job().scene), absent["scene"])
            w.undo.click()
            self.assertEqual(json.loads(w.project.job().scene), clear["scene"])

    def test_plates_cones_double_bevel_and_custom_against_headless(self):
        w = self.w
        thin = next(x for x in experiment(True).surfaces if isinstance(x, optical.Absorber))
        w.create(optical.Absorber)
        self.verify_trace(thin)
        w.select("B")
        self.dialog(lambda d: d.fields["thickness"].setText("4"), new=False)
        finite = self.verify_trace(replace(thin, plate=replace(thin.plate, thickness=4.0)))
        w.select("B")
        self.dialog(lambda d: self.choose(d, "cylinder"), new=False)
        cylinder = self.verify_trace(folded_stop(Profile.cylinder(20, 2, 4)))
        self.assertEqual(cylinder["detectors"], finite["detectors"])
        w.select("B")
        self.dialog(lambda d: self.choose(d, "cone"), new=False)
        expanded = self.verify_trace(folded_stop(Profile.cone(20, 2, 4, 4)))
        w.select("B")
        self.dialog(lambda d: d.flip.click(), new=False)
        contracted = self.verify_trace(folded_stop(Profile.cone(20, 4, 2, 4)))
        self.assertGreater(
            expanded["detectors"]["D2"]["hits"], contracted["detectors"]["D2"]["hits"]
        )
        w.select("B")
        self.dialog(lambda d: self.choose(d, "double"), new=False)
        self.verify_trace(folded_stop(Profile.double_bevel(20, 2, 4, 4, 4, land_thickness=0.5)))
        w.select("B")

        def custom(d):
            d.copy.click()
            for i, (z, r) in enumerate([(-2, 6), (-1, 1.5), (0.75, 1.5), (2, 3)]):
                d.table.cellWidget(i, 0).setText(str(z))
                d.table.cellWidget(i, 1).setText(str(r))

        self.dialog(custom, new=False)
        self.verify_trace(folded_stop(Profile(20, ((-2, 6), (-1, 1.5), (0.75, 1.5), (2, 3)))))

    def test_invalid_presets_bevel_side_finite_edge_and_cancel(self):
        def inspect(d):
            def invalid(key, bad):
                field = d.fields[key]
                old = field.text()
                field.setText(bad)
                self.assertFalse(d.save.isEnabled(), key)
                self.assertIsNone(d.section.body)
                self.assertIsNone(d.draft)
                self.assertTrue(d.feedback.text())
                field.setText(old)
                self.assertTrue(d.save.isEnabled(), d.feedback.text())

            for key, bad in (
                ("outer", "2"),
                ("bore", "0"),
                ("thickness", "0"),
                ("X", "inf"),
                ("Y", ""),
                ("Roll", "nan"),
                ("name", "Science"),
            ):
                invalid(key, bad)
            self.choose(d, "single")
            invalid("length", "4.1")
            invalid("mouth", "1")
            self.assertEqual(
                d.draft.optic.plate.profile,
                Profile.single_bevel(20, 2, 4, 4, bevel_length=1, side="back"),
            )
            d.flip.click()
            self.assertEqual(d.side.currentData(), "front")
            self.assertEqual(
                d.draft.optic.plate.profile,
                Profile.single_bevel(20, 2, 4, 4, bevel_length=1, side="front"),
            )
            self.choose(d, "knife")
            invalid("edge", "0")
            invalid("edge", "4")
            d.fields["edge"].setText(".125")
            for side in ("front", "back", "both"):
                d.side.setCurrentIndex(d.side.findData(side))
                self.assertEqual(
                    d.draft.optic.plate.profile, Profile.knife_edge(20, 2, 4, 4, 0.125, side=side)
                )
            self.choose(d, "double")
            invalid("land", "0")
            invalid("land", "4")
            d.fields["entrance"].setText("5")
            d.flip.click()
            self.assertEqual(
                d.draft.optic.plate.profile,
                Profile.double_bevel(20, 2, 4, 5, 4, land_thickness=0.5),
            )
            self.choose(d, "plate")
            d.fields["thickness"].setText("0")
            self.assertFalse(d.copy.isEnabled())
            self.assertEqual(d.draft.optic.plate.thickness, 0)
            self.assertFalse(d.grab().isNull())

        self.dialog(inspect, apply=False)
        self.assertEqual(self.w.project, self.ui.folded_project())

    def test_station_editor_exact_import_reversal_and_placement(self):
        w = self.w
        stations = ((50.0, 3.123456789012345), (51.0, 1.5), (53.75, 2.0), (54.0, 5.0))
        part = self.ui.Part("Offset", folded_stop(Profile(20, stations)))
        w.reset(replace(w.project, parts=w.project.parts + (part,)))
        w.select("B")

        def inspect(d):
            self.assertEqual(d.kind, "custom")
            self.assertFalse(d.mode.isEnabled())
            self.assertEqual(d.draft, part)
            d.table.setCurrentCell(1, 1)
            d.insert.click()
            self.assertEqual(d.table.rowCount(), 5)
            self.assertEqual(d.draft.optic.plate.profile.stations[2], (52.375, 1.75))
            d.remove.click()
            self.assertEqual(d.draft, part)
            for column, value in [(0, "50"), (1, "20"), (1, "nan"), (1, "-2")]:
                field = d.table.cellWidget(1, column)
                original = field.text()
                field.setText(value)
                self.assertIsNone(d.draft)
                self.assertFalse(d.save.isEnabled())
                field.setText(original)
            d.flip.click()
            self.assertEqual(
                d.draft.optic.plate.profile.stations,
                ((50.0, 5.0), (50.25, 2.0), (53.0, 1.5), (54.0, stations[0][1])),
            )
            d.flip.click()
            self.assertEqual(d.draft, part)
            for key, v in zip(
                ("X", "Y", "Z", "Azimuth", "Elevation", "Roll"), [-13, 4, 5, 86, -23.5, 32]
            ):
                d.fields[key].setText(str(v))
            d.fields["name"].setText("Translated")
            d.equal.click()
            self.assertTrue(d.section.equal)
            self.assertFalse(d.grab().isNull())

        self.dialog(inspect, new=False)
        new = w.project.part("B")
        self.assertEqual(new.name, "Translated")
        self.assertEqual(
            new.optic, folded_stop(Profile(20, stations), (-13, 4, 5), (86, -23.5, 32))
        )
        self.assertEqual(
            self.ui.TraceProject.read(json.loads(json.dumps(w.project.document()))), w.project
        )
        w.revert()
        self.assertEqual(w.project.part("B"), part)

    def test_pose_edit_supersedes_job_but_guides_leave_worker_inputs_intact(self):
        w = self.w
        self.dialog(lambda d: self.choose(d, "cone"))
        initial = w.project
        w.commit(replace(initial, settings=optical.Settings(order=17, replicates=32)), "B")
        w.run()
        wait_for(lambda: w.jobs.sent is not None)
        stale = w.submitted
        w.guides.toggle()
        self.assertEqual(stale, w.project.job())
        field = w.inspector.fields["X"]
        field.selectAll()
        self.qt.keyClicks(field, "175")
        self.assert_cleared()
        w.inspector.commit.click()
        self.assertNotEqual(w.project.job().scene, stale.scene)
        w.commit(replace(w.project, settings=optical.Settings(order=9, replicates=2)), "B")
        w.run()
        w.completed(stale, {})
        idle(w)
        self.assertEqual(w.result["scene"], json.loads(w.project.job().scene))
        self.assertEqual(w.result["scene"]["surfaces"][0]["baffle"]["center"], [175, 0, 25])
        current = w.result
        w.guides.toggle()
        self.assertIs(w.result, current)
        w.revert()
        self.assert_cleared()

    def test_named_preset_roundtrips_and_invalid_hint_uses_stored_stations(self):
        w = self.w
        for key in ("single", "knife", "double", "cone", "cylinder"):
            with self.subTest(key=key):
                w.reset(self.ui.folded_project())
                self.dialog(lambda d: self.choose(d, key))
                doc = w.project.document()
                raw = json.loads(w.project.job().scene)
                self.assertNotIn("baffle_kind", json.dumps(raw))
                saved = self.ui.TraceProject.read(json.loads(json.dumps(doc)))
                self.assertEqual(saved, w.project)
                d = self.ui.BaffleEditor(w, saved.part("B"))
                self.assertEqual(d.kind, key)
                self.assertEqual(d.draft, saved.part("B"))
                d.deleteLater()
                doc["components"][-1]["baffle_kind"] = "unknown"
                restored = self.ui.TraceProject.read(doc)
                d = self.ui.BaffleEditor(w, restored.part("B"))
                self.assertEqual(d.kind, "custom")
                self.assertEqual(d.draft.optic, saved.part("B").optic)
                d.deleteLater()

    def test_end_on_preview_excludes_the_aperture_and_has_no_solver_effect(self):
        from PySide6.QtCore import QPointF

        w = self.w
        self.dialog(lambda d: self.choose(d, "cone"))
        job = w.project.job()
        w.view.orient(180, 45)
        w.grab()
        region = next(path for uid, path in w.view.targets if uid == "B")
        box = region.boundingRect()
        self.assertFalse(region.contains(box.center()))
        material = box.center() + QPointF(0.3 * box.width(), 0)
        self.assertTrue(region.contains(material))
        w.select("L")
        self.qt.mouseClick(w.view, self.ui.Qt.MouseButton.LeftButton, pos=material.toPoint())
        self.assertEqual(w.selection, "B")
        self.assertEqual(w.project.job(), job)
