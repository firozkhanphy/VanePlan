"""Opt-in drawing workspace on the optical editor's document and worker."""

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from bench_desktop import TraceWindow
from bench_jobs import Part, TraceProject
from optical_trace import Settings

from .example import drawing_bench
from .icons import icon
from .readout import Overview
from .theme import stylesheet
from .viewport import TechnicalView


def drawing_project():
    s = drawing_bench()
    names = dict(
        L1="Laser (TEM₀₀)", M1="Mirror (finite)", D1="Science", D2="Stray", S1="Absorbing stop"
    )
    objects = {o.id: o for o in (s.laser, *s.surfaces)}
    return TraceProject(
        tuple(Part(name, objects[uid]) for uid, name in names.items()),
        Settings(15, 8, examples_per_family=8),
    )


class Workbench(TraceWindow):
    def __init__(self):
        super().__init__()
        self.setStyleSheet(stylesheet())
        self.upper.insertWidget(0, self.body.widget(0))
        for i in range(3):
            self.upper.setStretchFactor(i, int(i == 1))
        self.upper.setSizes([245, 960, 325])
        self.upper.setHandleWidth(3)
        self.middle.setHandleWidth(3)
        self.middle.setCollapsible(1, True)
        self.overview = Overview()
        self.overview.pathPicked.connect(self.show_family)
        self.results.layout().addWidget(self.overview, 1)
        self.summary = self.results.tabs.addTab("Overview")
        self.results.tabs.currentChanged.connect(self.sync_tabs)
        self.side.setTabText(0, "Inspector")
        self.statusBar().addPermanentWidget(self.title)
        self.statusBar().addPermanentWidget(QLabel("  mm   ·   Illustrative mounts"))
        self.resize(1580, 965)
        self.horizontal()

    def horizontal(self):
        if self.abandon():
            self.reset(drawing_project())
            self.view.fit(-65, 20)
            self.select("M1")

    def reset(self, project, filename=None):
        self.search.clear()
        self.view.hidden.clear()
        super().reset(project, filename)

    def update_title(self):
        super().update_title()
        if not self.filename and self.saved == drawing_project():
            self.title.setText("Horizontal bench" + (" *" if self.dirty() else ""))
        self.setWindowTitle(
            "VanePlan   —   Optical Simulation Workbench    /    " + self.title.text()
        )

    def toolbar(self):
        self.view = TechnicalView()
        self.view.picked.connect(self.select)
        self.title = QLabel()
        self.title.setMaximumWidth(185)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.menu = {
            s: self.menuBar().addMenu(s)
            for s in ("File", "Edit", "View", "Experiment", "Trace", "Analysis")
        }

        bar = QToolBar("Optical experiment")
        bar.setMovable(False)
        bar.setIconSize(QSize(18, 18))
        self.addToolBar(bar)
        self.buttons = {}

        def action(group, text, slot, name="", shortcut="", caption=False):
            a = QAction(text, self)
            if name:
                a.setIcon(icon(name))
                bar.addAction(a)
                if caption:
                    bar.widgetForAction(a).setToolButtonStyle(
                        Qt.ToolButtonStyle.ToolButtonTextBesideIcon
                    )
            if shortcut:
                a.setShortcut(shortcut)
            if slot:
                a.triggered.connect(lambda checked=False: slot())
            self.menu[group].addAction(a)
            return a

        action("File", "New", self.blank, "new", caption=True)
        action("File", "Open", self.open, "open", caption=True)
        action("File", "Save", self.save, "save", caption=True)
        action("File", "Save as…", lambda: self.save_as(), shortcut="Ctrl+Shift+S")
        bar.addSeparator()
        self.undo = action("Edit", "Undo", self.revert, "undo")
        action("Edit", "Trace settings…", self.configure)
        bar.addSeparator()
        action("View", "Drawing view", lambda: self.view.fit(-65, 20), "iso")
        action("View", "Top", lambda: self.view.fit(-90, 90))
        action("View", "Front", lambda: self.view.fit(-90, 0))
        action("View", "Fit", self.view.fit, "fit")
        action("View", "Zoom in", lambda: self.zoom(1.2), "plus")
        action("View", "Zoom out", lambda: self.zoom(1 / 1.2), "minus")
        bar.addSeparator()
        for label, key, name in (
            ("Measure", "dimensions", "measure"),
            ("Grid", "grid", "grid"),
            ("Axes", "axes", "axes"),
            ("Paths", "paths", "paths"),
            ("Mounts and housings", "mounts", ""),
            ("Annotations", "labels", ""),
            ("Component values", "details", ""),
            ("Surface normals", "normals", ""),
        ):
            a = action("View", label, None, name, caption=True)
            a.setCheckable(True)
            a.setChecked(self.view.layers[key])
            a.toggled.connect(lambda checked, k=key: self.view.set_layer(k, checked))
            self.buttons[key] = a
        bar.addSeparator()
        self.run_button = QPushButton(icon("play"), " Run Trace")
        self.run_button.setObjectName("run")
        self.run_button.clicked.connect(self.run)
        bar.addWidget(self.run_button)
        self.stop = QPushButton(icon("stop"), " Cancel")
        self.stop.clicked.connect(self.cancel)
        self.stop.setEnabled(False)
        bar.addWidget(self.stop)
        bar.addSeparator()
        settings = QPushButton("Settings…")
        settings.clicked.connect(self.configure)
        bar.addWidget(settings)
        action("Experiment", "Horizontal bench + stop", self.horizontal)
        action("Experiment", "Folded mirror", self.example)
        self.menu["Experiment"].addSeparator()
        action("Experiment", "Prescribed diffuse transfer", lambda: self.bench(0))
        action("Experiment", "Beam clearance", lambda: self.bench(1))
        self.start_action = action("Trace", "Run Trace   (F5)", self.run)
        stop = action("Trace", "Cancel", self.cancel, shortcut="Esc")
        stop.setEnabled(False)

        def changed():
            active = self.jobs.current is not None
            self.stop.setEnabled(active)
            stop.setEnabled(active)
            self.start_action.setEnabled(not active)

        self.jobs.changed.connect(changed)
        self.jobs.completed.connect(changed)
        self.jobs.failed.connect(changed)
        self.all_action = action(
            "Analysis", "Show all recorded examples", self.all_paths, shortcut="Ctrl+L"
        )
        self.toggle = action("Analysis", "Toggle results", self.toggle_results, shortcut="Ctrl+R")
        return QHBoxLayout()

    def zoom(self, k):
        self.view.zoom = min(25, max(0.1, self.view.zoom * k))
        self.view.update()

    def component_panel(self):
        panel = super().component_panel()
        layout = panel.layout()
        layout.setContentsMargins(6, 5, 6, 6)
        layout.setSpacing(4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter objects…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        layout.insertWidget(1, self.search)
        self.tree.setRootIsDecorated(True)
        self.tree.itemChanged.connect(self.visibility)
        # Keep trace parameters in Settings, allow switching the compact left dock.
        self.setup.hide()
        layout.itemAt(layout.indexOf(self.setup) - 1).widget().hide()
        label = QLabel("Layers")
        label.setProperty("bar", True)
        layout.addWidget(label)
        for key in ("mounts", "labels", "details", "normals"):
            a = self.buttons[key]
            box = QCheckBox(a.text())
            box.setChecked(a.isChecked())
            box.toggled.connect(a.setChecked)
            a.toggled.connect(box.setChecked)
            layout.addWidget(box)
        return panel

    def viewport_panel(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        layout.addWidget(self.view, 1)
        line = QHBoxLayout()
        self.view_mode = QLabel()
        self.view_mode.setMargin(6)
        line.addWidget(self.view_mode)
        self.caption = QLabel()
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        line.addWidget(self.caption, 1)
        self.reset_path = QPushButton("All paths")
        self.reset_path.clicked.connect(self.all_paths)
        line.addWidget(self.reset_path)
        layout.addLayout(line)
        return panel

    def refresh(self, uid):
        super().refresh(uid)
        with QSignalBlocker(self.tree):
            for p in self.project.parts:
                item = self.items[p.id]
                name = type(p.optic).__name__.lower()
                item.setIcon(0, icon("baffle" if name == "absorber" else name))
                item.setCheckState(
                    0,
                    Qt.CheckState.Unchecked if p.id in self.view.hidden else Qt.CheckState.Checked,
                )
                item.setToolTip(
                    0, item.text(0) + "   ·   Visibility only. Hidden parts still interact."
                )
        self.filter(self.search.text())
        self.run_button.setToolTip(self.setup.text())

    def select(self, uid, force=False, paths=True):
        super().select(uid, force, paths)
        for key, editor in self.inspector.fields.items():
            if key in ("X", "Y", "Z", "Azimuth", "Elevation", "Roll"):
                # Long right-aligned values must retain their leading sign.
                editor.setCursorPosition(0)
                editor.setToolTip(editor.text())
                editor.textChanged.connect(editor.setToolTip)
                if len(editor.text()) > 10:
                    editor.setStyleSheet("font-size:11px;padding:1px")
                    editor.setMinimumWidth(111)

    def visibility(self, item, col):
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if key:
            self.view.set_visible(key, item.checkState(0) == Qt.CheckState.Checked)

    def filter(self, text):
        for item in self.items.values():
            item.setHidden(text.casefold() not in item.text(0).casefold())

    def invalidate(self):
        super().invalidate()
        self.view.set_result(None)
        self.toggle.setEnabled(False)
        if hasattr(self, "overview"):
            self.overview.populate(None)

    def toggle_results(self):
        if self.result:
            self.results.setVisible(not self.results.isVisible() or not self.results.height())
            if self.results.isVisible():
                self.middle.setSizes([max(300, self.middle.height() - 230), 230])

    def sync_tabs(self):
        active = self.results.tabs.currentIndex() == self.summary
        self.overview.setVisible(active)
        self.results.info.setVisible(not active)
        self.results.table.setVisible(not active)
        if active and self.result:
            self.overview.populate(self.result, self.results.baseline, self.results.uid)

    def display_detector(self, uid, paths):
        super().display_detector(uid, paths)
        self.sync_tabs()

    def pick_pixel(self, pixel):
        super().pick_pixel(pixel)
        self.sync_tabs()

    def show_family(self, family):
        if self.results.pixel is not None:
            self.results.pixel = None
            self.maps.map.pixel = None
            self.maps.map.update()
            self.maps.clear.setEnabled(False)
            self.maps.describe(None)
        self.results.highlight(family)

    def all_paths(self):
        self.buttons["paths"].setChecked(True)
        self.highlight(
            None, "Stored examples   ·   Line width and count are illustrative.", show_all=True
        )

    def highlight(self, example, caption, *, show_all=False):
        super().highlight(example, caption)
        self.view.suppress_paths = bool(self.result and not example and not show_all)
        if example:
            self.buttons["paths"].setChecked(True)
        if not caption:
            self.caption.setText(
                "Drag to orbit   ·   Right drag to pan   ·   Wheel to zoom   ·   F to fit"
            )
        if not example and self.result:
            self.view_mode.setText("EXAMPLES" if not self.view.suppress_paths else "NO EXAMPLE")
        self.caption.setToolTip(self.caption.text())
        self.reset_path.setEnabled(bool(example) or self.view.suppress_paths)
        self.all_action.setEnabled(self.reset_path.isEnabled())

    def completed(self, job, report):
        old = self.selection
        super().completed(job, report)
        if self.result is not report:
            return
        self.view.set_result(report)
        self.toggle.setEnabled(True)
        if any(f["examples"] for f in report["families"]):
            self.all_paths()
        else:
            self.highlight(None, "No retained path samples. See results for detector totals.")
        if old and old not in report["detectors"]:
            self.select(old)
        if self.width() >= 1200 and report["detectors"]:
            self.results.tabs.setCurrentIndex(self.summary)
        else:
            self.sync_tabs()
        h = min(255, max(175, self.middle.height() - 500))
        self.middle.setSizes([self.middle.height() - h, h])
