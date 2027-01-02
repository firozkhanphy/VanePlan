"""Native Qt optical trace and prescribed bench workspaces."""

import json
import math
import sys
from dataclasses import fields, replace
from pathlib import Path

import numpy as np
import optical_trace as optical
from optical_trace.example import experiment
from PySide6.QtCore import QIODevice, QSaveFile, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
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
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabBar,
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
    _atomic_text,
    apply_candidate,
    demo,
    frame,
    read_scene,
    return_leg,
    write_csv,
)
from baffle_profile import AxisymmetricProfile, ProfileBaffle
from bench_explorer import (
    SHAPES,
    TUBE_FAILED,
    BaffleEditor,
    Explorer,
    MapPanel,
    TraceResults,
    feasibility,
    power_text,
)
from bench_jobs import Activity, Grid, Job, Part, Simulation, TraceProject
from bench_view import TraceView, View, optical_geometry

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
    "tube_reserve_failed": TUBE_FAILED,
}


def sweep_label(row):
    state = feasibility(row)
    if state == "Violated":
        status = row.get("nominal_clearance_status", row.get("clearance_status"))
        return CLEARANCE_LABELS.get(status, state)
    if state == "Unresolved" and row.get("tube_reserve_status") == "inconclusive":
        return "Tube reserve inconclusive"
    return state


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
        self.setStyleSheet(STYLE)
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
        # Keep the original qualification visible on both pages, even during a new run.
        container = QWidget()
        self.setCentralWidget(container)
        pages = QVBoxLayout(container)
        pages.setContentsMargins(0, 0, 0, 0)
        self.tube_status = label("")
        self.tube_status.setWordWrap(True)
        self.tube_status.setMargin(6)
        pages.addWidget(self.tube_status)
        self.workspace = QStackedWidget()
        pages.addWidget(self.workspace, 1)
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
        for heading in ["BARE RECEIVER", "WITH BAFFLES", "TRANSMITTED", "MIN. NOMINAL MARGIN"]:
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
        self.checks = table(["Beam", "Baffle", "Margin after reserve", "Nominal clearance"])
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
                "Nominal margin (mm)",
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
        self.show_tube_status()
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

    def show_tube_status(self):
        source = self.scene.tube_import
        self.tube_status.setVisible(source is not None)
        if source is None:
            self.tube_status.clear()
            return
        report = source.report()
        verdict = {
            "failed_reserve": "failed",
            "inconclusive": "inconclusive",
            "clear": "passed",
            "no_vanes": "not checked (no vanes)",
        }[report["status"]]
        text = f"Original tube reserve {verdict}."
        if report["vanes"]:
            limiting = min(report["vanes"], key=lambda v: v["margin_after_reserve_mm"])
            text += (
                f" Minimum clearance {limiting['clearance_before_reserve_mm']:+.6g} mm"
                f" before {report['reserve_mm']:g} mm reserve."
                f" Margin {limiting['margin_after_reserve_mm']:+.6g} mm."
            )
        self.tube_status.setText(text + " Requalify edited layouts in the tube solver.")
        color = {"failed_reserve": "#b13b2b", "inconclusive": "#9a6700"}.get(
            report["status"], "#354c64"
        )
        self.tube_status.setStyleSheet(f"background:#e8eff5; color:{color}; font-weight:bold")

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
        nominal = r.get("nominal_clearance_status", overall_status)
        if gap is not None:
            self.metrics[3].setText(f"{gap:+.6g} mm")
            color = (
                "#08776e"
                if nominal == "clear"
                else "#9a6700"
                if nominal == "unresolved"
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
        clearance = ""
        if overall_status not in (None, "clear") and ("tube_import" not in r or overall_status != nominal):
            clearance = f"{CLEARANCE_LABELS.get(overall_status, 'Unresolved')}.   "
        if "tube_import" in r:
            clearance += f"Nominal bench · {CLEARANCE_LABELS.get(nominal, 'No active checks')}.   "
        self.statusBar().showMessage(
            clearance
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
                self.scene.save(path)
                self.saved = self.scene.json()
                self.file = Path(path)
                self.setWindowTitle("VanePlan   /   " + self.file.name)
            except (OSError, ValueError) as e:
                self.warn(f"Could not save bench to {path}.\n{e}")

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
                with _atomic_text(path) as stream:
                    json.dump(
                        {"scene": json.loads(self.scene.json()), "results": report},
                        stream,
                        indent=2,
                        allow_nan=False,
                    )
            except (OSError, ValueError) as e:
                self.warn(f"Could not export report to {path}.\n{e}")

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
                        sweep_label(r),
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
        if feasibility(r) != "Clear":
            return self.warn(f"{sweep_label(r)}. Inspect this case manually.")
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


# Optical trace workspace. Keep its explicit-run model independent of Window's
# automatic prescribed-source analysis and clearance results.
TRACE_STYLE = """
QWidget {background:#ffffff; color:#1b344c; font-size:12px}
QLabel[title="true"] {color:#16334b; font-size:14px; font-weight:700}
QLabel[info="true"] {color:#50677b; font-size:11px}
QLabel[section="true"] {font-size:11px; color:#476581; font-weight:700; padding-top:5px}
QPushButton, QComboBox, QLineEdit {border:1px solid #cbd6e1; border-radius:4px; padding:5px 8px; min-height:17px}
QLineEdit {selection-background-color:#097d75}
QLineEdit:focus,QComboBox:focus,QPushButton:focus{border:1px solid #007f78}
QPushButton:hover{background:#e8f4f4;border-color:#76a6a6}
QPushButton:disabled{background:#f6f8fa;color:#8496a6}
QPushButton[action="true"]{font-weight:bold;background:#00786e;color:white;border:1px solid #00786e;padding:6px 13px}
QPushButton[action="true"]:hover{background:#00655f}
QPushButton[action="true"]:disabled{background:#a9bfbe;border-color:#a9bfbe;color:white}
QPushButton::menu-indicator {subcontrol-position:right center; right:6px}
QPushButton[menuButton="true"]{padding-right:21px}
QPushButton[flatTool="true"]{border:1px solid transparent; padding:4px 7px}
QPushButton[flatTool="true"]:checked{background:#dcebf0;color:#095c61;border-color:#c8dee4}
QPushButton[flatTool="true"]:hover{background:#e5f0f3}
QSplitter::handle{background:#d6dfe7}
QTreeWidget {border:0;outline:0;alternate-background-color:white}
QTreeWidget::item {padding:6px 1px;border-radius:4px}
QTreeWidget::item:selected {background:#daf1ef;color:#00665f}
QTableWidget {gridline-color:#e3eaf1;border:1px solid #dfe7ed;alternate-background-color:#f6f9fc;selection-background-color:#d6efee;selection-color:#075652}
QHeaderView::section{border:0;padding:5px 4px;background:#edf2f7;color:#49627a;font-size:11px;font-weight:bold}
QTabBar::tab {padding:7px 10px;color:#516780;border-bottom:2px solid #e8edf2}
QTabBar::tab:selected {border-bottom:2px solid #00776e;color:#006d65;font-weight:700}
QTabBar::tab:disabled{color:#8e9ca8}
QScrollArea {border:0}
QStatusBar {border-top:1px solid #dce4ec}
"""


def section(title):
    return label(title, "section")


def flat(title, callback):
    b = button(title, callback)
    b.setProperty("flatTool", True)
    return b


def menu_button(title, entries, primary=False):
    b = button(title, primary=primary)
    b.setProperty("menuButton", True)
    m = QMenu(b)
    for name, fn in entries:
        m.addAction(name, fn)
    b.setMenu(m)
    return b


def part_icon(kind):
    pm = QPixmap(40, 40)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = {
        optical.Laser: "#008779",
        optical.Detector: "#ae620a",
        optical.Mirror: "#4566b3",
        optical.Absorber: "#526778",
    }[kind]
    p.setPen(QPen(QColor(color), 1.6))
    if kind == optical.Laser:
        p.drawEllipse(2, 7, 6, 6)
        for y in (5, 10, 15):
            p.drawLine(9, 10, 18, y)
    elif kind == optical.Detector:
        p.drawRoundedRect(2, 2, 16, 16, 4, 4)
        for i in (8, 12):
            p.drawLine(i, 3, i, 17)
            p.drawLine(3, i, 17, i)
    elif kind == optical.Mirror:
        p.drawLine(2, 17, 17, 2)
        for i in (6, 10, 14):
            p.drawLine(i, 20 - i, i + 3, 23 - i)
    else:
        p.drawEllipse(2, 2, 16, 16)
        p.drawEllipse(7, 7, 6, 6)
    p.end()
    return QIcon(pm)


def angles_of(obj):
    if isinstance(obj, optical.Absorber):
        p = obj.plate
        return p.az, p.el, p.roll
    nx, ny, nz = obj.frame.normal
    az = math.degrees(math.atan2(ny, nx))
    el = math.degrees(math.atan2(nz, math.hypot(nx, ny)))
    u0, v0, _ = frame(az, el).T
    roll = math.degrees(math.atan2(np.dot(obj.frame.u, v0), np.dot(obj.frame.u, u0)))
    return az, el, roll


def pose(center, angles):
    axes = frame(*angles)
    # Exact octants can otherwise land on opposite sides of a pixel boundary
    # when entered as angles vs normalized direction pairs in a snapshot.
    if all(angle % 45 == 0 for angle in angles):
        for value in (0.0, 1.0, -1.0, 1 / math.sqrt(2), -1 / math.sqrt(2)):
            axes[np.abs(axes - value) < 1e-15] = value
    return optical.Frame(center, axes[:, 2], axes[:, 0])


class TraceInspector(QWidget):
    supports_profiles = False
    changed = Signal()
    applyRequested = Signal()
    baffleRequested = Signal()

    def __init__(self):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        self.commit = button("Apply changes", self.applyRequested.emit, True)
        self.discard = button("Reset")
        footer = row(self.discard, self.commit)
        footer.setContentsMargins(11, 0, 11, 10)
        outer.addLayout(footer)
        self.load(None)

    def load(self, part):
        self.part = part
        self.pending = False
        self.commit.setEnabled(False)
        self.discard.setEnabled(False)
        self.fields = {}
        content = QWidget()
        # Return in an editor can commit while that field still handles a key event.
        old = self.scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self.scroll.setWidget(content)
        self.scroll.verticalScrollBar().setValue(0)
        form = QVBoxLayout(content)
        form.setSpacing(6)
        form.setContentsMargins(12, 9, 12, 8)
        if not part:
            message = label(
                "Choose + Add to place your laser, a mirror, a detector or an absorbing stop. Select any component to edit its physical properties."
            )
            message.setWordWrap(True)
            form.addWidget(message)
            form.addStretch()
            return
        obj = part.optic
        self.initial = {}

        def field(key, value, caption=None):
            text = value if isinstance(value, str) else f"{value:.13g}"
            editor = QLineEdit(text)
            editor.setMinimumWidth(38)
            editor.setAccessibleName(caption or key)
            if key != "name":
                editor.setAlignment(Qt.AlignmentFlag.AlignRight)
            editor.textEdited.connect(self.edited)
            editor.returnPressed.connect(self.applyRequested)
            self.fields[key] = editor
            self.initial[key] = text
            if caption:
                name = QLabel(caption)
                name.setMinimumWidth(132)
                form.addLayout(row(name, editor))
            return editor

        form.addLayout(row(label(part.id, "title"), field("name", part.name)))
        form.addWidget(section("POSITION   /   mm"))
        center, _ = optical_geometry(obj)

        def triple(keys, values):
            top = QHBoxLayout()
            for key, x in zip(keys, values):
                col = QVBoxLayout()
                col.setSpacing(2)
                col.addWidget(label(key))
                col.addWidget(field(key, x))
                top.addLayout(col, 1)
            form.addLayout(top)

        triple(("X", "Y", "Z"), center)
        form.addWidget(section("ORIENTATION   /   degrees"))
        triple(("Azimuth", "Elevation", "Roll"), angles_of(obj))
        form.addWidget(label("World Z → local −U → local normal"))
        self.axes = label("")
        self.axes.setStyleSheet(
            "font-family:Consolas,monospace;font-size:11px;padding:5px;background:#eef4f7;color:#35546c"
        )
        form.addWidget(self.axes)
        self.derived = label("")
        self.derived.setWordWrap(True)
        if isinstance(obj, optical.Laser):
            form.addWidget(section("TEM₀₀   /   LASER"))
            field("power", obj.power_w, "Power (W)")
            field("wave", obj.wavelength_nm, "Wavelength (nm)")
            field("waist", obj.waist_mm, "1/e² waist (mm)")
            field("station", obj.waist_position_mm, "Waist position (mm)")
            field("pol", obj.linear_reference_deg, "Polarization (°)")
            note = "Positive waist position is downstream. Linear polarization from U toward V is metadata only."
        elif part.profiled:
            profile = obj.plate.profile
            form.addWidget(section("ABSORBING BAFFLE   /   mm"))
            form.addWidget(
                label(
                    f"Outer R   {profile.outer_radius:g}     ·     Minimum R   {profile.min_bore_radius:g}\n"
                    f"Local z   {profile.z_min:g} to {profile.z_max:g}     ·     {len(profile.stations)} stations"
                )
            )
            note = "XYZ locates local z = 0. N points from entrance to exit. Delete removes this baffle from the trace."
        elif isinstance(obj, optical.Absorber):
            form.addWidget(section("BLACK STOP   /   mm"))
            field("outer", obj.plate.outer[0], "Outer radius (mm)")
            field("hole", obj.plate.hole[0], "Open radius (mm)")
            field("thick", obj.plate.thickness, "Thickness (mm)")
            note = "Absorbing material includes the rim. Use 0 mm thickness for an annular sheet."
        else:
            form.addWidget(section("MIRROR" if isinstance(obj, optical.Mirror) else "DETECTOR"))
            field("radius", obj.radius_mm, "Radius (mm)")
            if isinstance(obj, optical.Mirror):
                for key in ("front", "back"):
                    face = getattr(obj, key)
                    form.addWidget(section(key.upper() + "   /   INCIDENT FRACTIONS"))
                    field(key + "spec", face.specular, "Specular")
                    field(key + "diff", face.diffuse, "Lambertian")
                note = "N points out of the front face. Each side must sum to at most 1."
            else:
                field("pixels", obj.pixels, "Pixels per side")
                note = "N points toward the active side. The detector terminates a ray on either face. Back hits are absorbed."
        if isinstance(obj, optical.Absorber) and self.supports_profiles:
            self.design = button("Edit baffle…", self.baffleRequested.emit)
            self.design.setStyleSheet(
                "color:#0754b8;border-color:#94b2dc;background:#eff5fd;font-weight:bold"
            )
            form.addWidget(self.design)
        form.addWidget(self.derived)
        hint = label(note)
        hint.setWordWrap(True)
        form.addWidget(hint)
        form.addStretch()
        self.refresh()

    def edited(self):
        first = not self.pending
        self.pending = True
        if first:
            self.changed.emit()
        self.commit.setEnabled(True)
        self.discard.setEnabled(True)
        self.refresh()

    def refresh(self):
        try:
            value = self.value()
            obj = value.optic
            _, axes = optical_geometry(obj)
            self.axes.setText(
                "\n".join(
                    f"{key}  " + "  ".join(f"{x: .3f}" for x in col)
                    for key, col in zip("UVN", axes.T)
                )
            )
            detail = ""
            if isinstance(obj, optical.Laser):
                detail = f"Gaussian launch radius   {obj.radius_mm(0):.6g} mm"
            if isinstance(obj, optical.Mirror):
                detail = f"Absorption    front {obj.front.absorbed:.6g}   /   back {obj.back.absorbed:.6g}"
            self.derived.setStyleSheet("color:#006e65;font-weight:600")
            self.derived.setText(detail)
        except (ValueError, OverflowError) as exc:
            self.axes.setText("Check the edited values.")
            self.derived.setStyleSheet("color:#a44920")
            self.derived.setText(str(exc))

    def value(self):
        obj = self.part.optic

        def number(key, original):
            s = self.fields[key].text().strip()
            if s == self.initial[key]:
                return original
            x = float(s)
            if not math.isfinite(x):
                raise ValueError("Enter finite values.")
            return x

        xyz = obj.plate.center if isinstance(obj, optical.Absorber) else obj.frame.center_mm
        center = tuple(number(k, x) for k, x in zip("XYZ", xyz))
        original = angles_of(obj)
        angles = tuple(number(k, x) for k, x in zip(("Azimuth", "Elevation", "Roll"), original))
        if abs(angles[1]) > 90 and not self.part.profiled:
            raise ValueError("Elevation must be between −90° and +90°.")
        if self.part.profiled:
            p = replace(obj.plate, center=center, az=angles[0], el=angles[1], roll=angles[2])
            result = replace(obj, plate=p)
        elif isinstance(obj, optical.Absorber):
            base = obj.plate
            p = replace(
                base,
                center=center,
                az=angles[0],
                el=angles[1],
                roll=angles[2],
                outer=(number("outer", base.outer[0]),) * 2,
                hole=(number("hole", base.hole[0]),) * 2,
                thickness=number("thick", base.thickness),
            )
            result = replace(obj, plate=p)
        else:
            f = replace(obj.frame, center_mm=center) if angles == original else pose(center, angles)
            if isinstance(obj, optical.Laser):
                result = replace(
                    obj,
                    frame=f,
                    power_w=number("power", obj.power_w),
                    wavelength_nm=number("wave", obj.wavelength_nm),
                    waist_mm=number("waist", obj.waist_mm),
                    waist_position_mm=number("station", obj.waist_position_mm),
                    linear_reference_deg=number("pol", obj.linear_reference_deg),
                )
            elif isinstance(obj, optical.Mirror):

                def face(k):
                    old = getattr(obj, k)
                    return optical.Face(
                        number(k + "spec", old.specular), number(k + "diff", old.diffuse)
                    )

                result = replace(
                    obj,
                    frame=f,
                    radius_mm=number("radius", obj.radius_mm),
                    front=face("front"),
                    back=face("back"),
                )
            else:
                result = replace(
                    obj,
                    frame=f,
                    radius_mm=number("radius", obj.radius_mm),
                    pixels=int(self.fields["pixels"].text()),
                )
        return replace(self.part, name=self.fields["name"].text().strip(), optic=result)


class TraceOptions(QDialog):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.setWindowTitle("Trace settings")
        self.setMinimumWidth(365)
        form = QFormLayout(self)
        self.mode = combo(["Gaussian TEM₀₀", "Chief ray · point check"])
        self.mode.setCurrentIndex(int(settings.launch == "chief"))
        self.order = combo([f"{i}   ·   {2**i:,} launches" for i in range(1, 19)])
        self.order.setCurrentIndex(settings.order - 1)
        form.addRow("Launch", self.mode)
        form.addRow("Sobol order", self.order)
        self.fields = {}
        for name, title in (
            ("replicates", "Scrambles (1–64)"),
            ("seed", "Seed"),
            ("max_specular", "Reflection cap (0–16)"),
            ("examples_per_family", "Examples / family (0–8)"),
        ):
            editor = QLineEdit(str(getattr(settings, name)))
            self.fields[name] = editor
            form.addRow(title, editor)
        hint = label(
            "One diffuse generation per path. Use at least 8 independent scrambles to estimate sampling error. Captured examples do not affect power."
        )
        hint.setWordWrap(True)
        form.addRow(hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def accept(self):
        try:
            self.settings = optical.Settings(
                order=self.order.currentIndex() + 1,
                launch="chief" if self.mode.currentIndex() else "gaussian",
                **{k: int(e.text()) for k, e in self.fields.items()},
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Check trace settings", str(exc))
            return
        super().accept()


def folded_project():
    scene = experiment()
    items = {o.id: o for o in (scene.laser, *scene.surfaces)}
    return TraceProject(
        tuple(
            Part(name, items[key])
            for key, name in (
                ("L", "Laser"),
                ("M", "Fold mirror"),
                ("D1", "Science"),
                ("D2", "Stray"),
            )
        )
    )


class TraceWindow(QMainWindow):
    """One editable optical experiment. The prescribed bench stays a separate document."""

    def __init__(self):
        super().__init__()
        self.setStyleSheet(TRACE_STYLE)
        available = self.screen().availableGeometry()
        self.resize(min(1390, available.width() - 24), min(860, available.height() - 55))
        self.legacy = None
        self.jobs = Simulation(self)
        self.activity = Activity(self.jobs)
        self.jobs.completed.connect(self.completed)
        self.jobs.failed.connect(self.failed)
        self.activity.cancel.connect(self.cancel)
        self.activity.retry.connect(self.run)
        self.result = self.submitted = self.reference = None
        self.selection = self.filename = self.retry_job = None
        self.project = TraceProject()
        self.history = []
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(self.toolbar())
        layout.addWidget(self.activity)
        self.notice = label("")
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet("background:#fff1d7;color:#814312;padding:5px 13px")
        self.notice.hide()
        layout.addWidget(self.notice)
        self.body = QSplitter()
        self.body.setHandleWidth(1)
        self.body.setChildrenCollapsible(False)
        layout.addWidget(self.body, 1)
        self.body.addWidget(self.component_panel())
        self.middle = QSplitter(Qt.Orientation.Vertical)
        self.middle.setHandleWidth(2)
        self.middle.setChildrenCollapsible(False)
        self.body.addWidget(self.middle)
        self.upper = QSplitter()
        self.upper.setChildrenCollapsible(False)
        self.upper.setHandleWidth(1)
        self.middle.addWidget(self.upper)
        self.upper.addWidget(self.viewport_panel())
        self.baffle_action.setEnabled(getattr(self.view, "supports_profiles", False))
        self.upper.addWidget(self.properties_panel())
        self.results = TraceResults()
        self.middle.addWidget(self.results)
        self.results.detectorPicked.connect(self.pick_detector)
        self.results.pathPicked.connect(self.highlight)
        self.results.capture.connect(self.capture)
        self.results.export.connect(self.export)
        self.body.setSizes([218, 1170])
        self.body.setStretchFactor(1, 1)
        self.upper.setSizes([840, 316])
        self.upper.setStretchFactor(0, 1)
        self.middle.setStretchFactor(0, 1)
        self.middle.setSizes([560, 218])
        for key, fn in [
            ("Ctrl+N", self.blank),
            ("Ctrl+O", self.open),
            ("Ctrl+S", self.save),
            ("Ctrl+Z", self.revert),
            ("F5", self.run),
        ]:
            QShortcut(QKeySequence(key), self, activated=fn)
        self.statusBar().setSizeGripEnabled(False)
        self.reset(folded_project())

    def toolbar(self):
        brand = label("VanePlan", "title")
        brand.setStyleSheet("font-weight:750;color:#006e65;font-size:21px;padding-right:6px")
        modes = menu_button(
            "Optical trace",
            [
                ("Beam clearance", lambda: self.bench(1)),
                ("Prescribed diffuse transfer", lambda: self.bench(0)),
            ],
        )
        modes.setToolTip("Open a separate prescribed-source or clearance bench")
        filemenu = menu_button(
            "Project",
            [
                ("Blank project", self.blank),
                ("Folded mirror example", self.example),
                ("Open…", self.open),
                ("Save", self.save),
                ("Save as…", self.save_as),
            ],
        )
        self.undo = button("Undo", self.revert)
        self.title = label("", "title")
        self.title.setMinimumWidth(60)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.run_button = button("▶   Run && Trace", self.run, True)
        self.run_button.setToolTip("Trace the current experiment  ·  F5")
        bar = QHBoxLayout()
        bar.setContentsMargins(15, 10, 14, 10)
        bar.setSpacing(8)
        for obj in (
            brand,
            modes,
            filemenu,
            button("Save", self.save),
            self.undo,
            self.title,
            button("Trace settings", self.configure),
            self.run_button,
        ):
            bar.addWidget(obj, int(obj is self.title))
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return bar

    def component_panel(self):
        left = QWidget()
        left.setMinimumWidth(190)
        sidebar = QVBoxLayout(left)
        sidebar.setContentsMargins(11, 10, 11, 14)
        sidebar.setSpacing(9)
        self.add = menu_button(
            "+ Add",
            [
                (name, lambda checked=False, k=k: self.create(k))
                for k, name in (
                    (optical.Laser, "TEM₀₀ laser"),
                    (optical.Mirror, "Plane mirror"),
                    (optical.Detector, "Detector"),
                    (optical.Absorber, "Black circular stop"),
                )
            ],
            True,
        )
        self.baffle_action = self.add.menu().addAction("Design baffle…", self.new_baffle)
        sidebar.addLayout(row(label("Components", "title"), None, self.add))
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(12)
        self.tree.setMinimumHeight(100)
        self.tree.setIconSize(QSize(18, 18))
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.currentItemChanged.connect(self.tree_selected)
        sidebar.addWidget(self.tree, 1)
        self.copy = button("Duplicate", self.duplicate)
        self.remove = button("Delete", self.delete)
        sidebar.addLayout(row(self.copy, self.remove))
        sidebar.addWidget(section("MEASURE FROM SELECTION"))
        self.measure = QComboBox()
        self.measure.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.measure.setAccessibleName("Measure to component")
        self.measure.currentIndexChanged.connect(self.measurement)
        sidebar.addWidget(self.measure)
        self.reading = label("")
        self.reading.setWordWrap(True)
        self.reading.setMinimumHeight(36)
        sidebar.addWidget(self.reading)
        sidebar.addWidget(section("TRACE SETUP"))
        self.setup = label("")
        self.setup.setWordWrap(True)
        self.setup.setStyleSheet(
            "color:#284b62;font-size:12px;padding:7px;background:#edf4f7;border-radius:4px"
        )
        sidebar.addWidget(self.setup)
        return left

    def viewport_panel(self):
        vp = QWidget()
        viewport = QVBoxLayout(vp)
        viewport.setContentsMargins(0, 0, 0, 0)
        viewport.setSpacing(0)
        self.view = TraceView()
        self.view.selected.connect(self.select)
        self.guides = QCheckBox("Guides")
        self.guides.setToolTip(
            "Show construction axes and normals. All components still participate in the trace."
        )
        self.guides.setChecked(True)
        self.guides.toggled.connect(self.toggle_guides)
        self.view_mode = label("GEOMETRY", "section")
        tools = row(
            flat("3D", self.view.isometric),
            flat("Top", lambda: self.view.orient(-90, 90)),
            flat("Front", lambda: self.view.orient(-90, 0)),
            flat("Fit", self.fit),
            None,
            self.view_mode,
            self.guides,
        )
        tools.setContentsMargins(8, 4, 10, 4)
        viewport.addLayout(tools)
        viewport.addWidget(self.view, 1)
        self.caption = label("")
        self.caption.setMinimumHeight(45)
        self.caption.setWordWrap(True)
        self.caption.setStyleSheet(
            "background:#122c41;color:#dfedf7;padding:6px 12px;font-size:12px;"
        )
        viewport.addWidget(self.caption)
        return vp

    def properties_panel(self):
        right = QWidget()
        right.setMinimumWidth(288)
        panel = QVBoxLayout(right)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.setSpacing(0)
        self.side = QTabBar()
        self.side.addTab("Properties")
        self.side.addTab("Detector map")
        panel.addWidget(self.side)
        self.inspector = TraceInspector()
        self.inspector.supports_profiles = getattr(self.view, "supports_profiles", False)
        self.inspector.baffleRequested.connect(self.edit_baffle)
        self.inspector.discard.clicked.connect(self.revert)
        self.inspector.changed.connect(self.drafting)
        self.inspector.applyRequested.connect(self.apply)
        self.maps = MapPanel()
        self.maps.sensorPicked.connect(self.pick_detector)
        self.maps.pixelPicked.connect(self.pick_pixel)
        self.right = QStackedWidget()
        self.right.addWidget(self.inspector)
        self.right.addWidget(self.maps)
        self.side.currentChanged.connect(self.right.setCurrentIndex)
        panel.addWidget(self.right, 1)
        return right

    def bench(self, tab):
        if self.legacy is None or not self.legacy.isVisible():
            self.legacy = Window()
        self.legacy.tabs.setCurrentIndex(tab)
        self.legacy.show()
        self.legacy.raise_()
        self.legacy.activateWindow()

    def toggle_guides(self, on):
        self.view.guides = on
        self.view.update()

    def fit(self):
        self.view.orient(self.view.az, self.view.el)

    def warn(self, message):
        QMessageBox.warning(self, "Optical trace", str(message))

    def dirty(self):
        return self.inspector.pending or self.project != self.saved

    def abandon(self):
        return (
            not self.dirty()
            or QMessageBox.question(
                self,
                "Unsaved optical project",
                "Discard unsaved changes?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        )

    def closeEvent(self, event):
        if not self.abandon() or (
            self.legacy and self.legacy.isVisible() and not self.legacy.close()
        ):
            event.ignore()
            return
        self.jobs.shutdown()

    def reset(self, project, filename=None):
        self.history.clear()
        self.reference = None
        self.last_detector = None
        self.saved = self.project = project
        self.filename = filename
        self.view.isometric()
        self.refresh(project.parts[0].id if project.parts else None)

    def blank(self):
        if self.abandon():
            self.reset(TraceProject())

    def example(self):
        if self.abandon():
            self.reset(folded_project())

    def open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open optical project, scene or run", "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            project = TraceProject.read(data)
            if any(p.profiled for p in project.parts) and not getattr(
                self.view, "supports_profiles", False
            ):
                raise ValueError(
                    "This viewport cannot draw profile baffles. Open the file in the Optical trace desktop."
                )
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            OverflowError,
            IndexError,
        ) as exc:
            self.warn(f"Cannot open this file. {exc}\nThe current project is unchanged.")
            return
        if self.abandon():
            self.reset(project, Path(path) if "format" in data else None)
            if self.filename is None:
                self.statusBar().showMessage(
                    "Imported optical inputs only. Run & Trace to compute the measurements."
                )

    def write(self, path, data):
        stream = QSaveFile(str(path))
        payload = json.dumps(data, indent=2, allow_nan=False).encode()
        if (
            not stream.open(QIODevice.OpenModeFlag.WriteOnly)
            or stream.write(payload) != len(payload)
            or not stream.commit()
        ):
            self.warn(stream.errorString())
            return False
        return True

    def save(self):
        self.save_as(self.filename)

    def save_as(self, path=None):
        if not self.apply():
            return
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Save optical project",
                str(self.filename or "optical-project.json"),
                "JSON (*.json)",
            )
        if path and self.write(path, self.project.document()):
            self.filename = Path(path)
            self.saved = self.project
            self.update_title()

    def run_snapshot(self):
        # The science channel is a study choice. Keep the worker report itself unchanged.
        snapshot = dict(self.result)
        if self.project.overlap:
            snapshot["science_detector_id"] = self.project.science_detector_id
        return snapshot

    def export(self):
        if not self.result:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export exact trace report", "trace-result.json", "JSON (*.json)"
        )
        if path and self.result:
            report = self.run_snapshot()
            if self.reference:
                report["baseline"] = json.loads(self.reference)
            if self.overlap_comparison:
                report["spatial_overlap_comparison"] = self.overlap_comparison
            elif self.overlap_issue:
                report["spatial_overlap_issue"] = self.overlap_issue
            if self.write(path, report):
                self.statusBar().showMessage("Trace snapshot and complete result exported.")

    def update_title(self):
        title = (
            self.filename.stem
            if self.filename
            else ("Folded mirror" if self.saved == folded_project() else "Untitled")
        )
        text = title + ("  *" if self.dirty() else "")
        self.title.setText(text)
        self.setWindowTitle(f"{text}   /   VanePlan Optical trace")

    def refresh(self, uid):
        self.invalidate()
        self.selection = uid
        self.undo.setEnabled(bool(self.history))
        self.view.parts = self.project.parts
        s = self.project.settings
        mode = "Gaussian TEM₀₀" if s.launch == "gaussian" else "Chief ray · point check"
        count = "1 scramble" if s.replicates == 1 else f"{s.replicates} scrambles"
        self.setup.setText(
            f"{mode}\nOrder {s.order}  ·  {2**s.order:,} launches\n{count}  ·  Seed {s.seed}\nReflection cap   {s.max_specular}\nOne scatter generation"
        )
        self.items = {}
        with QSignalBlocker(self.tree):
            self.tree.clear()
            for cls, title in (
                (optical.Laser, "SOURCE"),
                (optical.Mirror, "MIRRORS"),
                (optical.Detector, "DETECTORS"),
                (optical.Absorber, "STOPS"),
            ):
                parts = [p for p in self.project.parts if isinstance(p.optic, cls)]
                if not parts:
                    continue
                parent = QTreeWidgetItem(self.tree, [f"{title}    {len(parts)}"])
                parent.setFlags(Qt.ItemFlag.ItemIsEnabled)
                parent.setForeground(0, QColor("#59728b"))
                f = parent.font(0)
                f.setPixelSize(10)
                f.setBold(True)
                parent.setFont(0, f)
                for part in parts:
                    item = QTreeWidgetItem(parent, [f"{part.id}   {part.name}"])
                    item.setData(0, Qt.ItemDataRole.UserRole, part.id)
                    item.setIcon(0, part_icon(cls))
                    item.setToolTip(0, item.text(0))
                    self.items[part.id] = item
                parent.setExpanded(True)
            self.add.menu().actions()[0].setEnabled(
                not any(isinstance(p.optic, optical.Laser) for p in self.project.parts)
            )
        self.select(uid, force=True)
        self.update_title()

    def tree_selected(self, item):
        if item and (uid := item.data(0, Qt.ItemDataRole.UserRole)):
            self.select(uid)

    def select(self, uid, force=False, paths=True):
        if not force and self.inspector.pending and not self.apply():
            with QSignalBlocker(self.tree):
                self.tree.setCurrentItem(self.items.get(self.selection))
            return
        part = self.project.part(uid)
        self.view.selection = self.selection = uid
        with QSignalBlocker(self.tree):
            self.tree.setCurrentItem(self.items.get(uid))
        self.inspector.load(part)
        self.copy.setEnabled(bool(part and not isinstance(part.optic, optical.Laser)))
        self.remove.setEnabled(bool(part))
        other = self.measure.currentData()
        with QSignalBlocker(self.measure):
            self.measure.clear()
            self.measure.addItem("Select a target…", None)
            for p in self.project.parts:
                if p.id != uid:
                    self.measure.addItem(f"{p.id}   {p.name}", p.id)
            self.measure.setCurrentIndex(max(0, self.measure.findData(other)))
        self.measurement()
        if self.result and uid in self.result["detectors"]:
            self.display_detector(uid, paths)
        else:
            self.side.setCurrentIndex(0)

    def measurement(self):
        a, b = self.project.part(self.selection), self.project.part(self.measure.currentData())
        self.view.measure = None
        if a and b:
            x, r = optical_geometry(a.optic)
            y, s = optical_geometry(b.optic)
            angle = math.degrees(math.acos(np.clip(r[:, 2] @ s[:, 2], -1, 1)))
            what = "Origins" if a.profiled or b.profiled else "Centers"
            self.reading.setText(f"{what}   {np.linalg.norm(y-x):.6g} mm\nNormals   {angle:.5g}°")
            self.view.measure = (a.optic, b.optic)
        else:
            self.reading.setText("Center distance and angle between normals")
        self.view.update()

    def remember(self):
        self.history = (self.history + [(self.project, self.selection)])[-60:]

    def commit(self, project, uid):
        if project != self.project:
            self.remember()
            self.project = project
        self.refresh(uid)

    def apply(self):
        if self.inspector.pending:
            try:
                part = self.inspector.value()
                parts = tuple(part if old.id == part.id else old for old in self.project.parts)
                project = replace(self.project, parts=parts)
            except (ValueError, OverflowError) as exc:
                self.warn(exc)
                return False
            # A tree click can commit the previous inspector. Keep the existing
            # tree items alive throughout that mouse event.
            if project != self.project:
                self.remember()
                self.project = project
                self.view.parts = parts
                item = self.items[part.id]
                item.setText(0, f"{part.id}   {part.name}")
                item.setToolTip(0, item.text(0))
            self.undo.setEnabled(bool(self.history))
            self.invalidate()
            self.select(part.id, force=True)
            self.update_title()
        return True

    def revert(self):
        if self.inspector.pending:
            self.inspector.load(self.project.part(self.selection))
            self.invalidate()
            self.undo.setEnabled(bool(self.history))
            self.update_title()
        elif self.history:
            self.project, uid = self.history.pop()
            self.refresh(uid)

    def new_baffle(self):
        if not self.apply():
            return
        index = 1
        while True:
            suffix = str(index) if index > 1 else ""
            uid = "B" + suffix
            name = ("Baffle " + suffix).strip()
            if not self.project.part(uid) and all(p.name != name for p in self.project.parts):
                break
            index += 1
        pose = next(o.plate for o in experiment(True).surfaces if isinstance(o, optical.Absorber))
        profile = AxisymmetricProfile.cylinder(pose.outer[0], pose.hole[0], 4.0)
        body = ProfileBaffle(pose.name, pose.center, profile, pose.az, pose.el, pose.roll)
        self.design_baffle(Part(name, optical.Absorber(uid, body), "cylinder"), creating=True)

    def edit_baffle(self):
        if self.apply():
            self.design_baffle(self.project.part(self.selection), creating=False)

    def design_baffle(self, part, *, creating):
        others = {p.name for p in self.project.parts if p.id != part.id}
        dialog = BaffleEditor(self, part, creating=creating, other_names=others)
        try:
            if not dialog.exec() or dialog.draft == part and not creating:
                return
            draft = dialog.draft
            parts = (
                self.project.parts + (draft,)
                if creating
                else tuple(draft if p.id == part.id else p for p in self.project.parts)
            )
            self.commit(replace(self.project, parts=parts), part.id)
            if creating:
                self.fit()
        finally:
            dialog.deleteLater()

    def create(self, kind, duplicate=None):
        if not self.apply():
            return
        defaults = {
            optical.Laser: ("L", "Laser"),
            optical.Mirror: ("M", "Mirror"),
            optical.Detector: ("D", "Detector"),
            optical.Absorber: ("B", "Black stop"),
        }
        prefix, name = defaults[kind]
        index = 1
        uid = prefix + "1" if kind == optical.Detector else prefix
        while self.project.part(uid):
            index += 1
            uid = f"{prefix}{index}"
        if duplicate:
            obj = replace(duplicate.optic, id=uid)
            name = duplicate.name + " copy"
        elif kind == optical.Laser:
            obj = optical.Laser(uid, pose((0, 0, 0), (0, 0, 0)))
        elif kind == optical.Mirror:
            obj = optical.Mirror(uid, pose((100, 0, 0), (180, 0, 0)), 15)
        elif kind == optical.Detector:
            obj = optical.Detector(uid, pose((100, 100, 0), (-90, 0, 0)), 10)
        else:
            obj = replace(
                next(o for o in experiment(True).surfaces if isinstance(o, optical.Absorber)),
                id=uid,
            )
        base = name[:72]
        name = base
        i = 1
        while any(p.name == name for p in self.project.parts):
            i += 1
            name = f"{base} {i}"
        part = Part(name, obj, duplicate.baffle_kind if duplicate else None)
        self.commit(replace(self.project, parts=self.project.parts + (part,)), uid)
        self.fit()

    def duplicate(self):
        if self.apply():
            p = self.project.part(self.selection)
            if p and not isinstance(p.optic, optical.Laser):
                self.create(type(p.optic), p)
                self.statusBar().showMessage(
                    "Duplicate at the same position. Move it before tracing."
                )

    def delete(self):
        region = self.project.overlap
        if region and self.selection in (region.detector_id, self.project.science_detector_id):
            self.warn(
                "Change or disable the footprint in the technical workstation "
                "before deleting a measurement detector."
            )
            return
        parts = tuple(p for p in self.project.parts if p.id != self.selection)
        self.commit(replace(self.project, parts=parts), parts[-1].id if parts else None)

    def configure(self):
        if not self.apply():
            return
        dialog = TraceOptions(self, self.project.settings)
        if dialog.exec() and dialog.settings != self.project.settings:
            self.commit(replace(self.project, settings=dialog.settings), self.selection)

    def invalidate(self):
        if self.jobs.current:
            self.jobs.cancel()
        self.activity.finish()
        self.result = self.submitted = self.retry_job = None
        self.overlap_comparison = None
        self.overlap_issue = ""
        self.results.run = self.results.baseline = None
        self.results.families = []
        self.results.hide()
        self.maps.data = None
        self.maps.map.load(None, 0, False)
        self.side.setCurrentIndex(0)
        self.side.setTabEnabled(1, False)
        self.notice.hide()
        self.run_button.setEnabled(True)
        self.highlight(None, "")
        self.statusBar().showMessage(
            (f"Baseline {self.reference_id} saved   ·   " if self.reference else "")
            + "Geometry only   ·   Run & Trace to calculate detector power."
        )

    def drafting(self):
        self.invalidate()
        self.undo.setEnabled(True)
        self.statusBar().showMessage("Properties pending. Apply changes to update geometry.")
        self.update_title()

    def run(self):
        if not self.apply() or self.jobs.current:
            return
        try:
            job = self.project.job()
        except ValueError as exc:
            self.warn(exc)
            return
        self.invalidate()
        self.submitted = job
        self.run_button.setEnabled(False)
        self.statusBar().showMessage(
            "Trace running   ·   Editing the experiment discards this run."
        )
        self.jobs.submit(job)

    def cancel(self):
        self.retry_job = self.submitted
        self.submitted = None
        self.jobs.cancel()
        self.activity.finish("Cancelled", "No partial results were applied.")
        self.run_button.setEnabled(True)
        self.statusBar().showMessage("Trace cancelled.")

    def failed(self, job, error):
        if job != self.submitted:
            return
        self.retry_job = job
        self.submitted = None
        self.activity.finish("Trace failed", error)
        self.run_button.setEnabled(True)
        self.statusBar().showMessage("Check the geometry and retry.")

    def completed(self, job, report):
        if job != self.submitted or self.inspector.pending or job != self.project.job():
            return
        if not job.matches(report):
            self.failed(job, "The solver returned mismatched inputs.")
            return
        self.submitted = None
        self.activity.finish()
        self.run_button.setEnabled(True)
        self.result = report
        baseline = self.matched_baseline()
        self.results.show_run(report, {p.id: p.name for p in self.project.parts}, baseline)
        if self.reference:
            self.results.pin.setText("Replace baseline")
        self.middle.setSizes([max(265, self.middle.height() - 211), 211])
        self.side.setTabEnabled(1, bool(report["detectors"]))
        if report["detectors"]:
            uid = job.overlap.detector_id if job.overlap else next(
                k
                for k in (self.selection, self.last_detector, self.results.uid)
                if k in report["detectors"]
            )
            self.select(uid, force=True, paths=False)
        else:
            self.results.render()
            self.highlight(None, "No detector selected.")
        self.update_trace_notice()
        self.statusBar().showMessage(
            f"Complete   ·   Scene {report['scene_sha256'][:9]}   ·   {self.activity.elapsed.text()}   ·   Physical power only. Zero sampled hits cannot establish extinction."
        )

    def update_trace_notice(self):
        notes = list(self.result["diagnostics"])
        if self.overlap_issue:
            notes.append("Comparison blocked. " + self.overlap_issue)
        if self.result["settings"]["replicates"] < 8:
            notes.append(
                "Use at least eight scrambles for uncertainty. SE is unavailable with one."
            )
        self.notice.setText("   ·   ".join(notes))
        self.notice.setVisible(bool(notes))

    def highlight(self, example, caption):
        self.view.path = example
        self.view.update()
        self.view_mode.setText("RECORDED PATH" if example else "GEOMETRY")
        self.caption.setText(
            caption
            or "Dashed axis = construction guide   ·   N = front normal\nDrag to orbit   /   Right-drag to pan   /   Scroll to zoom   /   Double-click to fit"
        )

    def pick_detector(self, uid):
        if not self.result or uid not in self.result["detectors"]:
            return
        self.select(uid)

    def display_detector(self, uid, paths):
        self.last_detector = uid
        self.results.uid = uid
        self.results.pixel = None
        self.maps.show_sensor(self.result, uid, None, self.results.names)
        self.side.setCurrentIndex(1)
        with QSignalBlocker(self.results.tabs):
            self.results.tabs.setCurrentIndex(1 if paths else 2 if self.reference else 0)
        self.results.render()
        if not paths:
            choices = [
                f
                for f in self.result["families"]
                if f["path"][-1]["event"] == "detect" and f["path"][-1]["component"] == uid
            ]
            if choices:
                self.results.highlight(max(choices, key=lambda f: f["power_w"]))
            else:
                self.highlight(None, "No sampled path reached this active face.")

    def pick_pixel(self, pixel):
        if self.result:
            self.results.pixel = pixel
            self.maps.map.pixel = pixel
            self.maps.map.update()
            self.maps.clear.setEnabled(pixel is not None)
            self.maps.describe(pixel)
            with QSignalBlocker(self.results.tabs):
                self.results.tabs.setCurrentIndex(1)
            self.results.render()

    def matched_baseline(self):
        """Gate every comparison view, including the whole-detector tables."""
        baseline = json.loads(self.reference) if self.reference else None
        self.overlap_comparison = None
        self.overlap_issue = ""
        if baseline and (self.project.overlap or "spatial_overlap" in baseline):
            if baseline.get("science_detector_id") != self.project.science_detector_id:
                self.overlap_issue = "Footprint mode or science detector changed."
                return None
            try:
                self.overlap_comparison = optical.compare_spatial_overlap(
                    baseline, self.result, science_detector_id=self.project.science_detector_id
                )
            except ValueError as exc:
                self.overlap_issue = str(exc)
                return None
        return baseline

    def capture(self):
        if self.result:
            self.reference = json.dumps(self.run_snapshot(), allow_nan=False)
            self.reference_id = self.result["scene_sha256"][:9]
            self.results.baseline = self.matched_baseline()
            self.update_trace_notice()
            self.results.pin.setText("Replace baseline")
            self.results.tabs.setCurrentIndex(2)
            self.results.render()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    if "--classic" in sys.argv:
        app.setStyleSheet(STYLE)
        win = TraceWindow()
        win.show()
    else:
        from technical_view.theme import font
        from technical_view.workbench import Workbench

        app.setFont(font())
        win = Workbench()
        win.showMaximized()
    if "--smoke-test" in sys.argv:
        app.processEvents()
        win.run()
        from PySide6.QtCore import QDeadlineTimer
        from PySide6.QtTest import QTest

        deadline = QDeadlineTimer(90000)
        while win.jobs.busy and not deadline.hasExpired():
            QTest.qWait(20)
        if not win.result or not win.result["detectors"]["D1"]["hits"]:
            error = win.activity.message.text()
            win.close()
            raise RuntimeError(f"No optical trace result. {error}")
        win.close()
        win = Window()
        win.show()
        win.scan()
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
    # Workbench imports TraceWindow from this same module in script launches.
    sys.modules.setdefault("bench_desktop", sys.modules[__name__])
    main()
