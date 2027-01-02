"""Trace controls and a read-only inspector for retained, finite path examples."""

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from bench_jobs import TraceProject
from optical_trace import Absorber

from .readout import power


@dataclass(frozen=True)
class StopTrial(TraceProject):
    """Temporary trace mask. Keep full project edits separate from the actual worker input."""

    excluded: frozenset[str] = frozenset()

    def __post_init__(self):
        super().__post_init__()
        stops = {p.id for p in self.parts if isinstance(p.optic, Absorber)}
        object.__setattr__(self, "excluded", self.excluded.intersection(stops))

    def job(self):
        return TraceProject(
            tuple(p for p in self.parts if p.id not in self.excluded),
            self.settings,
            overlap=self.overlap,
            science_detector_id=self.science_detector_id,
        ).job()


def route(record):
    return " → ".join(f"{e['component'] or ''} {e['event']}".strip() for e in record["steps"])


def pixel_label(record):
    if "pixel_vu" not in record:
        return ""
    v, u = record["pixel_vu"]
    return f"   ·   U {u} V {v}"


def vector(x):
    return "   ".join(f"{v:.7g}" for v in x) if x is not None else "—"


class RayInspector(QDialog):
    """Only samples retained by the solver can be inspected."""

    def __init__(self, parent, report, current):
        super().__init__(parent)
        self.setWindowTitle("Recorded rays   /   " + report["scene_sha256"][:9])
        self.resize(990, 385)
        layout = QVBoxLayout(self)
        self.records = []
        self.pick = QComboBox()
        self.pick.setAccessibleName("Recorded example")
        index = 0
        for fam in report["families"]:
            for rec in fam["examples"]:
                if rec == current:
                    index = len(self.records)
                self.records.append((fam, rec))
                self.pick.addItem(
                    f"Scramble {rec['replicate']+1}   ·   launch {rec['launch']}   ·   {route(rec)}{pixel_label(rec)}"
                )
        self.pick.setCurrentIndex(index)
        layout.addWidget(self.pick)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.summary)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Object", "Event", "World XYZ (mm)", "Outgoing unit vector", "Branch power"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)
        self.report = report
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.note)
        self.inspect = QPushButton("Isolate this example")
        self.inspect.clicked.connect(self.accept)
        layout.addWidget(self.inspect)
        self.pick.currentIndexChanged.connect(self.render)
        self.render(index)

    def render(self, index):
        fam, rec = self.records[index]
        self.record = rec
        count = self.report["settings"]["replicates"]
        self.summary.setText(
            f"{len(fam['examples'])} retained from {fam['branches']:,} branches in this family   ·   Family mean {power(fam['power_w'])}   ·   Finite path {rec['path_length_mm']:.6g} mm"
        )
        steps = rec["steps"]
        self.table.setRowCount(len(steps))
        for i, e in enumerate(steps):
            for j, label in enumerate(
                [
                    e["component"] or "—",
                    e["event"],
                    vector(e["position_mm"]),
                    vector(e["outgoing"]),
                    power(e["weight_w"]),
                ]
            ):
                item = QTableWidgetItem(label)
                item.setToolTip(str(e["weight_w"]) + " W" if j == 4 else label)
                self.table.setItem(i, j, item)
        message = f"Branch power is for one scramble. The final branch contributes {power(steps[-1]['weight_w']/count)} to the mean over {count} scrambles. Launch IDs and pixel indices start at zero."
        if fam["scatter_order"]:
            message += "  Lambertian scatter uses a cosine-weighted hemisphere. The direction probability accounts for the cosine factor."
        if steps[-1]["event"] == "escape":
            message += "  Escaped rays have no final point. Only finite segments are drawn."
        self.note.setText(message)
        self.inspect.setEnabled(
            any(
                e["position_mm"] is not None and f["position_mm"] is not None
                for e, f in zip(steps, steps[1:])
            )
        )
