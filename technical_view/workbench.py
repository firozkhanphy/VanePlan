"""Technical drawing workstation on the optical editor's document and worker."""

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from bench_desktop import TraceWindow
from bench_jobs import Part, TraceProject
from optical_trace import Absorber, Detector, Settings

from .example import drawing_bench
from .footprint import FootprintDialog, MapFootprint
from .icons import icon
from .readout import FootprintResults, Overview, sample_note
from .records import RayInspector, StopTrial, pixel_label, route
from .theme import UI, stylesheet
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
        self.activity.setStyleSheet(
            "#activity {background:%(toolbar)s; border-bottom:1px solid %(border)s}"
            "QLabel {background:transparent} QProgressBar {background:%(separator)s;border:0}"
            "QProgressBar::chunk {background:%(primaryAction)s}" % UI
        )
        self.upper.insertWidget(0, self.body.widget(0))
        for i in range(3):
            self.upper.setStretchFactor(i, int(i == 1))
        self.upper.setSizes([245, 960, 325])
        self.upper.setHandleWidth(3)
        self.middle.setHandleWidth(3)
        self.middle.setCollapsible(1, True)
        self.results.pathPicked.disconnect(self.highlight)
        self.results.pathPicked.connect(self.family_preview)
        self.results.table.cellClicked.connect(self.choose_row)
        self.results.table.cellActivated.connect(self.choose_row)
        self.overview = Overview()
        self.overview.pathPicked.connect(self.show_family)
        self.results.layout().addWidget(self.overview, 1)
        self.footprint = FootprintResults()
        self.results.layout().addWidget(self.footprint, 1)
        self.summary = self.results.tabs.addTab("Overview")
        self.results.tabs.currentChanged.connect(self.sync_tabs)
        self.side.setTabText(0, "Inspector")
        self.statusBar().addPermanentWidget(self.title)
        self.mount_note = QLabel()
        self.buttons["mounts"].toggled.connect(self.describe_mounts)
        self.describe_mounts(self.buttons["mounts"].isChecked())
        self.statusBar().addPermanentWidget(self.mount_note)
        self.resize(1580, 965)
        self.horizontal()

    def describe_mounts(self, enabled):
        self.mount_note.setText("  mm   ·   Illustrative mounts" if enabled else "  mm")

    def horizontal(self):
        if self.abandon():
            self.reset(drawing_project())
            self.view.fit(-65, 20)
            self.select("M1")

    def reset(self, project, filename=None):
        self.search.clear()
        self.view.hidden.clear()
        self.view.excluded = frozenset()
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
        bar.addSeparator()
        action("View", "Drawing view", lambda: self.view.fit(-65, 20), "iso")
        action("View", "Top", lambda: self.view.fit(-90, 90))
        action("View", "Front", lambda: self.view.fit(-90, 0))
        action("View", "Fit", self.view.fit, "fit")
        self.frame_selected = action(
            "View", "Frame selection", self.view.frame_selection, shortcut="Ctrl+F"
        )
        action("View", "Zoom in", lambda: self.zoom(1.2), "plus")
        action("View", "Zoom out", lambda: self.zoom(1 / 1.2), "minus")
        bar.addSeparator()
        for label, key, name in (
            ("Diameter", "dimensions", "measure"),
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
        settings = action("Trace", "Settings…", self.configure)
        bar.addAction(settings)
        self.footprint_action = action("Analysis", "Footprint…", self.edit_footprint)
        bar.addAction(self.footprint_action)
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
            # The toolbar owns cancellation. Keep the shared activity strip
            # for phase, elapsed time, failure details and retry only.
            self.activity.stop.hide()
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
        self.baffle_action.setIcon(icon("baffle"))
        self.menu["Experiment"].insertAction(
            self.menu["Experiment"].actions()[0], self.baffle_action
        )
        layout = panel.layout()
        layout.setContentsMargins(6, 5, 6, 6)
        layout.setSpacing(4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter objects…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        layout.insertWidget(1, self.search)
        self.tree.setRootIsDecorated(True)
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(False)
        self.tree.setHeaderLabels(["Object", "Trace"])
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(1, 56)
        self.tree.itemChanged.connect(self.inclusion)
        self.state_note = QLabel()
        self.state_note.setTextFormat(Qt.TextFormat.PlainText)
        self.state_note.setWordWrap(True)
        self.state_note.setStyleSheet("padding:4px;background:#fff2d6;color:#693800")
        layout.insertWidget(2, self.state_note)
        self.hide_selected = self.menu["View"].addAction(
            "Hide selected drawing only", self.toggle_visibility
        )
        self.menu["View"].addAction("Show all included objects", self.show_objects)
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

    def properties_panel(self):
        panel = super().properties_panel()
        self.overlay = MapFootprint(self.maps.map)
        self.edit_region = QPushButton("Set detector footprint…")
        self.edit_region.clicked.connect(self.edit_footprint)
        panel.layout().insertWidget(1, self.edit_region)
        self.sampling = QLabel()
        self.sampling.setWordWrap(True)
        self.maps.layout().insertWidget(1, self.sampling)
        return panel

    def edit_footprint(self):
        if not self.apply():
            return
        dialog = FootprintDialog(self, self.project)
        accepted = dialog.exec()
        dialog.deleteLater()
        if accepted and dialog.draft is not None and dialog.draft != self.project:
            region = dialog.draft.overlap
            self.commit(dialog.draft, region.detector_id if region else self.selection)
            self.statusBar().showMessage("Footprint changed. Run Trace (F5) to recalculate.")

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
        self.records = QPushButton("Ray data…")
        self.records.clicked.connect(self.open_records)
        line.addWidget(self.records)
        self.reset_path = QPushButton("All rays")
        self.reset_path.setToolTip("Show all retained examples (Ctrl+L)")
        self.reset_path.clicked.connect(self.all_paths)
        line.addWidget(self.reset_path)
        layout.addLayout(line)
        return panel

    def refresh(self, uid):
        self.view.excluded = getattr(self.project, "excluded", frozenset())
        super().refresh(uid)
        with QSignalBlocker(self.tree):
            for p in self.project.parts:
                item = self.items[p.id]
                name = type(p.optic).__name__.lower()
                item.setIcon(0, icon("baffle" if name == "absorber" else name))
                if isinstance(p.optic, Absorber):
                    item.setCheckState(
                        1,
                        (
                            Qt.CheckState.Unchecked
                            if p.id in self.view.excluded
                            else Qt.CheckState.Checked
                        ),
                    )
                    item.setToolTip(
                        1,
                        "Include this stop in the current trace. Changes clear results. Projects reopen with all stops included.",
                    )
                else:
                    item.setText(1, "On")
                item.setToolTip(0, item.text(0))
        self.describe_state()
        self.filter(self.search.text())
        self.run_button.setToolTip(self.setup.text())

    def select(self, uid, force=False, paths=True):
        super().select(uid, force, paths)
        region = self.project.overlap
        part = self.project.part(self.selection)
        self.edit_region.setVisible(bool(region or (part and isinstance(part.optic, Detector))))
        self.edit_region.setText(
            f"{region.detector_id}   ·   R {region.radius_mm:g} mm   ·   Edit footprint…"
            if region
            else "Set detector footprint…"
        )
        self.describe_state()
        for key, editor in self.inspector.fields.items():
            if key in ("X", "Y", "Z", "Azimuth", "Elevation", "Roll"):
                # Long right-aligned values must retain their leading sign.
                editor.setCursorPosition(0)
                editor.setToolTip(editor.text())
                editor.textChanged.connect(editor.setToolTip)
                if len(editor.text()) > 10:
                    editor.setStyleSheet("font-size:11px;padding:1px")
                    editor.setMinimumWidth(111)

    def describe_state(self):
        omitted = self.view.excluded
        hidden = self.view.hidden
        notes = []
        if omitted:
            notes.append("Excluded for this session · " + ", ".join(sorted(omitted)))
        if hidden:
            notes.append("Hidden but still traced · " + ", ".join(sorted(hidden)))
        self.state_note.setText("\n".join(notes))
        self.state_note.setVisible(bool(notes))
        self.hide_selected.setEnabled(self.selection is not None and self.selection not in omitted)
        self.frame_selected.setEnabled(
            self.hide_selected.isEnabled() and self.selection not in hidden
        )
        self.hide_selected.setText(
            "Show selected drawing" if self.selection in hidden else "Hide selected drawing only"
        )

    def toggle_visibility(self):
        key = self.selection
        if key and key not in self.view.excluded:
            self.view.set_visible(key, key in self.view.hidden)
            self.describe_state()

    def show_objects(self):
        self.view.hidden.clear()
        self.view.update()
        self.describe_state()

    def inclusion(self, item, column):
        uid = item.data(0, Qt.ItemDataRole.UserRole)
        if column != 1 or not uid or not isinstance(self.project.part(uid).optic, Absorber):
            return
        include = item.checkState(1) == Qt.CheckState.Checked
        if include == (uid not in self.view.excluded):
            return
        if not self.apply():
            with QSignalBlocker(self.tree):
                item.setCheckState(1, Qt.CheckState.Unchecked if include else Qt.CheckState.Checked)
            return
        # Do not destroy a tree item while Qt is dispatching its check event.
        self.remember()
        omitted = self.view.excluded.symmetric_difference([uid])
        project = self.project
        inputs = dict(
            parts=project.parts,
            settings=project.settings,
            overlap=project.overlap,
            science_detector_id=project.science_detector_id,
        )
        self.project = StopTrial(**inputs, excluded=omitted) if omitted else TraceProject(**inputs)
        self.view.excluded = omitted
        self.view.parts = self.project.parts
        self.invalidate()
        self.measurement()
        self.describe_state()
        self.undo.setEnabled(True)
        self.update_title()
        self.statusBar().showMessage(
            f"{uid} {'included in' if include else 'excluded from'} trace. Run Trace (F5) to recompute."
        )

    def save_as(self, path=None):
        if self.view.excluded:
            answer = QMessageBox.question(
                self,
                "Save complete bench?",
                "Exclusions apply to this session. Saving keeps every stop and reopening includes them all. Use Export run for the exact traced inputs. Save the complete project?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        super().save_as(path)

    def open_records(self):
        if self.result:
            dialog = RayInspector(self, self.result, self.view.path)
            if dialog.exec():
                self.inspect_example(dialog.record)

    def inspect_example(self, example):
        if self.results.pixel is not None:
            self.pick_pixel(None)
        target = example["steps"][-1]["component"]
        if target in self.result["detectors"]:
            self.select(target)
        self.highlight(
            example,
            route(example)
            + "\n"
            + f"Scramble {example['replicate']+1} · Launch {example['launch']}"
            + pixel_label(example),
        )

    def family_preview(self, example, caption):
        if not getattr(self, "_isolating", False):
            return
        if (
            self.results.pixel is not None
            and example
            and tuple(example.get("pixel_vu", ())) != tuple(self.results.pixel)
        ):
            self.highlight(
                None, "No retained example at this pixel. See In pixel for its contribution."
            )
        else:
            self.highlight(example, caption)

    def isolate(self, family):
        # The base results table also emits pathPicked during automatic row selection.
        self._isolating = True
        try:
            self.results.highlight(family)
        finally:
            self._isolating = False

    def choose_row(self, row, column):
        if (
            self.result
            and self.results.tabs.currentIndex() == 1
            and 0 <= row < len(self.results.families)
        ):
            self.isolate(self.results.families[row])

    def filter(self, text):
        for item in self.items.values():
            item.setHidden(text.casefold() not in item.text(0).casefold())

    def invalidate(self):
        super().invalidate()
        self.overlay.show_region(None)
        self.view.set_result(None)
        self.toggle.setEnabled(False)
        self.records.setEnabled(False)
        if hasattr(self, "overview"):
            self.overview.populate(None)
            self.footprint.clear()

    def toggle_results(self):
        if self.result:
            self.results.setVisible(not self.results.isVisible() or not self.results.height())
            if self.results.isVisible():
                self.middle.setSizes([max(300, self.middle.height() - 230), 230])

    def sync_tabs(self):
        active = self.results.tabs.currentIndex() == self.summary
        measuring = bool(
            self.result and self.project.overlap and self.results.tabs.currentIndex() == 2
        )
        self.overview.setVisible(active)
        self.footprint.setVisible(measuring)
        self.results.info.setVisible(not active and not measuring)
        self.results.table.setVisible(not active and not measuring)
        if active and self.result:
            self.overview.populate(self.result, self.results.baseline, self.results.uid)

    def display_detector(self, uid, paths):
        super().display_detector(uid, paths)
        region = self.project.overlap
        self.overlay.show_region(region if region and region.detector_id == uid else None)
        self.sampling.setText(sample_note(self.result["detectors"][uid]))
        self.sync_tabs()
        if paths:
            self.all_paths()
            self.caption.setText(
                f"{uid} · {self.result['detectors'][uid]['hits']:,} hits. Select a path row to isolate an example."
            )

    def pick_pixel(self, pixel):
        super().pick_pixel(pixel)
        self.sync_tabs()
        if self.result:
            self.all_paths()
            if pixel is not None:
                self.caption.setText(
                    "Pixel filter active. Select a row to inspect a matching example."
                )

    def show_family(self, family):
        uid = family["path"][-1]["component"]
        if self.results.uid != uid:
            self.select(uid)
        if self.results.pixel is not None:
            self.results.pixel = None
            self.maps.map.pixel = None
            self.maps.map.update()
            self.maps.clear.setEnabled(False)
            self.maps.describe(None)
        self.isolate(family)

    def all_paths(self):
        self.buttons["paths"].setChecked(True)
        if not self.result:
            return
        count = sum(len(f["examples"]) for f in self.result["families"])
        self.highlight(
            None,
            (
                f"{count} retained histories · Finite legs only · Width does not encode power"
                if count
                else "No retained histories."
            ),
            show_all=bool(count),
        )

    def highlight(self, example, caption, *, show_all=False):
        super().highlight(example, caption)
        self.view.suppress_paths = bool(self.result and not example and not show_all)
        if example:
            self.buttons["paths"].setChecked(True)
        if not caption:
            self.caption.setText(
                "Drag to orbit   ·   Shift + drag to pan   ·   Wheel to zoom   ·   F to fit"
            )
        if not example and self.result:
            self.view_mode.setText("EXAMPLES" if not self.view.suppress_paths else "NO EXAMPLE")
        self.caption.setToolTip(self.caption.text())
        self.reset_path.setEnabled(bool(example) or self.view.suppress_paths)
        self.all_action.setEnabled(self.reset_path.isEnabled())

    def show_footprint(self):
        self.footprint.populate(
            self.result,
            self.project.science_detector_id,
            self.overlap_comparison,
            self.overlap_issue,
        )
        self.results.tabs.setCurrentIndex(2)
        self.sync_tabs()

    def capture(self):
        super().capture()
        if self.result and self.project.overlap:
            self.show_footprint()

    def completed(self, job, report):
        old = self.selection
        super().completed(job, report)
        if self.result is not report:
            return
        self.view.set_result(report)
        self.toggle.setEnabled(True)
        if any(f["examples"] for f in report["families"]):
            self.records.setEnabled(True)
            self.all_paths()
        else:
            self.highlight(None, "No retained path samples. See results for detector totals.")
        self.results.tabs.setTabText(2, "Footprint" if job.overlap else "Compare")
        if job.overlap:
            self.show_footprint()
        else:
            if old and old not in report["detectors"]:
                self.select(old)
            if self.width() >= 1200 and report["detectors"]:
                self.results.tabs.setCurrentIndex(self.summary)
            else:
                self.sync_tabs()
        h = min(255, max(210, self.middle.height() - 500))
        self.middle.setSizes([self.middle.height() - h, h])
