"""Desktop sweep regressions. Use the same optional Qt environment as test_desktop."""

import importlib.util
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HAS_QT = importlib.util.find_spec("PySide6") is not None
if HAS_QT:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    import bench_desktop as ui
    import bench_explorer as ex
    from test_desktop import idle


def candidate(margin, power, shape="ellipse", **diagnostics):
    return dict(
        margin_mm=margin,
        remaining_mw=power,
        clear=margin >= 0,
        shape=shape,
        half_u_mm=7,
        half_v_mm=7 if shape == "circle" else 4,
        axis="az",
        degrees=10,
        scale=1,
        **diagnostics,
    )


@unittest.skipUnless(HAS_QT, "Install the desktop extra to exercise Qt")
class SweepData(unittest.TestCase):
    def test_pareto_ties_and_filters(self):
        rows = [
            candidate(0.1, 0.01),
            candidate(0.3, 0.02, "circle"),
            candidate(0.2, 0.02),
            candidate(0.1, 0.01, "box"),
            candidate(0.4, 0),
            candidate(-0.1, 0.001),
            candidate(-0.2, 0.005, clearance_status="alignment_violation"),
            candidate(0.5, 0.001, clearance_converged=False),
            candidate(0.6, 0.001, clearance_status="unresolved"),
        ]
        front = ex.frontier(rows)
        self.assertEqual(front, {0, 1, 3})
        self.assertEqual(ex.filtered(rows, "ellipse", "", True, front), [0])
        self.assertEqual(ex.filtered(rows, "", "Unresolved", False, front), [5, 8])
        self.assertEqual(ex.filtered(rows, "", "Violated", False, front), [6])
        self.assertEqual(ex.filtered(rows, "box", "Clear", False, front), [3])
        self.assertEqual(ex.frontier([]), set())
        for status in (
            "reserve_exceeded_alignment_unresolved",
            "axis_contact",
            "gaussian_violation",
        ):
            self.assertEqual(ex.feasibility(candidate(-1, 0, clearance_status=status)), "Violated")

    def test_raw_column_order_and_stable_ties(self):
        rows = [
            candidate(-0.2, 1e-6),
            candidate(-1, 0),
            candidate(0.1, 5e-9, "box"),
            candidate(0.1, 1e-6, "circle"),
        ]
        for i, row in enumerate(rows):
            row.update(degrees=(20, -5, -12, 2)[i], scale=(1.0000002, 1.0000001, 2, 1)[i])
        self.assertEqual(ex.table_order(rows, 1), [2, 1, 3, 0])
        self.assertEqual(ex.table_order(rows, 2), [3, 1, 0, 2])
        self.assertEqual(ex.table_order(rows, 3, True), [3, 0, 1, 2])
        self.assertEqual(ex.table_order(rows, 4), [1, 0, 2, 3])
        self.assertEqual(ex.table_order(rows, 5), [2, 0, 3, 1])
        self.assertEqual(ex.table_order(rows, 5, True), [0, 3, 2, 1])
        self.assertEqual(ex.table_order(rows, -1), [0, 1, 2, 3])

    def test_matched_reference_and_units(self):
        r = dict(
            samples_per_pair=4096,
            seed=17,
            min_margin_mm=0.2,
            pairs=[dict(receiver="A", remaining_mw=v) for v in (0.125, 0.375)],
        )
        ref = ex.current_point(r, 12, 17)
        self.assertEqual(ref, (0.2, 0.5))
        self.assertIn("50.00% lower", ex.comparison(0.25, ref))
        self.assertIn("Unavailable", ex.comparison(0.2, (0.3, 0)))
        self.assertIn("Unavailable", ex.comparison(0, ref))
        self.assertNotIn("100.00%", ex.comparison(1e-14, ref))
        self.assertIsNone(ex.current_point(r, 14, 17))
        self.assertIsNone(ex.current_point(r, 12, 99))
        r["pairs"][1]["receiver"] = "B"
        self.assertIsNone(ex.current_point(r, 12, 17))
        self.assertIsNone(ex.current_point(None, 12, 17))
        for mw, name in [
            (1e3, "W"),
            (1, "mW"),
            (0.001, "µW"),
            (1e-6, "nW"),
            (1e-9, "pW"),
            (1e-12, "fW"),
        ]:
            self.assertEqual(ex.power_text(mw), "1 " + name)
        self.assertEqual(ex.power_text(0), "No hits")


