"""Orthographic instrument view. Drawing and numerical intersection stay separate."""

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from bench import KINDS, Beam, Plate, frame, vector

TEAL = "#51dfc7"
BLUE = "#7aaaff"
AMBER = "#ffbf66"
PINK = "#ff8099"
PALE = "#bbccda"


def loop(obj, shape, radii, z=0):
    if shape == "box":
        x, y = np.array([[-1, -1, 1, 1], [-1, 1, 1, -1]])
    else:
        phase = np.arange(80) * math.pi / 40
        x, y = np.cos(phase), np.sin(phase)
    return (
        np.array(obj.center)
        + np.array([x * radii[0], y * radii[1], np.full(len(x), z)]).T @ obj.axes.T
    )


class View(QWidget):
    picked = Signal(str, int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360, 250)
        self.scene = None
        self.selection = None
        self.result = None
        self.drag = None
        self.marker = []
        self.draw_rays = True
        self.draw_beams = True
        self.orient(-79, 30)
        self.setToolTip(
            "Drag to orbit   •   Right drag to pan   •   Scroll to zoom   •   Double-click to fit"
        )

    def orient(self, a, e):
        self.az = a
        self.el = e
        self.zoom = 1.0
        self.pan = QPointF()
        self.update()

    def mousePressEvent(self, event):
        self.drag = event.position()
        self.moved = False

    def mouseMoveEvent(self, event):
        if self.drag is None:
            return
        d = event.position() - self.drag
        self.drag = event.position()
        self.moved = True
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.az -= d.x() * 0.55
            self.el = min(90, max(-90, self.el + d.y() * 0.5))
        else:
            self.pan += d
        self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None
        if not self.moved and self.marker:
            d, key, i = min(
                ((pt - event.position()).manhattanLength(), key, i)
                for pt, key, i in self.marker
            )
            if d < 25:
                self.picked.emit(key, i)

    def mouseDoubleClickEvent(self, event):
        self.orient(self.az, self.el)

    def wheelEvent(self, event):
        self.zoom = min(
            40, max(0.15, self.zoom * 1.18 ** (event.angleDelta().y() / 120))
        )
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            self.paint(painter)
        finally:
            painter.end()

    def paint(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#102032"))
        if self.scene is None:
            return
        w, h = self.width(), self.height()
        projection = frame(self.az, self.el)[:, :2] * [1, -1]
        objects = [
            (kind, i, obj)
            for kind in KINDS
            for i, obj in enumerate(getattr(self.scene, kind))
            if obj.enabled
        ]
        self.marker = []
        points = []
        for _, _, o in objects:
            if isinstance(o, Beam):
                points.extend([o.start, o.end])
            elif isinstance(o, Plate):
                for sign in (-1, 1):
                    points.extend(loop(o, o.outline, o.outer, sign * o.thickness / 2))
            else:
                points.extend(loop(o, "ellipse", (o.radius,) * 2))
        if not points:
            points = [[0, 0, 0], [150, 70, 20]]
        xyz = np.asarray(points)
        mid = (xyz.max(axis=0) + xyz.min(axis=0)) / 2
        span = np.ptp(xyz, axis=0)
        extent = np.max(np.abs((xyz - mid) @ projection), axis=0) * 2
        scale = (
            min((w - 105) / max(10, extent[0]), (h - 135) / max(10, extent[1]))
            * self.zoom
        )
        origin = QPointF(w / 2, h / 2) + self.pan

        def xy(pt):
            return origin + QPointF(*((np.asarray(pt) - mid) @ projection * scale))

        def pen(color, width=1, style=Qt.PenStyle.SolidLine):
            p.setPen(QPen(QColor(color), width, style))

        def segment(a, b):
            p.drawLine(xy(a), xy(b))

        def text(x, y, label, color=PALE, size=11, bold=False):
            font = QFont("Segoe UI")
            font.setPixelSize(size)
            font.setBold(bold)
            p.setFont(font)
            pen(color)
            p.drawText(QPointF(x, y), label)

        # Keep the grid on a reference plane just below the scene.
        step = 10 ** math.floor(math.log10(52 / scale))
        if step * scale < 15:
            step *= 5
        elif step * scale < 30:
            step *= 2
        base = np.floor(mid / step) * step
        z = xyz[:, 2].min() - min(10, max(span) * 0.1)
        n = min(120, math.ceil(max(w, h) / (scale * step)) * 2)
        for i in range(-n, n + 1):
            pen("#22384c" if i % 5 == 0 else "#192e42")
            x, y = base[:2] + i * step
            segment((x, base[1] - n * step, z), (x, base[1] + n * step, z))
            segment((base[0] - n * step, y, z), (base[0] + n * step, y, z))
        if self.draw_rays and self.result:
            for pair in self.result["pairs"]:
                for start, stop, blocked in pair.get("rays", []):
                    pen("#60ffb955" if blocked else "#aaff879f", 1)
                    segment(start, stop)
                    if blocked:
                        p.setBrush(QColor(AMBER))
                        p.drawEllipse(xy(stop), 1.6, 1.6)
        tags = []
        for kind, i, o in objects:
            selected = self.selection == (kind, i)
            color = (
                TEAL
                if kind == "beams"
                else BLUE
                if kind == "plates"
                else AMBER
                if kind == "sources"
                else PINK
            )
            if isinstance(o, Beam):
                a, b = vector(o.start), vector(o.end)
                pos = xy((a + b) / 2)
                if self.draw_beams:
                    line = (b - a) / o.length
                    normal = np.cross(line, frame(self.az, self.el)[:, 2])
                    normal /= max(1e-10, np.linalg.norm(normal))
                    profile = [
                        xy(a + line * s + normal * sign * o.envelope(s))
                        for sign in (1, -1)
                        for s in np.linspace(0, o.length, 24)[::sign]
                    ]
                    pen("#6051dfc7", 0.75)
                    p.setBrush(QColor("#1e51dfc7"))
                    p.drawPolygon(QPolygonF(profile))
                pen(color, 2.4 if selected else 1.6)
                segment(a, b)
                p.setBrush(QColor(color))
                angle = math.atan2((xy(b) - xy(a)).y(), (xy(b) - xy(a)).x())
                head = xy(a * 0.3 + b * 0.7)
                p.drawPolygon(
                    QPolygonF(
                        [head]
                        + [
                            head - QPointF(math.cos(angle + t), math.sin(angle + t)) * 9
                            for t in (-0.43, 0.43)
                        ]
                    )
                )
                pos = xy(a * 0.8 + b * 0.2)
            else:
                pos = xy(o.center)
                if isinstance(o, Plate):
                    halves = [-o.thickness / 2, o.thickness / 2]
                    for t in halves:
                        path = QPainterPath()
                        path.addPolygon(
                            QPolygonF(
                                [xy(point) for point in loop(o, o.outline, o.outer, t)]
                            )
                        )
                        path.closeSubpath()
                        if o.opening != "solid":
                            path.addPolygon(
                                QPolygonF(
                                    [
                                        xy(point)
                                        for point in loop(o, o.opening, o.hole, t)
                                    ]
                                )
                            )
                            path.closeSubpath()
                        pen("#cae5ff" if selected else BLUE, 1.7 if selected else 1)
                        p.setBrush(QColor("#59669bff" if selected else "#4c5284d7"))
                        p.drawPath(path)
                    for shape, dim in [(o.outline, o.outer), (o.opening, o.hole)]:
                        if shape == "solid":
                            continue
                        for start, stop in zip(
                            *(
                                loop(o, shape, dim, t)[:: 1 if shape == "box" else 10]
                                for t in halves
                            )
                        ):
                            segment(start, stop)
                else:
                    pen(color, 2 if selected else 1.4)
                    fill = QColor(color)
                    fill.setAlpha(86)
                    p.setBrush(fill)
                    p.drawPolygon(
                        QPolygonF(
                            [xy(pt) for pt in loop(o, "ellipse", (o.radius, o.radius))]
                        )
                    )
                    segment(
                        o.center,
                        vector(o.center)
                        + o.axes[:, 2] * max(9 / scale, o.radius * 1.6),
                    )
                    p.drawEllipse(pos, 2.8, 2.8)
            self.marker.append((pos, kind, i))
            tags.append((pos, o.name, color, selected, isinstance(o, Beam)))
        occupied = []
        for pos, label, color, sel, beam in sorted(tags, key=lambda row: not row[3]):
            if not self.rect().contains(pos.toPoint()):
                continue
            label = label if len(label) <= 21 else label[:19] + "…"
            width = 14 + len(label) * 7.4
            x = min(w - width - 6, max(6, pos.x() - width / 2))
            for dy in (
                [-47, 31, -73, 57, -99, 83] if beam else [-72, 49, -98, 75, -46, 23]
            ):
                rect = QRectF(x, pos.y() + dy, width, 21)
                if (
                    rect.top() > 32
                    and rect.bottom() < h - 35
                    and all(not rect.intersects(q) for q in occupied)
                ):
                    break
            else:
                continue
            occupied.append(rect)
            pen(color, 0.9, Qt.PenStyle.DotLine)
            p.drawLine(pos, rect.center())
            pen(color if sel else "#385069")
            p.setBrush(QColor("#13273b"))
            p.drawRoundedRect(rect, 4, 4)
            text(x + 7, rect.top() + 14, label, color, 11, sel)
        text(14, 22, "ORTHOGRAPHIC    /    mm", PALE, 10, True)
        text(w - 154, 22, f"AZ  {self.az % 360:3.0f}°    EL  {self.el:+.0f}°", PALE)
        if not objects:
            text(w / 2 - 106, h / 2, "Add a component to start a bench", PALE, 13)
        for i, (name, col) in enumerate(zip("XYZ", [PINK, TEAL, BLUE])):
            end = QPointF(44, h - 42) + QPointF(*projection[i]) * 24
            pen(col, 1.5)
            p.drawLine(QPointF(44, h - 42), end)
            text(end.x() - 2, end.y() - 3, name, col, 10, True)
        x = w - step * scale - 22
        pen(PALE, 1.5)
        p.drawLine(QPointF(x, h - 19), QPointF(w - 22, h - 19))
        for dx in (x, w - 22):
            p.drawLine(QPointF(dx, h - 23), QPointF(dx, h - 15))
        text(x, h - 27, f"{step:g} mm")
