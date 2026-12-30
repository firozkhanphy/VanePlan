"""One isolated calculation process per desktop window, owned by the Qt event loop."""

import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QWidget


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
        self.delay.start(0 if job.grid else 80)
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
        elif job.grid:
            stage = f"Computing  ·  {len(job.grid.angles)} angles  ·  {len(job.grid.scales)} scales"
        else:
            stage = "Computing clearance and receiver power"
        if self.queued and not job.grid:
            stage += "  ·  Sweep queued"
        self.message.setText(f"{stage}  ·  {2**job.order:,} samples per pair")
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
