"""One isolated calculation process per desktop window, owned by the Qt event loop."""

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QWidget

import optical_trace as optical
from baffle_profile import ProfileBaffle
from bench import Plate


@dataclass(frozen=True)
class Grid:
    index: int
    angles: tuple[float, ...]
    scales: tuple[float, ...]
    axis: str
    compare: bool


@dataclass(frozen=True)
class Job:
    # Frozen bench objects may contain mutable lists. Capture the full serialized input.
    scene: str
    order: int
    seed: int = 17
    grid: Grid | None = None

    @property
    def title(self):
        return "Baffle sweep" if self.grid else "Bench analysis"


class Simulation(QObject):
    """Reuse one interpreter. A replacement waits for the discarded process to exit."""

    completed = Signal(object, object)
    failed = Signal(object, str)
    changed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.current = None
        self.number = 0
        self.started = 0.0
        self.sent = None
        self.ready = False
        self.stopping = False
        self.closed = False
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.advance)
        self.process = QProcess(self)
        python = Path(sys.executable)
        if python.name.lower() == "pythonw.exe":
            # Use standard streams even with the Windows GUI entry point.
            python = python.with_name("python.exe")
        self.process.setProgram(str(python))
        # Resolve the sibling entry point in both a source checkout and an installed wheel.
        self.process.setArguments(["-u", str(Path(__file__).with_name("bench_worker.py"))])
        self.process.started.connect(self.started_process)
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)

    @property
    def busy(self):
        return self.current is not None or self.stopping

    def started_process(self):
        if self.closed or self.stopping:
            self.process.kill()

    def submit(self, job):
        if self.closed or self.current == job:
            return
        if self.sent is not None:
            self.stop_process()
        self.current = job
        self.started = monotonic()
        self.number += 1
        # Coalesce rapid edits before starting an analysis. Explicit sweeps start immediately.
        self.delay.start(80 if isinstance(job, Job) and not job.grid else 0)
        self.changed.emit()

    def advance(self):
        if (
            self.closed
            or self.stopping
            or not self.current
            or self.delay.isActive()
            or self.sent is not None
        ):
            return
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self.process.start()
        elif self.ready:
            message = json.dumps(dict(number=self.number, **asdict(self.current)), allow_nan=False)
            self.sent = self.number
            self.process.write((message + "\n").encode())
        self.changed.emit()

    def read(self):
        while self.process.canReadLine():
            line = bytes(self.process.readLine())
            if self.stopping or self.closed:
                continue
            try:
                reply = json.loads(line)
            except ValueError:
                self.stop_process()
                self.fail("Invalid solver response")
                return
            if reply.get("ready"):
                self.ready = True
                self.advance()
            elif self.current and reply.get("number") == self.sent == self.number:
                self.sent = None
                if "error" in reply:
                    self.fail(reply["error"])
                else:
                    job, self.current = self.current, None
                    self.completed.emit(job, reply["result"])

    def fail(self, message):
        job, self.current = self.current, None
        self.delay.stop()
        if job is not None and not self.closed:
            self.failed.emit(job, message)

    def process_error(self, error):
        if self.closed:
            return
        if error == QProcess.ProcessError.FailedToStart:
            self.ready = self.stopping = False
            self.sent = None
            self.fail(self.process.errorString())
        elif not self.stopping and error in (
            QProcess.ProcessError.ReadError,
            QProcess.ProcessError.WriteError,
        ):
            self.stop_process()
            self.fail(self.process.errorString())

    def finished(self):
        self.ready = False
        self.sent = None
        expected, self.stopping = self.stopping, False
        self.process.readAllStandardOutput()  # Discard any partial reply after a kill.
        error = bytes(self.process.readAllStandardError()).decode(errors="replace").strip()
        if self.closed:
            return
        if expected:
            self.advance()
        else:
            self.fail(error.splitlines()[-1] if error else "Solver process exited unexpectedly")
        self.changed.emit()

    def stop_process(self):
        # The child has no shared mutable state or file output. Discard its entire run.
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.stopping = True
            self.process.kill()

    def cancel(self):
        self.delay.stop()
        self.current = None
        if self.sent is not None:
            self.stop_process()
        self.changed.emit()

    def shutdown(self):
        self.closed = True
        self.delay.stop()
        self.current = None
        self.stop_process()
        if self.stopping:
            self.process.waitForFinished(2000)


