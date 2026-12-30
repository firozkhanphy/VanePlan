"""Native Qt desktop editor for VanePlan 0.3. All analyses use bench.py."""

import json
import math
import sys
from dataclasses import fields, replace
from pathlib import Path

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from bench import (
    KINDS,
    Beam,
    Bench,
    Disk,
    Plate,
    Source,
    apply_candidate,
    demo,
    read_scene,
    return_leg,
    write_csv,
)
from bench_explorer import Explorer, SHAPES, power_text
from bench_jobs import Activity, Grid, Job, Simulation
from bench_view import View

GROUPS = {
    "beams": "Beam legs",
    "plates": "Baffles",
    "sources": "Scatter sources",
    "receivers": "Receivers",
}
SINGULAR = {
    "beams": "Beam",
    "plates": "Baffle",
    "sources": "Source",
    "receivers": "Receiver",
}
LABELS = {
    "name": "Name",
    "enabled": "Enabled",
    "start": "Start  X Y Z",
    "end": "End  X Y Z",
    "center": "Centre  X Y Z",
    "az": "Azimuth °",
    "el": "Elevation °",
    "roll": "Roll °",
    "outline": "Outline",
    "opening": "Opening",
    "outer": "Outer half sizes",
    "hole": "Hole half sizes",
    "thickness": "Thickness",
    "radius": "Radius",
    "power_mw": "Diffuse mW",
    "waist": "Waist radius",
    "waist_s": "Waist station",
    "wavelength_nm": "Wavelength nm",
    "offset": "Offset bound",
    "pointing_mrad": "Pointing mrad",
    "reserve": "Extra reserve",
    "tail_ppm": "Tail ppm",
}
STYLE = """
QWidget{background:#f6f8fb;color:#233649;font-family:"Segoe UI","DejaVu Sans";font-size:12px;}
QLabel[title="true"]{font-size:14px;font-weight:700;color:#132e47}
QLabel[info="true"]{color:#516780;font-size:11px}
QPushButton, QComboBox,QLineEdit{background:white;border:1px solid #cbd6e1;border-radius:4px;padding:5px 8px;min-height:16px}
QPushButton:hover{background:#e5f2f5;border-color:#76b9bf}
QPushButton:pressed{background:#c9e8e7}
QPushButton:disabled{color:#9ba8b5;background:#f2f5f8}
QPushButton[action="true"]{color:white;background:#08776e;border-color:#08776e;font-weight:600}
QPushButton[action="true"]:hover{background:#09655e}
QTreeWidget,QTableWidget{background:white;alternate-background-color:#f6f9fc;border:1px solid #dae1eb;selection-background-color:#d4ede9;selection-color:#095e5c;outline:none}
QTreeWidget::item{padding:4px}
QHeaderView::section{background:#eaf0f6;color:#354c64;border:0;text-align:left;padding:6px}
QTabWidget::pane{border:0}
QTabBar::tab{padding:6px 12px;color:#516780;border-bottom:2px solid #dae1eb}
QTabBar::tab:selected{border-bottom:2px solid #098578;color:#08776e;font-weight:600}
QMenu{background:#ffffff;border:1px solid #cbd6e1;padding:5px}
QMenu::item{padding:6px 14px}
QMenu::item:selected{background:#d4ede9}
QSplitter::handle{background:#eef2f6}
QStatusBar{color:#4a6078}
"""


def label(t, kind="info"):
    l = QLabel(t)
    l.setTextFormat(Qt.TextFormat.PlainText)
    l.setProperty(kind, True)
    return l


def button(t, fn=None, primary=False):
    b = QPushButton(t)
    b.setProperty("action", primary)
    if fn:
        b.clicked.connect(lambda: fn())
    return b


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(6)
    for it in items:
        if it is None:
            layout.addStretch()
        else:
            layout.addWidget(it)
    return layout


def table(heads):
    t = QTableWidget(0, len(heads))
    t.setHorizontalHeaderLabels(heads)
    t.verticalHeader().hide()
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    return t


def fill(t, rows):
    t.setRowCount(len(rows))
    for i, items in enumerate(rows):
        for j, s in enumerate(items):
            it = QTableWidgetItem(str(s))
            it.setToolTip(str(s))
            t.setItem(i, j, it)


def combo(choices):
    c = QComboBox()
    c.addItems(choices)
    return c


def edit_vector(value):
    return QLineEdit("  ".join(f"{v:.10g}" for v in value))


