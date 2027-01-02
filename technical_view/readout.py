"""Views onto completed runs. All powers come from the engine's full reductions."""

import numpy as np
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .drawing import heat
from .theme import UI, font


def table(headings):
    grid = QTableWidget(0, len(headings))
    grid.setHorizontalHeaderLabels(headings)
    grid.verticalHeader().hide()
    grid.verticalHeader().setDefaultSectionSize(25)
    grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    grid.setAlternatingRowColors(True)
    return grid


def fill(grid, rows):
    grid.setRowCount(0)
    for i, row in enumerate(rows):
        grid.insertRow(i)
        for j, text in enumerate(row):
            cell = QTableWidgetItem(str(text))
            cell.setToolTip(str(text))
            if j:
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.setItem(i, j, cell)


def power(x):
    if x is None:
        return "—"
    if x == 0:
        return "0 W"
    for scale, unit in [(1, "W"), (1e3, "mW"), (1e6, "µW"), (1e9, "nW"), (1e12, "pW")]:
        if abs(x) * scale >= 0.99999:
            return f"{x*scale:.4g} {unit}"
    return f"{x:.4g} W"


class SensorMap(QWidget):
    def __init__(self):
        super().__init__()
        self.data = None
        self.setMinimumSize(220, 108)
        self.setMouseTracking(True)

    def set_map(self, data, density):
        self.data = data
        self.density = density
        if data:
            self.array = np.asarray(data["irradiance_w_m2" if density else "pixel_w"], float)
            self.peak = np.nanmax(self.array)
            self.units = "W/m²" if density else "W/pixel"
        self.update()

    def mouseMoveEvent(self, event):
        if self.data and hasattr(self, "box") and self.box.contains(event.pos()):
            n = len(self.array)
            u = (event.pos().x() - self.box.x()) * n // self.box.width()
            v = n - 1 - (event.pos().y() - self.box.y()) * n // self.box.height()
            self.setToolTip(
                f"U {u}   V {v}   {self.array[v,u]:.5g} {self.units}"
                if self.data["area_m2"][v][u]
                else "Outside active disk"
            )
        else:
            self.setToolTip("")

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.fillRect(self.rect(), QColor("white"))
            p.setFont(font(12))
            p.setPen(QColor(UI["text"]))
            if not self.data:
                p.drawText(
                    self.rect(), Qt.AlignmentFlag.AlignCenter, "Run trace to inspect a detector"
                )
                return
            size = max(10, min(self.height() - 26, self.width() - 128))
            x = max(18, (self.width() - size - 90) // 2)
            y = (self.height() - size - 12) // 2
            n = len(self.array)
            self.box = QRect(x, y, size, size)
            import numpy as np
            from PySide6.QtGui import QImage

            colors = heat(np.nan_to_num(self.array), self.peak)
            colors[np.array(self.data["area_m2"]) == 0] = 241
            pixels = np.ascontiguousarray(colors[::-1])
            image = QImage(pixels.data, n, n, n * 3, QImage.Format.Format_RGB888)
            p.drawImage(self.box, image)
            p.drawText(x - 16, y + 12, "+V")
            p.drawText(x + size - 18, y + size + 15, "+U")
            p.drawText(x + size + 14, y + 13, self.units)
            top = y + 23
            for i, rgb in enumerate(heat(np.linspace(1, 0, size - 24), 1)):
                p.fillRect(x + size + 14, top + i, 10, 1, QColor(*rgb))
            for fraction in (1, 0.5, 0):
                p.drawText(
                    x + size + 31,
                    int(top + 10 + (1 - fraction) * (size - 36)),
                    f"{self.peak*fraction:.2g}",
                )
        finally:
            p.end()


def sample_note(det):
    if not det:
        return ""
    n = sum(p > 0 for row in det["pixel_w"] for p in row)
    return (
        f"{det['hits']:,} hits · {n:,} pixels with power. "
        "Sparse maps can be dominated by sampling noise."
        if n
        else "No sampled power. Extinction is unproven."
    )


class Overview(QWidget):
    """Compact readout. Full tables, pixel filtering and pairing live in TraceResults."""

    pathPicked = Signal(object)

    def __init__(self):
        super().__init__()
        self.totals = table(["Detector", "Total", "Primary¹", "Scatter", "Total SE"])
        self.paths = table(["Detected family", "Power", "Branches"])
        for i in (1, 2):
            self.paths.horizontalHeader().setSectionResizeMode(
                i, QHeaderView.ResizeMode.ResizeToContents
            )
        self.paths.cellClicked.connect(self.pick)
        self.paths.cellActivated.connect(self.pick)
        self.totals.cellClicked.connect(lambda row, col: self.target.setCurrentIndex(row))
        self.map = SensorMap()
        self.target = QComboBox()
        self.target.setAccessibleName("Overview detector")
        self.units = QComboBox()
        self.units.addItems(["Power / pixel", "Irradiance (W/m²)"])
        self.units.currentIndexChanged.connect(self.refresh_map)
        self.target.currentIndexChanged.connect(self.refresh_map)
        self.compare = table(["Signal", "Baseline", "Current"])
        self.note = QLabel()
        self.comparison = QLabel()
        self.sampling = QLabel()
        self.result = None
        strip = QHBoxLayout(self)
        strip.setSpacing(2)
        strip.setContentsMargins(0, 0, 0, 0)
        for widget, weight, note in (
            (self.totals, 32, self.note),
            (self.map, 23, None),
            (self.paths, 24, self.sampling),
            (self.compare, 21, self.comparison),
        ):
            col = QVBoxLayout()
            col.setSpacing(1)
            if widget is self.map:
                bar = QHBoxLayout()
                bar.addWidget(self.target)
                bar.addWidget(self.units)
                col.addLayout(bar)
            col.addWidget(widget)
            if note:
                note.setWordWrap(True)
                note.setMargin(5)
                col.addWidget(note)
            strip.addLayout(col, weight)

    def pick(self, row, col):
        self.pathPicked.emit(self.families[row])

    def refresh_map(self):
        uid = self.target.currentText()
        det = self.result["detectors"].get(uid) if self.result else None
        self.sampling.setText(sample_note(det))
        self.map.set_map(det, self.units.currentIndex() == 1)
        self.families = (
            [
                f
                for f in self.result["families"]
                if f["path"][-1]["event"] == "detect" and f["path"][-1]["component"] == uid
            ]
            if det
            else []
        )
        rows = []
        for f in self.families:
            route = " → ".join(
                s["component"] + {"specular": " (S)", "lambertian": " (L)"}.get(s["event"], "")
                for s in f["path"]
            )
            rows.append((route, power(f["power_w"]), f["branches"]))
        fill(self.paths, rows)
        if det:
            self.totals.selectRow(self.target.currentIndex())

    def populate(self, report, baseline=None, uid=None):
        from PySide6.QtCore import QSignalBlocker

        from bench_explorer import comparison_issue

        self.result = report
        dets = report["detectors"] if report else {}

        def reading(d):
            return power(d["power_w"]) if d["hits"] else "No hits"

        fill(
            self.totals,
            [
                (
                    k,
                    reading(d),
                    *(reading(o) for o in d["by_scatter_order"]),
                    power(d["standard_error_w"]),
                )
                for k, d in dets.items()
            ],
        )
        with QSignalBlocker(self.target):
            self.target.clear()
            self.target.addItems(list(dets))
            if uid in dets:
                self.target.setCurrentText(uid)
        self.refresh_map()
        fill(self.compare, [])
        if not report:
            self.note.clear()
            self.comparison.clear()
            return
        s = report["settings"]
        self.note.setText(
            f'{s["replicates"]} scrambles × {2**s["order"]:,} launches   ·   Seed {s["seed"]}\n¹ Unscattered. SE = standard error.\nL = diffuse    S = specular    ·    No hits ≠ extinction.'
        )
        issue = comparison_issue(baseline, report)
        self.comparison.setText(
            issue or "Matched stop comparison. See Compare for paired estimates and uncertainty."
        )
        if not issue:
            fill(
                self.compare,
                [
                    (
                        f"{key} {label}",
                        reading(baseline["detectors"][key]["by_scatter_order"][i]),
                        reading(d["by_scatter_order"][i]),
                    )
                    for key, d in dets.items()
                    for i, label in enumerate(("primary", "scatter"))
                ],
            )
