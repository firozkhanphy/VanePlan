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
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from optical_trace import SpatialOverlap

from .drawing import heat
from .footprint import draw_footprint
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


def power(x, digits=4):
    if x is None:
        return "—"
    if x == 0:
        return "0 W"
    for scale, unit in [(1, "W"), (1e3, "mW"), (1e6, "µW"), (1e9, "nW"), (1e12, "pW")]:
        if abs(x) * scale >= 0.99999:
            return f"{x * scale:.{digits}g} {unit}"
    return f"{x:.{digits}g} W"


class SensorMap(QWidget):
    def __init__(self):
        super().__init__()
        self.data = None
        self.setMinimumSize(220, 108)
        self.setMouseTracking(True)

    def set_map(self, data, density, measurement=None):
        self.data = data
        self.measurement = measurement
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
            if self.measurement:
                draw_footprint(
                    p,
                    self.box,
                    self.measurement["detector"]["radius_mm"],
                    SpatialOverlap.from_dict(self.measurement["region"]),
                )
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
        measurement = self.result.get("spatial_overlap") if self.result else None
        if measurement and measurement["region"]["detector_id"] != uid:
            measurement = None
        self.map.set_map(det, self.units.currentIndex() == 1, measurement)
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
            issue
            or (
                "Whole detectors. See Footprint for the paired spatial measurement."
                if "spatial_overlap" in report
                else "Matched stop comparison. See Compare for paired estimates and uncertainty."
            )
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


def estimate_text(stat):
    if stat is None:
        return "—"
    if stat.get("hits") == 0:
        return "No hits · unresolved"
    value, se = stat["power_w"], stat["standard_error_w"]
    if se is None:
        return power(value, 5) + "  ·  SE n/a"
    return f"{power(value, 5)} ± {power(se)}"


class FootprintResults(QWidget):
    """Display the run and the public helper's paired estimates without re-binning."""

    def __init__(self):
        super().__init__()
        self.grid = table(
            ["Signal", "Baseline ± SE", "Current ± SE", "Hits  B / C", "Decrease  B − C ± SE"]
        )
        self.grid.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.ResizeToContents
        )
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.title = QLabel()
        self.title.setProperty("bar", True)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        self.throughput = QLabel()
        self.throughput.setTextFormat(Qt.TextFormat.PlainText)
        self.throughput.setProperty("bar", True)
        self.throughput.setWordWrap(True)
        self.notes = QLabel()
        self.notes.setTextFormat(Qt.TextFormat.PlainText)
        self.notes.setWordWrap(True)
        self.notes.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.notes.setMargin(5)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.notes)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        left.addWidget(self.title)
        left.addWidget(self.grid)
        right = QVBoxLayout()
        right.addWidget(self.throughput)
        right.addWidget(self.scroll)
        layout.addLayout(left, 7)
        layout.addLayout(right, 3)

    def clear(self):
        self.title.clear()
        self.throughput.clear()
        self.notes.clear()
        fill(self.grid, [])

    def populate(self, run, science, pair, issue):
        ov = run["spatial_overlap"]
        region = SpatialOverlap.from_dict(ov["region"])
        uid = region.detector_id
        clip = ov["clipping"]
        support = ov["sampling"]
        self.title.setText(
            f"{uid}   U {region.u_mm:g}   V {region.v_mm:g}   R {region.radius_mm:g} mm"
            f"   ·   {100 * clip['coverage_fraction']:.5g}% of footprint active"
            f"   ·   {support['inside_positive_replicates']}/{support['replicates']} positive scrambles"
        )
        primary = run["detectors"][science]["by_scatter_order"][0]
        flags = pair["flags"] if pair else {}
        rows = []
        for label, current, key in (
            (f"{uid}   Scatter inside", ov["inside"], "overlap_scattered"),
            (f"{uid}   Scatter outside", ov["outside"], "outside_scattered"),
            (f"{uid}   Total scatter", ov["total_scattered"], "total_scattered"),
            (f"{science}   Unscattered", primary, "science_unscattered"),
        ):
            base = pair[key]["baseline"] if pair else None
            decrease = "—"
            if pair:
                delta = pair[key]["loss_w" if key == "science_unscattered" else "decrease_w"]
                if flags["truncated_interaction_limit"]:
                    decrease = "Truncated"
                elif not base["power_w"] or not current["power_w"]:
                    decrease = "Unresolved"
                else:
                    decrease = estimate_text(delta)
            hits = f"{base['hits']:,}" if base else "—"
            rows.append(
                (
                    label,
                    estimate_text(base),
                    estimate_text(current),
                    f"{hits} / {current['hits']:,}",
                    decrease,
                )
            )
        fill(self.grid, rows)
        for j in range(self.grid.columnCount()):
            item = self.grid.item(0, j)
            item.setBackground(QColor(UI["selectionBackground"]))
            item.setForeground(QColor(UI["selectionText"]))
            item.setFont(font(13, True))

        title = "Unscattered science  ·  " + science
        notes = []
        if issue:
            notes.append("Comparison blocked. " + issue + " Restore inputs or replace baseline.")
        elif pair:
            channel = pair["science_unscattered"]
            ratio = channel["transmission_ratio"]
            se = channel["transmission_standard_error"]
            text = "unresolved"
            if ratio is not None and not flags["truncated_interaction_limit"] and primary["hits"]:
                text = f"{ratio:.6g}" + ("  ·  SE n/a" if se is None else f" ± {se:.3g}")
            title = f"{science}   Unscattered current / baseline    {text}"
            if flags["truncated_interaction_limit"]:
                notes.append("Truncated comparison. Review the power ledger.")
            if flags["science_loss_sampled"]:
                notes.append("Science loss sampled. Check the beam path.")
            if flags["zero_baseline_science"]:
                notes.append("No baseline science power. Throughput ratio unresolved.")
            if not flags["ratio_defined"]:
                notes.append("Overlap unresolved. Zero sampled power cannot establish extinction.")
            if flags["weak_baseline_overlap"]:
                notes.append("Weak baseline support. Refine with fresh samples.")
            if flags["same_scene_digest"]:
                notes.append("Same scene. Change a stop and retrace.")
        else:
            notes.append("Capture a baseline, change a stop and retrace.")
        if clip["clipped"]:
            notes.insert(0, "Clipped footprint · " + clip["status"].replace("_", " ") + ".")
        if not primary["hits"]:
            notes.insert(0, "Science unresolved. No unscattered hits.")
        if not ov["inside"]["hits"] and not pair:
            notes.append("Overlap unresolved. Zero sampled hits cannot establish extinction.")
        if support["replicates"] == 1:
            notes.append("Single scramble. SE unavailable.")
        if flags.get("post_scatter_specular_present") or ov["post_scatter_specular"]["hits"]:
            notes.append("Includes specular paths after scattering.")
        self.throughput.setText(title)
        self.notes.setStyleSheet("color:" + UI["warningText" if notes else "secondaryText"])
        notes.append(
            "Decrease = baseline (B) − current (C). Positive means less power. "
            "± one standard error across scrambles."
        )
        if pair:
            notes.append(
                f"Baseline {pair['baseline_scene_sha256'][:9]}  /  Current {run['scene_sha256'][:9]}"
            )
        self.notes.setText("\n\n".join(notes))
        self.scroll.verticalScrollBar().setValue(0)