def parse_vector(text):
    return tuple(float(x) for x in text.replace(",", " ").split())


def power(mw):
    return power_text(mw) if mw else "0 nW"


CLEARANCE_LABELS = {
    "clear": "Clear",
    "reserve_exceeded": "Reserve exceeded",
    "reserve_exceeded_alignment_unresolved": "Reserve (align. unres.)",
    "alignment_violation": "Alignment violation",
    "gaussian_violation": "Gaussian violation",
    "axis_contact": "Axis contact",
    "unresolved": "Unresolved",
}


class Editor(QDialog):
    def __init__(self, parent, scene, key, i, obj):
        super().__init__(parent)
        self.setWindowTitle("Edit " + SINGULAR[key].lower())
        layout = QVBoxLayout(self)
        self.ctx = scene, key, i, obj
        self.setMinimumWidth(390)
        layout.addWidget(label("Component properties", "title"))
        form = QFormLayout()
        self.controls = {}
        for f in fields(obj):
            k = f.name
            v = getattr(obj, k)
            if k in ("outline", "opening"):
                inp = combo(["ellipse", "box"] + (["solid"] if k == "opening" else []))
                inp.setCurrentText(v)
            elif k == "enabled":
                inp = QCheckBox()
                inp.setChecked(v)
            elif isinstance(v, (tuple, list)):
                inp = edit_vector(v)
            else:
                inp = QLineEdit(str(v))
            self.controls[k] = inp
            form.addRow(LABELS[k], inp)
        content = QWidget()
        content.setLayout(form)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        scroll.setMinimumHeight(285)
        layout.addWidget(scroll, 1)
        self.resize(430, min(660, 200 + 40 * len(self.controls)))
        hint = {
            "beams": "A straight leg. Waist station is measured from the start along propagation. Use a new leg after a fold.",
            "plates": "Half sizes are local U and V radii or half widths. Equal ellipse radii make a circle. Azimuth and elevation set the face normal. Roll rotates the aperture.",
            "sources": "Enter total scattered power into the front hemisphere. Radius zero gives a point emitter.",
            "receivers": "An ideal disk facing the specified normal. Receivers measure independently.",
        }[key]
        helptext = label("Dimensions in mm. " + hint)
        helptext.setWordWrap(True)
        layout.addWidget(helptext)
        self.error = label("")
        self.error.setStyleSheet("color:#b03333")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        scene, key, i, obj = self.ctx
        try:
            values = {}
            for k, inp in self.controls.items():
                if isinstance(inp, QComboBox):
                    v = inp.currentText()
                elif isinstance(inp, QCheckBox):
                    v = inp.isChecked()
                elif k == "name":
                    v = inp.text().strip()
                elif isinstance(getattr(obj, k), (tuple, list)):
                    v = parse_vector(inp.text())
                else:
                    v = float(inp.text())
                values[k] = v
            self.new = scene.change(key, i, replace(obj, **values))
        except (ValueError, TypeError) as e:
            self.error.setText(str(e))
            return
        super().accept()


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VanePlan   /   Optical bench")
        self.resize(1280, 800)
        self.scene = demo()
        self.saved = self.scene.json()
        self.history = []
        self.file = None
        self.results = None
        self.rows = []
        self.order = combo(["1,024", "4,096", "16,384", "65,536"])
        self.order.setCurrentIndex(1)
        self.order.setToolTip("Samples per source and receiver pair")
        base = QWidget()
        self.workspace = QStackedWidget()
        self.setCentralWidget(self.workspace)
        self.workspace.addWidget(base)
        layout = QVBoxLayout(base)
        layout.setContentsMargins(15, 10, 15, 4)
        title = label("VanePlan", "title")
        title.setStyleSheet("font-size:22px;color:#0a655f;font-weight:bold")
        self.undo = button("Undo", self.revert)
        self.undo.setEnabled(False)
        layout.addLayout(
            row(
                title,
                label("OPTICAL BENCH   /   0.3"),
                None,
                button("New", lambda: self.reset(Bench())),
                button("Example", lambda: self.reset(demo())),
                button("Open…", self.open),
                button("Save as…", self.save),
                self.undo,
                button("Export…", self.export),
            )
        )
        self.jobs = Simulation(self)
        self.analysis_job = self.sweep_job = self.retry_job = None
        self.activity = Activity(self.jobs)
        self.jobs.completed.connect(self.calculated)
        self.jobs.failed.connect(self.calculation_failed)
        self.activity.cancel.connect(self.cancel_calculation)
        self.activity.retry.connect(self.retry_calculation)
        layout.addWidget(self.activity)
        split = QSplitter()
        layout.addWidget(split, 1)
        left = QWidget()
        sidebar = QVBoxLayout(left)
        sidebar.setContentsMargins(0, 0, 9, 0)
        add = button("+ Add", primary=True)
        menu = QMenu(add)
        for key in GROUPS:
            menu.addAction(SINGULAR[key], lambda checked=False, k=key: self.add(k))
        add.setMenu(menu)
        sidebar.addLayout(row(label("Components", "title"), None, add))
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.itemDoubleClicked.connect(
            lambda item, c: self.edit() if item.parent() else None
        )
        self.tree.currentItemChanged.connect(self.focus)
        sidebar.addWidget(self.tree, 1)
        sidebar.addLayout(
            row(
                button("Edit", self.edit),
                button("Copy", self.copy),
                button("Remove", self.remove),
            )
        )
        self.toggle = button("Disable", self.enable)
        self.turn = button("Add return", self.make_return)
        sidebar.addLayout(row(self.toggle, self.turn))
        self.info = label("")
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(105)
        sidebar.addWidget(self.info)
        split.addWidget(left)
        right = QWidget()
        content = QVBoxLayout(right)
        content.setContentsMargins(9, 0, 0, 0)
        self.view = View()
        self.view.picked.connect(self.select)
        light = QCheckBox("Scatter paths")
        beam = QCheckBox("Envelope")
        for c in (light, beam):
            c.setChecked(True)
        light.toggled.connect(lambda v: self.display("draw_rays", v))
        beam.toggled.connect(lambda v: self.display("draw_beams", v))
        content.addLayout(
            row(
                button("3D", lambda: self.view.orient(-116, 26)),
                button("Top", lambda: self.view.orient(-90, 90)),
                button("Side", lambda: self.view.orient(-90, 0)),
                button("End", lambda: self.view.orient(0, 0)),
                None,
                light,
                beam,
                label("Samples"),
                self.order,
            )
        )
        self.view.orient(-116, 26)
        content.addWidget(self.view, 2)
        content.addLayout(
            row(
                label(
                    "Drag to orbit   ·   Right drag to pan   ·   Scroll to zoom   ·   Double-click to fit"
                ),
                None,
                label("Teal  beam     /     Amber  blocked     /     Pink  received"),
            )
        )
        self.metrics = []
        metrics = QHBoxLayout()
        for heading in ["BARE RECEIVER", "WITH BAFFLES", "TRANSMITTED", "MIN. MARGIN"]:
            widget = QWidget()
            widget.setStyleSheet("background:#e8eff5;border-radius:5px")
            block = QVBoxLayout(widget)
            block.setContentsMargins(12, 7, 12, 8)
            block.setSpacing(2)
            block.addWidget(label(heading))
            value = label("—", "title")
            block.addWidget(value)
            self.metrics.append(value)
            metrics.addWidget(widget)
        content.addLayout(metrics)
        self.tabs = QTabWidget()
        self.pairs = table(["Source", "Receiver", "Bare", "Received", "Visible rays"])
        self.checks = table(["Beam", "Baffle", "Margin after reserve", "Clearance"])
        self.tabs.addTab(self.pairs, "Light transfer")
        self.tabs.addTab(self.checks, "Beam clearance")
        panel = QWidget()
        self.sweep_panel = factory = QVBoxLayout(panel)
        factory.setContentsMargins(0, 5, 0, 0)
        self.axis = combo(["Azimuth", "Elevation", "Roll"])
        self.scales = QLineEdit("0.95  1  1.05")
        self.scales.setMaximumWidth(110)
        self.compare = QCheckBox("Match area")
        self.compare.setToolTip(
            "Compare opening shapes at equal local area for each scale"
        )
        self.compare.toggled.connect(self.invalidate)
        self.angles = QLineEdit("-45 45 5")
        self.angles.setMaximumWidth(105)
        self.angles.setToolTip("Start, stop and positive step in degrees")
        self.apply = button("Apply row", self.apply_row)
        self.explore = button("Explore", self.open_explorer)
        factory.addLayout(
            row(
                self.axis,
                label("Start / end / step °"),
                self.angles,
                label("Hole scales"),
                self.scales,
                self.compare,
                button("Sweep", self.scan, True),
                self.explore,
                self.apply,
                button("CSV", self.csv),
            )
        )
        self.sweep_table = table(
            [
                "Shape",
                "Angle °",
                "Scale",
                "U × V half (mm)",
                "Margin (mm)",
                "Received",
                "Clearance",
            ]
        )
        factory.addWidget(self.sweep_table)
        self.explorer = Explorer(self.sweep_table)
        self.workspace.addWidget(self.explorer)
        self.explorer.back.connect(self.close_explorer)
        self.explorer.applyRequested.connect(self.apply_row)
        self.explorer.exportRequested.connect(self.csv)
        self.explorer.canApply.connect(self.apply.setEnabled)
        self.tabs.addTab(panel, "Baffle sweep")
        self.tabs.setMinimumHeight(156)
        content.addWidget(self.tabs, 1)
        split.addWidget(right)
        split.setSizes([252, 960])
        split.setCollapsible(1, False)
        self.order.currentIndexChanged.connect(self.recompute)
        for inp in [self.angles, self.scales]:
            inp.textChanged.connect(self.invalidate)
        self.axis.currentIndexChanged.connect(self.invalidate)
        for seq, fn in [
            ("Ctrl+Z", self.revert),
            ("Ctrl+O", self.open),
            ("Ctrl+S", self.save),
        ]:
            QShortcut(QKeySequence(seq), self, activated=fn)
        self.refresh("plates", 0)

    def display(self, field, v):
        setattr(self.view, field, v)
        self.view.update()

    def selection(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it and it.parent() else None

    def select(self, key, i):
        if i >= 0 and i < len(getattr(self.scene, key)):
            self.tree.setCurrentItem(
                self.tree.topLevelItem(list(GROUPS).index(key)).child(i)
            )

    def focus(self):
        self.invalidate()
        pick = self.selection()
        self.view.selection = tuple(pick) if pick else None
        self.view.update()
        self.turn.setEnabled(bool(pick and pick[0] == "beams"))
        self.toggle.setEnabled(bool(pick))
        if not pick:
            self.info.setText(
                "Select a component and double-click to edit. Use Add to place one anywhere on the bench."
            )
            return
        key, i = pick
        obj = getattr(self.scene, key)[i]
        self.toggle.setText("Disable" if obj.enabled else "Enable")

        def val(v):
            if isinstance(v, (list, tuple)):
                return "  ".join(f"{x:g}" for x in v)
            return str(v)

        self.info.setText(
            "\n".join(
                f"{LABELS[f.name]}   {val(getattr(obj, f.name))}"
                for f in fields(obj)
                if f.name not in ("enabled", "name")
            )
        )

    def open_explorer(self):
        if self.rows:
            self.explorer.list_panel.addWidget(self.sweep_table)
            self.workspace.setCurrentWidget(self.explorer)
            self.sweep_table.setFocus()

    def close_explorer(self):
        if self.workspace.currentWidget() == self.explorer:
            self.explorer.leave()
            self.sweep_panel.addWidget(self.sweep_table)
            self.workspace.setCurrentIndex(0)

    def invalidate(self):
        # A change in the target or grid invalidates only the sweep.
        self.sweep_job = None
        self.activity.queued = False
        if self.jobs.current and self.jobs.current.grid:
            self.jobs.cancel()
            self.activity.finish()
            self.statusBar().showMessage("Sweep discarded after a change to its inputs.")
        elif self.jobs.current:
            self.activity.sync()
        if self.retry_job and self.retry_job.grid:
            if self.results is None:
                # The failed/cancelled comparison can still be retried on its own.
                self.retry_job = replace(self.retry_job, grid=None)
            else:
                self.retry_job = None
                self.activity.finish()
        self.close_explorer()
        self.rows = []
        self.explorer.clear()
        self.explore.setEnabled(False)

    def refresh(self, key=None, i=None):
        self.tree.clear()
        for k, title in GROUPS.items():
            objs = getattr(self.scene, k)
            root = QTreeWidgetItem(self.tree, [f"{title}    {len(objs)}"])
            font = root.font(0)
            font.setBold(True)
            root.setFont(0, font)
            for j, obj in enumerate(objs):
                it = QTreeWidgetItem(
                    root, [obj.name + ("" if obj.enabled else "   · off")]
                )
                it.setData(0, Qt.ItemDataRole.UserRole, (k, j))
            root.setExpanded(True)
        self.view.scene = self.scene
        if key:
            self.select(key, i)
        self.focus()
        self.undo.setEnabled(bool(self.history))
        self.setWindowTitle(
            "VanePlan   /   "
            + (self.file.name if self.file else "Optical bench")
            + (" *" if self.dirty() else "")
        )
        self.recompute()

    def samples(self):
        return 10 + 2 * self.order.currentIndex()

    def recompute(self):
        self.invalidate()
        job = Job(self.scene.json(), self.samples())
        if self.analysis_job == job and self.results is not None:
            return
        self.retry_job = self.analysis_job = None
        self.results = None
        self.view.result = None
        self.view.update()
        for v in self.metrics:
            v.setText("—")
        for table_ in [self.checks, self.pairs]:
            table_.setRowCount(0)
        self.statusBar().clearMessage()
        self.jobs.submit(job)

    def calculation_failed(self, job, message):
        self.retry_job = self.sweep_job or job
        self.sweep_job = None
        self.activity.queued = False
        self.activity.finish(f"{job.title} failed", message)

    def cancel_calculation(self):
        if not self.jobs.current:
            return
        self.retry_job = self.sweep_job or self.jobs.current
        self.sweep_job = None
        self.activity.queued = False
        self.jobs.cancel()
        self.activity.finish("Cancelled", "No partial results were applied.")

    def retry_calculation(self):
        if self.retry_job and self.retry_job.grid:
            self.scan()
        else:
            self.recompute()

    def calculated(self, job, result):
        # Delivery runs on the GUI thread. Recheck the snapshot even after matching run ID.
        if (job.scene, job.order) != (self.scene.json(), self.samples()):
            self.recompute()
            return
        self.activity.finish()
        if job.grid:
            if self.sweep_job == job and tuple(self.selection() or ()) == ("plates", job.grid.index):
                self.show_sweep(job, result)
            return
        self.analysis_job = job
        self.show_analysis(result)
        if self.sweep_job:
            self.activity.queued = False
            self.jobs.submit(self.sweep_job)

    def show_analysis(self, r):
        self.results = r
        self.view.result = r
        pairs = r["pairs"]
        if pairs and len({p["receiver"] for p in pairs}) == 1:
            before = sum(p["bare_mw"] for p in pairs)
            after = sum(p["remaining_mw"] for p in pairs)
            self.metrics[0].setText(power(before))
            self.metrics[1].setText(power(after) if after > 0 else "No hits")
            self.metrics[2].setText(
                f"{after / before:.2%}" if before and after else "—"
            )
        elif pairs:
            self.metrics[0].setText("See pairs")
        gap = r["min_margin_mm"]
        overall_status = r.get("clearance_status")
        if gap is not None:
            self.metrics[3].setText(f"{gap:+.4f} mm")
            color = (
                "#08776e"
                if overall_status == "clear"
                else "#9a6700"
                if overall_status == "unresolved"
                else "#b13b2b"
            )
            self.metrics[3].setStyleSheet("color:" + color)
        fill(
            self.pairs,
            [
                (
                    x["source"],
                    x["receiver"],
                    power(x["bare_mw"]),
                    power(x["remaining_mw"]) if x["remaining_mw"] else "No hits",
                    f"{x['visible_samples']:,} / {r['samples_per_pair']:,}",
                )
                for x in pairs
            ],
        )
        fill(
            self.checks,
            [
                (
                    x["beam"],
                    x["plate"],
                    f"{x['margin_mm']:+.5f} mm",
                    CLEARANCE_LABELS.get(x.get("status"), "Unresolved"),
                )
                for x in r["checks"]
            ],
        )
        self.statusBar().showMessage(
            (
                f"Clearance status: {CLEARANCE_LABELS.get(overall_status, overall_status)}.   "
                if overall_status not in (None, "clear")
                else ""
            )
            + (
                "Direct diffuse transfer only. Zero sampled hits do not establish zero light."
                if pairs
                else "Enable a source and receiver for diffuse transfer."
            )
        )
        if not pairs and r["checks"]:
            self.tabs.setCurrentIndex(1)

    def commit(self, scene, key, i):
        self.history.append((self.scene, self.selection()))
        self.history = self.history[-50:]
        self.scene = scene
        self.refresh(key, i)

    def revert(self):
        if self.history:
            self.scene, selected = self.history.pop()
            self.refresh(*(selected or (None, None)))

    def name(self, base):
        used = {obj.name for k in KINDS for obj in getattr(self.scene, k)}
        return next(f"{base} {i}" for i in range(1, 402) if f"{base} {i}" not in used)

    def dialog(self, key, i, obj):
        d = Editor(self, self.scene, key, i, obj)
        if d.exec():
            self.commit(d.new, key, i)

    def add(self, key):
        name = self.name(SINGULAR[key])
        obj = {
            "beams": Beam(name, (0, 0, 0), (260, 0, 0)),
            "plates": Plate(name, (145, 0, 0)),
            "sources": Source(name, (240, 28, 5), az=180, radius=2),
            "receivers": Disk(name, (0, 0, 0)),
        }[key]
        self.dialog(key, len(getattr(self.scene, key)), obj)

    def edit(self):
        if self.selection():
            k, i = self.selection()
            self.dialog(k, i, getattr(self.scene, k)[i])

    def enable(self):
        if self.selection():
            k, i = self.selection()
            obj = getattr(self.scene, k)[i]
            self.commit(
                self.scene.change(k, i, replace(obj, enabled=not obj.enabled)), k, i
            )

    def copy(self):
        if self.selection():
            k, i = self.selection()
            self.dialog(
                k,
                len(getattr(self.scene, k)),
                replace(getattr(self.scene, k)[i], name=self.name(SINGULAR[k])),
            )

    def remove(self):
        if self.selection():
            k, i = self.selection()
            self.commit(self.scene.change(k, i, None), k, max(0, i - 1))

    def make_return(self):
        if not self.selection() or self.selection()[0] != "beams":
            return
        dialog, ok = QInputDialog.getText(
            self,
            "Ideal translated return",
            "Transverse shift X Y Z and extra path (mm)",
            text="0 6 0 0",
        )
        if not ok:
            return
        try:
            x, y, z, d = parse_vector(dialog)
            obj = return_leg(
                self.scene.beams[self.selection()[1]], (x, y, z), d, self.name("Return")
            )
            self.dialog("beams", len(self.scene.beams), obj)
        except ValueError as e:
            self.warn(e)

    def warn(self, error):
        QMessageBox.warning(self, "VanePlan", str(error))

    def dirty(self):
        return self.scene.json() != self.saved

    def abandon(self):
        if not self.dirty():
            return True
        return (
            QMessageBox.question(
                self,
                "Unsaved bench",
                "Discard unsaved changes?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        )

    def closeEvent(self, event):
        if not self.abandon():
            event.ignore()
            return
        self.jobs.shutdown()

    def reset(self, scene, path=None):
        if not self.abandon():
            return
        self.history = []
        self.scene = scene
        self.saved = scene.json()
        self.file = path
        self.view.orient(-116, 26)
        self.refresh("plates", 0)

    def open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open bench or tube layout", "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            scene = read_scene(data)
            if scene.baffles:
                raise ValueError(
                    f"This scene contains {len(scene.baffles)} parametric profile "
                    f"baffle{'s' if len(scene.baffles) != 1 else ''}, which the "
                    "desktop editor and 3D viewport do not support yet. "
                    "Use the headless engine (bench.py / baffle_profile.py) to inspect "
                    "and analyse this scene."
                )
            if "design" in data:
                QMessageBox.information(
                    self,
                    "Tube import",
                    "Nominal plates and a beam along +X only. The tube wall, keep-outs and manufacturing errors stay in the 0.2 tool. Recheck tolerances separately.",
                )
            self.reset(scene, Path(path) if "design" not in data else None)
        except (OSError, ValueError, TypeError, OverflowError) as e:
            self.warn(e)

    def save(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save editable bench", str(self.file or "bench.json"), "JSON (*.json)"
        )
        if path:
            try:
                self.saved_text = self.scene.json()
                Path(path).write_text(self.saved_text, encoding="utf-8")
                self.saved = self.saved_text
                self.file = Path(path)
                self.setWindowTitle("VanePlan   /   " + self.file.name)
            except OSError as e:
                self.warn(e)

    def export(self):
        if self.results is None:
            return self.warn("Complete a bench analysis before exporting.")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export scene and numerical report", "report.json", "JSON (*.json)"
        )
        if path:
            try:
                # Export the matched run without viewport-only rays or a second simulation.
                report = dict(self.results)
                report["pairs"] = [
                    {k: v for k, v in pair.items() if k != "rays"} for pair in report["pairs"]
                ]
                Path(path).write_text(
                    json.dumps(
                        {"scene": json.loads(self.scene.json()), "results": report},
                        indent=2,
                        allow_nan=False,
                    ),
                    encoding="utf-8",
                )
            except (OSError, ValueError) as e:
                self.warn(e)

    def scan(self):
        if not self.selection() or self.selection()[0] != "plates":
            return self.warn("Select a baffle in Components.")
        try:
            start, end, step = parse_vector(self.angles.text())
            if not (step > 0 and end >= start and (end - start) / step < 500):
                raise ValueError("Check start, stop and step.")
            angles = [
                start + i * step
                for i in range(math.floor((end - start) / step + 1e-10) + 1)
            ]
            i = self.selection()[1]
            axis = ["az", "el", "roll"][self.axis.currentIndex()]
            scales = (
                [1.0]
                if self.scene.plates[i].opening == "solid"
                else parse_vector(self.scales.text())
            )
            if not all(math.isfinite(x) for x in (*angles, *scales)):
                raise ValueError("Use finite angles and hole scales.")
            grid = Grid(i, tuple(angles), tuple(scales), axis, self.compare.isChecked())
            job = Job(self.scene.json(), self.samples(), grid=grid)
        except (ValueError, OverflowError) as e:
            return self.warn(e)
        if self.sweep_job == job:
            if self.rows:
                self.open_explorer()
            return
        self.invalidate()
        self.retry_job = None
        self.sweep_job = job
        base = replace(job, grid=None)
        if self.results is None or self.analysis_job != base:
            # At startup or after an edit, reuse the in-flight comparison analysis.
            self.activity.queued = True
            self.jobs.submit(base)
            self.activity.sync()
        else:
            self.jobs.submit(job)

    def show_sweep(self, job, rows):
        self.rows = rows
        with QSignalBlocker(self.sweep_table):
            fill(
                self.sweep_table,
                [
                    (
                        SHAPES[r["shape"]],
                        f"{r['degrees']:g}",
                        f"{r['scale']:g}",
                        "—" if r["shape"] == "solid" else f"{r['half_u_mm']:.3f} × {r['half_v_mm']:.3f}",
                        f"{r['margin_mm']:+.5f}",
                        power(r["remaining_mw"]) if r["remaining_mw"] else "No hits",
                        CLEARANCE_LABELS.get(r.get("clearance_status"), "Clear" if r["clear"] else "Unresolved"),
                    )
                    for r in self.rows
                ],
            )
        self.explorer.load(self.scene, job.grid.index, self.results, self.rows, job.order, job.seed)
        self.explore.setEnabled(bool(self.rows))
        self.open_explorer()
        self.statusBar().showMessage(
            "Frontier compares clear designs with positive sampled power. Known incomplete refinements are excluded."
        )

    def apply_row(self):
        j = self.explorer.selected_candidate()
        if not self.rows or j < 0 or self.explorer.plot.selected != j:
            return
        r = self.rows[j]
        if not r["clear"]:
            return self.warn(
                f"Clearance status is {CLEARANCE_LABELS.get(r.get('clearance_status'), 'Unresolved')}. Inspect this case manually."
            )
        k, i = self.selection()
        p = self.scene.plates[i]
        p = apply_candidate(p, r)
        self.commit(self.scene.change(k, i, p), k, i)
        self.tabs.setCurrentIndex(0)

    def csv(self):
        if not self.rows:
            return self.warn("Run a sweep first.")
        path, _ = QFileDialog.getSaveFileName(
            self, "Save sweep", "sweep.csv", "CSV (*.csv)"
        )
        if path:
            try:
                write_csv(path, self.rows)
            except OSError as e:
                self.warn(e)


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    win = Window()
    win.show()
    if "--smoke-test" in sys.argv:
        app.processEvents()
        win.scan()
        from PySide6.QtCore import QDeadlineTimer
        from PySide6.QtTest import QTest

        deadline = QDeadlineTimer(90000)
        while win.jobs.busy and not deadline.hasExpired():
            QTest.qWait(20)
        if not win.rows or not win.rows[0]["clear"]:
            error = win.activity.message.text()
            win.close()
            raise RuntimeError(f"No valid sweep result. {error}")
        win.apply_row()
        win.revert()
        win.close()
        return
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