@unittest.skipUnless(HAS_QT, "Install the desktop extra to exercise Qt")
class ExplorerDesktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(ui.STYLE)

    def setUp(self):
        self.w = ui.Window()
        self.e = self.w.explorer
        self.w.show()
        self.w.tabs.setCurrentIndex(2)
        self.w.angles.setText("-25 20 45")
        self.w.scales.setText("1")
        self.w.compare.setChecked(True)
        self.app.processEvents()

    def tearDown(self):
        self.w.saved = self.w.scene.json()
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()

    def load(self, rows):
        # Synthetic solver rows exercise presentation without starting a calculation.
        self.w.jobs.cancel()
        self.w.invalidate()
        self.w.activity.finish()
        grid = ui.Grid(0, (10,), (1,), "az", True)
        self.w.sweep_job = ui.Job(self.w.scene.json(), self.w.samples(), grid=grid)
        self.w.show_sweep(self.w.sweep_job, rows)
        self.app.processEvents()

    def test_plot_table_and_filter_keep_source_index(self):
        w, e = self.w, self.e
        w.scan()
        idle(w)
        self.app.processEvents()
        self.assertEqual(len(w.rows), 6)
        self.assertEqual(e.plot.selected, 0)
        self.assertIsNotNone(e.plot.current)
        with patch.object(w.jobs, "submit", side_effect=AssertionError):
            w.sweep_table.selectRow(1)
            self.assertEqual(e.plot.selected, 1)
            j = next(
                i for i, row in enumerate(w.rows) if row["shape"] == "box" and row["degrees"] == 20
            )
            QTest.mouseClick(e.plot, Qt.MouseButton.LeftButton, pos=e.plot.points[j].toPoint())
            self.assertEqual(w.sweep_table.currentRow(), j)
            self.assertEqual(e.plot.selected, j)
            self.assertEqual(e.title.text(), "Rectangle")
            self.assertIn("20°", e.geometry.text())
            e.shape.setCurrentIndex(e.shape.findData("box"))
            self.assertEqual(e.plot.selected, j)
            self.assertEqual(len(e.plot.visible), 2)
            e.back.emit()
            self.assertEqual(w.workspace.currentIndex(), 0)
            self.assertEqual(e.plot.selected, j)
            self.assertEqual(len(e.plot.visible), 6)
            w.explore.click()
            self.assertEqual(e.plot.selected, j)
        w.apply_row()
        self.assertEqual(w.scene.plates[0].opening, "box")
        self.assertEqual(w.scene.plates[0].az, 20)

    def click_header(self, column):
        h = self.w.sweep_table.horizontalHeader()
        pos = h.viewport().rect().center()
        pos.setX(h.sectionViewportPosition(column) + h.sectionSize(column) // 2)
        QTest.mouseClick(h.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        self.app.processEvents()

    def test_sorted_selection_preview_apply_undo_and_csv(self):
        w, e = self.w, self.e
        before = w.scene.json()
        rows = [
            candidate(0.1, 1e-6),
            candidate(-0.1, 0),
            candidate(0.3, 2e-9, "box"),
            candidate(0.4, 1.1e-7, "box"),
        ]
        for i, r in enumerate(rows):
            r.update(degrees=(25, -5, 15, -20)[i], scale=1 + i / 10, half_u_mm=7 + i)
        self.load(rows)
        w.sweep_table.selectRow(0)
        self.click_header(5)
        self.assertEqual(e.order, [2, 3, 0, 1])
        self.assertEqual(w.sweep_table.currentRow(), 2)
        self.assertEqual(e.plot.selected, 0)
        self.assertEqual(w.sweep_table.item(0, 5).text(), "2 pW")
        self.click_header(5)
        self.assertEqual(e.order, [0, 3, 2, 1])
        self.click_header(5)
        self.assertEqual(e.order, [0, 1, 2, 3])
        self.click_header(1)
        e.shape.setCurrentIndex(e.shape.findData("box"))
        self.app.processEvents()
        self.assertEqual([e.order[p] for p in range(4) if not w.sweep_table.isRowHidden(p)], [3, 2])
        QTest.mouseClick(e.plot, Qt.MouseButton.LeftButton, pos=e.plot.points[3].toPoint())
        self.assertEqual(w.sweep_table.currentRow(), 0)
        self.assertEqual(e.plot.selected, 3)
        e.preview.click()
        self.click_header(4)
        self.assertEqual(e.view.scene.plates[0].az, -20)
        self.assertEqual(e.selected_candidate(), 3)
        w.sweep_table.selectRow(2)
        self.click_header(2)
        self.assertEqual(e.plot.selected, 2)
        self.assertIn("003", e.rank.text())
        expected = ui.apply_candidate(w.scene.plates[0], rows[2])
        self.assertEqual(e.view.scene.plates[0], expected)
        self.assertEqual(e.drawing.plate, expected)
        with (
            patch.object(ui.QFileDialog, "getSaveFileName", return_value=("grid.csv", "")),
            patch.object(ui, "write_csv") as write,
        ):
            e.exportRequested.emit()
            self.assertEqual([r["degrees"] for r in write.call_args.args[1]], [25, -5, 15, -20])
        e.apply.click()
        self.assertEqual(w.scene.plates[0], expected)
        w.revert()
        self.assertEqual(w.scene.json(), before)
        self.assertFalse(e.order)

    def test_empty_filter_and_explicit_violation(self):
        w, e = self.w, self.e
        self.load(
            [
                candidate(0.1, 0.05),
                candidate(
                    -0.01,
                    0.01,
                    "box",
                    clearance_status="alignment_violation",
                    axis_contact="separated",
                    clearance_gap_mm=0.001,
                    gaussian_status="clear",
                    alignment_status="violated",
                ),
            ]
        )
        e.preview.click()
        e.state.setCurrentIndex(e.state.findData("Violated"))
        self.assertEqual(e.plot.selected, 1)
        self.assertFalse(e.apply.isEnabled())
        self.assertIn("Alignment", e.diagnostic.text())
        self.assertIn("separated", e.diagnostic.text())
        self.assertIn("0.001", e.diagnostic.text())
        e.only.click()
        self.app.processEvents()
        self.assertEqual(e.plot.visible, [])
        self.assertFalse(e.preview.isEnabled())
        self.assertFalse(e.preview.isChecked())
        self.assertFalse(e.apply.isEnabled())
        self.assertIsNone(e.view.scene)
        self.assertFalse(e.plot.points)
        self.assertFalse(w.grab().isNull())
        e.state.setCurrentIndex(0)
        self.assertEqual(e.plot.selected, 0)
        self.load([])
        self.assertFalse(w.explore.isEnabled())
        self.assertFalse(w.apply.isEnabled())
        self.assertFalse(w.rows)

    def test_log_and_linear_zero_hits_and_coincident_points(self):
        w, e = self.w, self.e
        w.results = None
        rows = [candidate(0.1, 0), candidate(0.1, 0, "box"), candidate(-0.2, 0)]
        self.load(rows)
        self.assertEqual(e.plot.front, set())
        self.assertIn("extinction", e.advice.text())
        self.assertIn("Unavailable", e.change.text())
        for index in (0, 1):
            e.scale.setCurrentIndex(index)
            self.app.processEvents()
            self.assertEqual(len(e.plot.points), 3)
            self.assertEqual(len({pos.y() for pos in e.plot.points.values()}), 1)
            self.assertEqual(e.power.text(), "No hits")
        pos = e.plot.points[0].toPoint()
        for expected in [0, 1, 0]:
            QTest.mouseClick(e.plot, Qt.MouseButton.LeftButton, pos=pos)
            self.assertEqual(e.plot.selected, expected)
        self.load([candidate(0.1, 0), candidate(0.1, 1e-12)])
        self.assertGreater(e.plot.points[0].y(), e.plot.points[1].y())
        self.assertEqual(e.plot.front, {1})
        self.assertEqual(e.plot.selected, 1)

    def test_power_axis_spacing_and_legacy_review(self):
        w, e = self.w, self.e
        w.results = None
        self.load([candidate(-1, 1e-9), candidate(0, 1e-8), candidate(1, 1e-7)])
        w.sweep_table.selectRow(0)
        self.assertEqual(e.badge.text(), "Unresolved")
        self.assertFalse(w.apply.isEnabled())
        self.assertFalse(e.apply.isEnabled())
        for scale, ratio in ((0, 10), (1, 1)):
            e.scale.setCurrentIndex(scale)
            self.app.processEvents()
            a, b, c = [e.plot.points[i] for i in range(3)]
            self.assertAlmostEqual(b.x() - a.x(), c.x() - b.x())
            self.assertGreater(a.y(), b.y())
            self.assertAlmostEqual(b.y() - c.y(), ratio * (a.y() - b.y()))

    def test_filtered_export_keeps_complete_original_rows(self):
        w, e = self.w, self.e
        rows = [candidate(0.1, 0.01), candidate(0.05, 0.02, "box")]
        self.load(rows)
        e.only.click()
        self.assertEqual(e.plot.visible, [0])
        with (
            patch.object(ui.QFileDialog, "getSaveFileName", return_value=("grid.csv", "")),
            patch.object(ui, "write_csv") as write,
        ):
            e.exportRequested.emit()
            write.assert_called_once_with("grid.csv", rows)
        self.assertIs(w.rows, rows)

    def test_preview_cancel_apply_and_undo(self):
        w, e = self.w, self.e
        before = w.scene.json()
        w.scan()
        idle(w)
        result = w.results
        index = next(i for i, row in enumerate(w.rows) if row["shape"] == "box" and row["clear"])
        w.sweep_table.selectRow(index)
        with patch.object(w.jobs, "submit", side_effect=AssertionError):
            e.preview.click()
            self.app.processEvents()
            self.assertIsNone(e.view.result)
            self.assertFalse(e.view.draw_rays)
            self.assertEqual(e.view.scene.plates[0].opening, "box")
            self.assertIs(w.view.result, result)
            self.assertIs(w.view.scene, w.scene)
            self.assertIs(w.results, result)
            self.assertEqual(w.scene.json(), before)
            self.assertFalse(w.history)
            self.assertFalse(w.dirty())
            self.assertFalse(e.view.grab().isNull())
            w.sweep_table.selectRow(0)
            self.assertEqual(
                e.view.scene.plates[0], ui.apply_candidate(w.scene.plates[0], w.rows[0])
            )
            w.sweep_table.selectRow(index)
            QTest.keyClick(w.sweep_table, Qt.Key.Key_Escape)
            self.assertIsNone(e.view.scene)
            self.assertEqual(w.scene.json(), before)
            e.preview.click()
        target = e.view.scene.json()
        e.apply.click()
        self.assertEqual(w.scene.json(), target)
        self.assertEqual(len(w.history), 1)
        self.assertFalse(w.rows)
        self.assertIsNone(e.view.scene)
        self.assertEqual(w.workspace.currentIndex(), 0)
        w.revert()
        self.assertEqual(w.scene.json(), before)
        self.assertFalse(w.dirty())

    def test_invalidation(self):
        w, e = self.w, self.e
        for action in (
            lambda: w.angles.setText("0 10 5"),
            lambda: w.order.setCurrentIndex(0),
            lambda: w.select("beams", 0),
            lambda: w.enable(),
        ):
            w.select("plates", 0)
            self.load([candidate(0.1, 0.01)])
            e.preview.click()
            action()
            self.assertEqual(w.rows, [])
            self.assertIsNone(e.view.scene)
            self.assertFalse(e.apply.isEnabled())
            self.assertEqual(w.sweep_table.rowCount(), 0)
            self.assertFalse(w.explore.isEnabled())
            self.assertEqual(w.workspace.currentIndex(), 0)