class Activity(QWidget):
    """Indeterminate while a kernel runs. No synthetic percent-complete estimate."""

    cancel = Signal()
    retry = Signal()

    def __init__(self, jobs):
        super().__init__()
        self.jobs = jobs
        self.queued = False
        self.setObjectName("activity")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("""
            #activity { background:#e4f2f1; border:1px solid #bfdfdb; border-radius:5px }
            QLabel { background:transparent; color:#16454b }
            QProgressBar { background:#c5dedc; border:0; border-radius:3px }
            QProgressBar::chunk { background:#08776e; border-radius:3px }
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 8, 6)
        layout.setSpacing(14)
        self.title = QLabel()
        self.title.setStyleSheet("font-weight:700")
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.elapsed = QLabel()
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedSize(135, 7)
        self.progress.setTextVisible(False)
        self.stop = QPushButton("Cancel")
        self.stop.clicked.connect(self.cancel)
        self.again = QPushButton("Retry")
        self.again.clicked.connect(self.retry)
        for widget in (
            self.title,
            self.message,
            self.progress,
            self.elapsed,
            self.stop,
            self.again,
        ):
            layout.addWidget(widget, int(widget == self.message))
        self.clock = QTimer(self)
        self.clock.setInterval(100)
        self.clock.timeout.connect(self.tick)
        jobs.changed.connect(self.sync)
        self.hide()

    def tick(self):
        self.elapsed.setText(f"{monotonic()-self.jobs.started:.1f} s")

    def sync(self):
        job = self.jobs.current
        if not job:
            return
        self.title.setText(job.title)
        if self.jobs.stopping:
            stage = "Stopping previous calculation"
        elif self.jobs.sent is None:
            stage = "Preparing solver"
        elif isinstance(job, TraceJob):
            stage = "Tracing physical paths"
        elif job.grid:
            stage = f"Computing  ·  {len(job.grid.angles)} angles  ·  {len(job.grid.scales)} scales"
        else:
            stage = "Computing clearance and receiver power"
        if isinstance(job, TraceJob):
            s = job.settings
            workload = f"{s.replicates} scrambles × {2**s.order:,} launches"
        else:
            if self.queued and not job.grid:
                stage += "  ·  Sweep queued"
            workload = f"{2**job.order:,} samples per pair"
        self.message.setText(f"{stage}  ·  {workload}")
        self.again.hide()
        self.stop.show()
        self.progress.show()
        self.tick()
        self.clock.start()
        self.show()

    def finish(self, title="", detail=""):
        self.clock.stop()
        self.tick()
        self.stop.hide()
        self.progress.hide()
        self.again.show()
        self.title.setText(title)
        self.message.setText(detail)
        self.setVisible(bool(title))


@dataclass(frozen=True)
class TraceJob:
    scene: str
    settings: optical.Settings
    overlap: optical.SpatialOverlap | None = None
    science_detector_id: str | None = None
    title = "Optical trace"

    def matches(self, report):
        if report["scene"] != json.loads(self.scene) or report["settings"] != asdict(
            self.settings
        ):
            return False
        if self.overlap is None:
            return "spatial_overlap" not in report
        measurement = report.get("spatial_overlap", {})
        return (
            measurement.get("schema") == optical.OVERLAP_SCHEMA
            and measurement.get("region") == self.overlap.to_dict()
            and self.science_detector_id in report["detectors"]
            and report.get("baffle_illumination_config") == asdict(optical.BaffleDiagnostics())
        )


@dataclass(frozen=True)
class Part:
    """The editable name never becomes a physics ID."""

    name: str
    optic: optical.Laser | optical.Mirror | optical.Detector | optical.Absorber
    # Optional UI hint only. Optical snapshots always carry the exact stations.
    baffle_kind: str | None = None

    @property
    def id(self):
        return self.optic.id

    @property
    def profiled(self):
        return isinstance(self.optic, optical.Absorber) and isinstance(
            self.optic.plate, ProfileBaffle
        )


PROJECT_FORMAT = "vaneplan.desktop-trace/1"


@dataclass(frozen=True)
class TraceProject:
    parts: tuple[Part, ...] = ()
    settings: optical.Settings = optical.Settings()
    overlap: optical.SpatialOverlap | None = field(default=None, kw_only=True)
    science_detector_id: str | None = field(default=None, kw_only=True)

    def __post_init__(self):
        if len({p.id for p in self.parts}) != len(self.parts):
            raise ValueError("Component IDs must be unique.")
        if len({p.name for p in self.parts}) != len(self.parts):
            raise ValueError("Give each component a different name.")
        if sum(isinstance(p.optic, optical.Laser) for p in self.parts) > 1:
            raise ValueError("Optical trace supports a single laser.")
        if self.overlap is not None or self.science_detector_id is not None:
            detectors = {p.id for p in self.parts if isinstance(p.optic, optical.Detector)}
            if (
                not isinstance(self.overlap, optical.SpatialOverlap)
                or self.overlap.detector_id not in detectors
            ):
                raise ValueError("Choose a receiving detector for the footprint.")
            if (
                not isinstance(self.science_detector_id, str)
                or self.science_detector_id not in detectors
            ):
                raise ValueError("Choose a science detector for unscattered throughput.")
        for part in self.parts:
            if not isinstance(part.name, str) or not part.name.strip() or len(part.name) > 80:
                raise ValueError("Use component names of 1 to 80 characters.")
            if part.baffle_kind is not None and (
                not part.profiled or not isinstance(part.baffle_kind, str)
            ):
                raise ValueError("Invalid profile editor label.")
            if isinstance(part.optic, optical.Absorber) and not part.profiled:
                plate = part.optic.plate
                if (
                    type(plate) is not Plate
                    or plate.outline != "ellipse"
                    or plate.outer[0] != plate.outer[1]
                    or plate.opening != "ellipse"
                    or plate.hole[0] != plate.hole[1]
                ):
                    raise ValueError(
                        "Only circular Plate stops with circular openings are editable."
                    )
                if abs(plate.el) > 90:
                    raise ValueError("Stop elevation must be between −90° and +90°.")

    def part(self, uid):
        return next((p for p in self.parts if p.id == uid), None)

    def inputs(self):
        laser = None
        surfaces = []
        for part in self.parts:
            obj = part.optic
            if isinstance(obj, optical.Laser):
                laser = asdict(obj)
            elif part.profiled:
                surfaces.append(
                    dict(kind="Absorber", id=obj.id, geometry="profile", baffle=obj.plate.to_dict())
                )
            else:
                surfaces.append(dict(kind=type(obj).__name__, **asdict(obj)))
        return dict(
            model=optical.MODEL, laser=laser, surfaces=sorted(surfaces, key=lambda d: d["id"])
        )

    def job(self):
        scene = self.inputs()
        if scene["laser"] is None:
            raise ValueError("Add a TEM₀₀ laser before tracing.")
        optical.scene_from_snapshot(scene)
        return TraceJob(
            json.dumps(scene, allow_nan=False),
            self.settings,
            self.overlap,
            self.science_detector_id,
        )

    def document(self):
        scene = self.inputs()
        doc = dict(
            format=PROJECT_FORMAT,
            settings=asdict(self.settings),
            components=[dict(id=p.id, name=p.name) for p in self.parts],
        )
        if self.overlap:
            doc.update(
                overlap=self.overlap.to_dict(), science_detector_id=self.science_detector_id
            )
        for entry, part in zip(doc["components"], self.parts):
            if part.baffle_kind:
                entry["baffle_kind"] = part.baffle_kind
        if scene["laser"] is None:
            doc["draft_surfaces"] = scene["surfaces"]
        else:
            doc["scene"] = scene
        return doc

    @classmethod
    def read(cls, data):
        """Read projects, snapshots and individual run reports. Never adopt external results."""
        if not isinstance(data, dict):
            raise ValueError("Expected a VanePlan JSON object.")
        if data.get("baffles"):
            raise ValueError(
                "This is a legacy bench with profile baffles. Use the bench CLI for this file. "
                "Optical trace accepts laser scenes with profile absorbers."
            )
        if "schema" in data or "design" in data:
            raise ValueError(
                "Use the Beam clearance or Prescribed diffuse transfer workspace to open legacy files. Optical trace requires an explicit laser."
            )
        if "format" in data and data["format"] != PROJECT_FORMAT:
            raise ValueError("Unsupported optical project version.")
        project = data.get("format") == PROJECT_FORMAT
        draft = project and "draft_surfaces" in data
        overlap = None
        if project:
            expected = {"format", "settings", "components", "draft_surfaces" if draft else "scene"}
            if "overlap" in data:
                expected.update(("overlap", "science_detector_id"))
                overlap = optical.SpatialOverlap.from_dict(data["overlap"])
            if set(data) != expected:
                raise ValueError("Unknown or missing project fields.")
        elif "spatial_overlap" in data:
            measurement = data["spatial_overlap"]
            if (
                not isinstance(measurement, dict)
                or measurement.get("schema") != optical.OVERLAP_SCHEMA
            ):
                raise ValueError("Unsupported spatial overlap report.")
            overlap = optical.SpatialOverlap.from_dict(measurement.get("region"))
            if "science_detector_id" not in data:
                raise ValueError(
                    "This report needs a science_detector_id. Open its scene to set up a new measurement."
                )
        if draft:
            # The public decoder requires one laser. A validation-only sentinel is
            # discarded immediately and never enters a project, job or saved file.
            surfaces = data["draft_surfaces"]
            uid = "_draft_"
            while any(o["id"] == uid for o in surfaces):
                uid += "_"
            sentinel = optical.Laser(uid, optical.Frame((0, 0, 0), (1, 0, 0), (0, 1, 0)))
            snapshot = dict(model=optical.MODEL, laser=asdict(sentinel), surfaces=surfaces)
        else:
            snapshot = data.get("scene", data)
        if (
            not isinstance(snapshot, dict)
            or snapshot.get("model") != optical.MODEL
            or data.get("model", optical.MODEL) != optical.MODEL
        ):
            raise ValueError(
                "Expected an optical project, a single optical trace report or a supported scene snapshot."
            )
        # Delegate the tagged Plate/profile union and validation to the public decoder.
        if not isinstance(snapshot.get("surfaces"), list):
            raise ValueError("Expected an array of optical surfaces.")
        scene = optical.scene_from_snapshot(snapshot)
        settings = (
            optical.Settings(**data["settings"])
            if project or "settings" in data
            else optical.Settings()
        )
        objects = {o.id: o for o in scene.surfaces}
        if not draft:
            objects = {scene.laser.id: scene.laser, **objects}
        if project:
            parts = tuple(
                Part(entry["name"], objects[entry["id"]], entry.get("baffle_kind"))
                for entry in data["components"]
            )
            if len(parts) != len(objects):
                raise ValueError("Project component list does not match the scene.")
        else:
            parts = tuple(Part(key, obj) for key, obj in objects.items())
        return cls(
            parts, settings, overlap=overlap, science_detector_id=data.get("science_detector_id")
        )
