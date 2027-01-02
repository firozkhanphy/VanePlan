"""Detector-local footprint controls and rendering. Only the forward trace scores hits."""

from dataclasses import replace

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from optical_trace import Detector, SpatialOverlap

from .theme import UI, font


def footprint_rect(square, radius, region):
    """Map a physical circle onto the active disk's bounding square, with +V up."""
    scale = square.width() / (2 * radius)
    r = region.radius_mm * scale
    return QRectF(
        square.center().x() + region.u_mm * scale - r,
        square.center().y() - region.v_mm * scale - r,
        2 * r,
        2 * r,
    )


def draw_footprint(painter, square, radius, region):
    """Dashed request beyond the rim, solid amber over the active area only."""
    square = QRectF(square)
    disk = footprint_rect(square, radius, region)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#79899c"), 1))
    painter.drawEllipse(square)
    # Very different physical scales can exceed the rasterizer's coordinate range.
    # The editor fits both disks and the result always reports numerical coverage.
    if max(abs(v) for v in disk.getRect()) < 32000:
        painter.setPen(QPen(QColor("#a65b00"), 1.5, Qt.PenStyle.DashLine))
        painter.drawEllipse(disk)
        active = QPainterPath()
        active.addEllipse(square)
        painter.setClipPath(active, Qt.ClipOperation.IntersectClip)
        painter.setPen(QPen(QColor("#142333"), 4))
        painter.drawEllipse(disk)
        painter.setPen(QPen(QColor("#ffb838"), 2))
        painter.setBrush(QColor(255, 184, 56, 30))
        painter.drawEllipse(disk)
    painter.restore()


class MapFootprint(QWidget):
    """Transparent layer on the existing interactive map, sharing its exact square."""

    def __init__(self, sensor):
        super().__init__(sensor)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.sensor = sensor
        self.region = None
        self.setGeometry(sensor.rect())
        sensor.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(obj.rect())
        return False

    def show_region(self, region):
        self.region = region
        self.setVisible(region is not None)
        self.update()

    def paintEvent(self, event):
        if self.region and self.sensor.layer:
            with QPainter(self) as p:
                draw_footprint(p, self.sensor.square(), self.sensor.radius, self.region)


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(235, 235)
        self.radius = self.region = None

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor(UI["input"]))
            p.setPen(QColor(UI["secondaryText"]))
            if not self.radius:
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Select a receiver")
                return
            r = self.region
            extent = self.radius
            if r:
                extent = max(extent, max(abs(r.u_mm), abs(r.v_mm)) + r.radius_mm)
            origin = QRectF(self.rect()).center()
            radius = (self.width() / 2 - 26) * self.radius / extent
            square = QRectF(origin.x() - radius, origin.y() - radius, 2 * radius, 2 * radius)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(QColor("#173655"))
            p.drawEllipse(square)
            p.setPen(QPen(QColor("#8da5bb"), 1, Qt.PenStyle.DotLine))
            c = int(origin.x())
            p.drawLine(14, c, self.width() - 22, c)
            p.drawLine(c, 20, c, self.height() - 12)
            p.setPen(QColor(UI["text"]))
            p.setFont(font(12))
            p.drawText(c - 8, 15, "+V")
            p.drawText(self.width() - 20, c + 4, "+U")
            if r:
                draw_footprint(p, square, self.radius, r)


class FootprintDialog(QDialog):
    """Edit a private draft. Cancel leaves even an in-flight job intact."""

    def __init__(self, parent, project):
        super().__init__(parent)
        self.setWindowTitle("Spatial overlap  /  Detector footprint")
        self.project = project
        self.enabled = QCheckBox("Measure scattered power inside a circular footprint")
        self.enabled.setChecked(bool(project.overlap))
        self.receiver = QComboBox()
        self.science = QComboBox()
        self.detectors = {}
        for box in (self.receiver, self.science):
            box.setMinimumWidth(180)
            box.setMaximumWidth(300)
            box.addItem("Choose detector…", None)
            for part in project.parts:
                if isinstance(part.optic, Detector):
                    self.detectors[part.id] = part.optic
                    box.addItem(f"{part.id}   ·   {part.name}", part.id)
        region = project.overlap
        if region:
            self.receiver.setCurrentIndex(self.receiver.findData(region.detector_id))
            self.science.setCurrentIndex(self.science.findData(project.science_detector_id))
        self.u = QLineEdit(str(region.u_mm) if region else "0")
        self.v = QLineEdit(str(region.v_mm) if region else "0")
        self.radius = QLineEdit(str(region.radius_mm) if region else "")
        self.form = QWidget()
        form = QFormLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(9)
        for label, control in (
            ("Receiver", self.receiver),
            ("Center U (mm)", self.u),
            ("Center V (mm)", self.v),
            ("Radius (mm)", self.radius),
            ("Science", self.science),
        ):
            form.addRow(label, control)
        self.preview = Preview()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setMinimumHeight(36)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply.setText("Apply")
        self.apply.setProperty("action", True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(self.enabled)
        body = QHBoxLayout()
        body.setSpacing(18)
        body.addWidget(self.form, 1)
        body.addWidget(self.preview)
        layout.addLayout(body)
        layout.addWidget(
            QLabel(
                "Amber marks the measured area. Dashes extend beyond the active disk.\n"
                "Pixel filters and isolated rays only change the display."
            )
        )
        layout.addWidget(self.status)
        layout.addWidget(buttons)
        self.enabled.toggled.connect(self.validate)
        for box in (self.receiver, self.science):
            box.currentIndexChanged.connect(self.validate)
        for field in (self.u, self.v, self.radius):
            field.textChanged.connect(self.validate)
        self.validate()

    def validate(self):
        enabled = self.enabled.isChecked()
        self.form.setEnabled(enabled)
        detector = self.detectors.get(self.receiver.currentData()) if enabled else None
        self.preview.radius = detector.radius_mm if detector else None
        self.preview.region = None
        self.preview.update()
        self.draft = None
        try:
            science = self.science.currentData() if enabled else None
            if enabled:
                if detector is None:
                    raise ValueError("Choose a receiving detector.")
                try:
                    values = [float(f.text()) for f in (self.u, self.v, self.radius)]
                except ValueError:
                    raise ValueError("Enter U, V and a positive radius in millimetres.") from None
                self.preview.region = SpatialOverlap(detector.id, *values)
            self.draft = replace(
                self.project, overlap=self.preview.region, science_detector_id=science
            )
        except ValueError as error:
            self.status.setStyleSheet("color:" + UI["warningText"])
            self.status.setText(str(error))
        else:
            self.status.setStyleSheet("color:" + UI["secondaryText"])
            self.status.setText(
                f"Active radius {detector.radius_mm:g} mm. Science measures unscattered power.\n"
                "Changing the measurement requires a new trace."
                if detector
                else "Footprint disabled. Only whole-detector results will be shown."
            )
        self.apply.setEnabled(self.draft is not None)
