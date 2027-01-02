"""Orthographic instrument view. Drawing and numerical intersection stay separate."""

import math
from dataclasses import dataclass

import numpy as np
import optical_trace as optical
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QWidget

from bench import KINDS, Beam, Plate, frame, vector
from baffle_profile import ProfileBaffle

TEAL = "#51dfc7"
BLUE = "#7aaaff"
AMBER = "#ffbf66"
TRACE_MAIN = "#ff6666"
TRACE_SCATTER = "#50dd79"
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


def optical_geometry(obj):
    """World center and U, V, N columns for both optical frames and legacy Plates."""
    if isinstance(obj, optical.Absorber):
        return np.asarray(obj.plate.center), obj.plate.axes
    f = obj.frame
    return np.asarray(f.center_mm), np.column_stack((f.u, f.v, f.normal))


def optical_color(obj):
    return {
        optical.Laser: "#40e1bf",
        optical.Mirror: "#a4c5ff",
        optical.Detector: "#f4c572",
        optical.Absorber: "#a4b4c6",
    }[type(obj)]


class TraceView(View):
    """Orthographic scene with pickable geometry and a single recorded path overlay."""

    selected = Signal(str)
    supports_profiles = True

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 183)
        self.parts = ()
        self.path = None
        self.targets = []
        self.guides = True
        self.measure = None
        self.isometric()

    def isometric(self):
        self.orient(-73, 42)

    def mouseReleaseEvent(self, event):
        self.drag = None
        if not self.moved and event.button() == Qt.MouseButton.LeftButton:
            for uid, region in reversed(self.targets):
                if region.contains(event.position()):
                    self.selected.emit(uid)
                    return

    def paint(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0c1c2c"))
        w, h = self.width(), self.height()
        projection = frame(self.az, self.el)[:, :2] * [1, -1]
        objects = []
        points = []
        theta = np.linspace(0, 2 * np.pi, 81)
        for part in self.parts:
            obj = part.optic
            center, axes = optical_geometry(obj)
            if isinstance(obj, optical.Absorber):
                rims = BaffleDisplay.of(obj.plate).outer_rims(center, axes, theta)
            else:
                radius = obj.radius_mm(0) if isinstance(obj, optical.Laser) else obj.radius_mm
                ring = np.outer(np.cos(theta), axes[:, 0]) + np.outer(np.sin(theta), axes[:, 1])
                rims = [center + radius * ring]
            points.extend(np.vstack(rims))
            objects.append((part, center, axes, rims))
        if self.measure:
            points.extend(optical_geometry(o)[0] for o in self.measure)
        xyz = np.array(points or [[0, 0, 0], [100, 80, 40]])
        projected = xyz @ projection
        mid = (projected.max(axis=0) + projected.min(axis=0)) / 2
        span = np.ptp(projected, axis=0)
        scale = (
            min((w - 150) / max(30, span[0]), max(h - 125, h * 0.57) / max(30, span[1])) * self.zoom
        )
        origin = QPointF(w / 2, h / 2) + self.pan

        def xy(pt):
            return origin + QPointF(*((np.asarray(pt) @ projection - mid) * scale))

        def pen(color, width=1, style=Qt.PenStyle.SolidLine):
            p.setPen(QPen(QColor(color), width, style, Qt.PenCapStyle.RoundCap))

        def font(size=11, bold=False):
            f = QFont(p.font())
            f.setPixelSize(size)
            f.setBold(bold)
            p.setFont(f)

        def text(x, y, value, color=PALE, size=11, bold=False):
            font(size, bold)
            pen(color)
            p.drawText(QPointF(x, y), value)

        def arrow(a, b, color, width=1.5, position=1.0, dash=False):
            d = b - a
            length = math.hypot(d.x(), d.y())
            if length < 3:
                return
            pen(color, width, Qt.PenStyle.DashLine if dash else Qt.PenStyle.SolidLine)
            p.drawLine(a, b)
            u = d / length
            v = QPointF(-u.y(), u.x())
            tip = a + d * position
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            size = min(10 if width > 2 else 7, length * 0.5)
            p.drawPolygon(
                QPolygonF([tip, tip - u * size + v * size * 0.48, tip - u * size - v * size * 0.48])
            )
            p.setBrush(Qt.BrushStyle.NoBrush)

        # A construction grid in the world XY plane, kept separate from ray geometry.
        step = 10 ** math.floor(math.log10(65 / scale))
        if step * scale < 15:
            step *= 5
        elif step * scale < 28:
            step *= 2
        base = np.round(xyz.mean(axis=0) / step) * step
        base[2] = 0
        if abs(self.el) > 4:
            for i in range(-50, 51):
                pen("#213b50" if i % 5 == 0 else "#152e42", 0.8)
                for axis in (0, 1):
                    q = base.copy()
                    q[axis] += step * i
                    shift = np.zeros(3)
                    shift[1 - axis] = step * 60
                    p.drawLine(xy(q - shift), xy(q + shift))
        self.targets = []
        if not objects:
            text(w / 2 - 91, h / 2 - 6, "Empty optical bench", "#e9f4fc", 17, True)
            text(w / 2 - 128, h / 2 + 20, "Choose + Add to place your first component.", PALE, 12)
        labels = []
        occupied = []
        for part, center, axes, rims in objects:
            obj = part.optic
            c = xy(center)
            color = optical_color(obj)
            active = part.id == self.selection
            hit = QPainterPath()
            hit.addEllipse(c, 12, 12)
            if isinstance(obj, optical.Absorber):
                body = BaffleDisplay.of(obj.plate)
                # The pose origin need not be inside the body. Project the actual
                # axial span and anchor the caption to its visible midpoint.
                c = xy(center + axes[:, 2] * body.midpoint)
                hit = body.draw(
                    p,
                    c,
                    axes[:, 2] @ projection,
                    float(axes[:, 2] @ frame(self.az, self.el)[:, 2]),
                    scale,
                    active,
                )
            else:
                rim = rims[0]
                shape = QPainterPath()
                shape.addPolygon(QPolygonF([xy(q) for q in rim]))
                shape.closeSubpath()
                hit = hit.united(shape)
                pen(color, 2 if active else 1.4)
                fill = QColor(color)
                fill.setAlpha(100 if isinstance(obj, optical.Mirror) else 55)
                p.fillPath(shape, fill)
                p.drawPath(shape)
                if isinstance(obj, (optical.Detector, optical.Mirror)):
                    p.save()
                    p.setClipPath(shape)
                    pen("#8093b6d2" if isinstance(obj, optical.Mirror) else "#78f7c36e", 0.8)
                    radius = obj.radius_mm
                    count = min(obj.pixels, 16) if isinstance(obj, optical.Detector) else 9
                    for j in range(1, count):
                        for axis in range(2 if isinstance(obj, optical.Detector) else 1):
                            v = center + axes[:, axis] * radius * (2 * j / count - 1)
                            dv = radius * axes[:, 1 - axis]
                            p.drawLine(xy(v - dv), xy(v + dv))
                    p.restore()
            if isinstance(obj, optical.Laser):
                pen(color, 1.3)
                p.drawEllipse(c, 8, 8)
                if self.guides and not self.path:
                    # Only extend the source axis. No inferred reflections or connections.
                    reach = max([float((q - center) @ axes[:, 2]) for _, q, *_ in objects] + [25.0])
                    arrow(c, xy(center + axes[:, 2] * reach), "#b0bcca", 1.6, 0.67, True)
            if (
                not active
                and (self.guides or isinstance(obj, optical.Laser))
                and not (self.path and isinstance(obj, optical.Absorber))
            ):
                arrow(c, c + QPointF(*(axes[:, 2] @ projection)) * 32, color, 1.8)
            if active and self.guides:
                # A detector normal often coincides with the ray itself. Move the
                # selected frame into a separate key when inspecting a path.
                root = QPointF(63, 80) if self.path else xy(center)
                if self.path:
                    text(
                        14,
                        37,
                        p.fontMetrics().elidedText(part.id, Qt.TextElideMode.ElideRight, 70)
                        + "   /   local",
                        color,
                        11,
                        True,
                    )
                    occupied.append(QRectF(8, 24, 114, 106))
                for j, name in enumerate(("U", "V", "N")):
                    tip = root + QPointF(*(axes[:, j] @ projection)) * 45
                    if (tip - root).manhattanLength() > 12:
                        arrow(root, tip, "#edf7ff" if j < 2 else color, 1.5)
                        text(
                            tip.x() + 5, tip.y() + 3, name, "#edf7ff" if j < 2 else color, 10, True
                        )
                        occupied.append(QRectF(tip.x(), tip.y() - 10, 17, 18))
            if not isinstance(obj, optical.Absorber):
                pen(color, 1.5)
                p.setBrush(QColor("#0c1c2c"))
                p.drawEllipse(c, 3, 3)
                p.setBrush(Qt.BrushStyle.NoBrush)
            if active:
                pen("#e5f7ff", 1, Qt.PenStyle.DashLine)
                distance = max(
                    math.hypot((xy(q) - c).x(), (xy(q) - c).y()) for rim in rims for q in rim
                )
                rr = min(max(16, distance + 7), max(w, h))
                p.drawEllipse(c, rr, rr)
            boundary = hit.boundingRect().adjusted(-4, -4, 4, 4)
            occupied.append(boundary)
            labels.append((part, c, color, active, boundary))
            self.targets.append((part.id, hit))
        if self.measure:
            a, b = [xy(optical_geometry(o)[0]) for o in self.measure]
            pen("#f1f3fc", 1.3, Qt.PenStyle.DotLine)
            p.drawLine(a, b)
        if self.path:
            color = TRACE_MAIN
            steps = self.path["steps"]
            for prev, nxt in zip(steps, steps[1:]):
                if nxt["position_mm"] is None:
                    continue
                if prev["event"] == "lambertian":
                    color = TRACE_SCATTER
                a, b = (xy(x["position_mm"]) for x in (prev, nxt))
                for fraction in np.linspace(0, 1, 25):
                    q = a + (b - a) * float(fraction)
                    occupied.append(QRectF(q.x() - 4, q.y() - 4, 8, 8))
                pen("#64050e19", 7)
                p.drawLine(a, b)
                arrow(a, b, color, 2.8 if color == TRACE_MAIN else 1.9, 0.58)
                p.setBrush(QColor(color))
                pen("#0c1c2c", 1.3)
                p.drawEllipse(b, 4, 4)
                p.setBrush(Qt.BrushStyle.NoBrush)
        # Try label locations around the projected silhouette, protecting ray segments.
        for part, c, color, active, bounds in labels:
            if not self.rect().contains(c.toPoint()):
                continue
            font(11, True)
            title = p.fontMetrics().elidedText(
                f"{part.id}   {part.name}", Qt.TextElideMode.ElideRight, min(153, w // 3)
            )
            width = p.fontMetrics().horizontalAdvance(title) + 18
            side = 1 if c.y() > h / 2 else -1
            dy = max(48, bounds.height() / 2 + 21)
            dx = bounds.width() / 2 + width / 2 + 18
            choices = []
            for sy in (side, -side):
                for x, y in ((0, sy * dy), (sy * dx, 0), (sy * dx, sy * dy), (-sy * dx, sy * dy)):
                    r = QRectF(
                        max(6, min(w - width - 6, c.x() + x - width / 2)),
                        max(31, min(h - 47, c.y() + y - 12)),
                        width,
                        24,
                    )
                    choices.append(r)
            box = min(choices, key=lambda r: sum(r.intersects(o) for o in occupied))
            occupied.append(box)
            pen(color, 0.9)
            vector = box.center() - c
            p.drawLine(
                c + vector * min(0.65, 12 / max(1, math.hypot(vector.x(), vector.y()))),
                box.center(),
            )
            p.setBrush(QColor("#254960" if active else "#11283b"))
            pen(color, 1.5 if active else 0.8)
            p.drawRoundedRect(box, 4, 4)
            p.setBrush(Qt.BrushStyle.NoBrush)
            text(box.x() + 9, box.y() + 16, title, "#ffffff" if active else color, 11, True)
            target = QPainterPath()
            target.addRect(box)
            self.targets.append((part.id, target))
        text(14, 20, "ORTHOGRAPHIC   /   mm", "#a5bfd4", 10, True)
        if self.path and w >= 435:
            arrow(QPointF(w - 252, 16), QPointF(w - 228, 16), TRACE_MAIN, 2.8)
            text(w - 221, 20, "Unscattered", TRACE_MAIN, 11, True)
            if any(s["event"] == "lambertian" for s in self.path["steps"]):
                arrow(QPointF(w - 124, 16), QPointF(w - 100, 16), TRACE_SCATTER, 1.9)
                text(w - 93, 20, "Scattered", TRACE_SCATTER, 11, True)
        scale_width = step * scale
        pen(PALE)
        p.drawLine(QPointF(w - 20 - scale_width, h - 17), QPointF(w - 20, h - 17))
        for x in (w - 20, w - 20 - scale_width):
            p.drawLine(QPointF(x, h - 21), QPointF(x, h - 13))
        text(w - 20 - scale_width, h - 25, f"{step:g} mm", PALE, 10)
        root = QPointF(45, h - 41)
        for v, name, color in zip(projection, "XYZ", ("#ff958e", "#5cddbb", "#83b9ff")):
            tip = root + QPointF(*v) * 26
            arrow(root, tip, color)
            text(tip.x() + (-11 if name == "Z" else 3), tip.y() + 3, name, color, 10, True)


@dataclass(frozen=True)
class BaffleDisplay:
    """Display-only surface of revolution, retaining every local station in mm.

    A Plate sheet has a single station. A profile uses the exact station list
    including its axial offset. No fitting or analytical query uses this drawing.
    """

    outer: float
    stations: tuple[tuple[float, float], ...]

    @classmethod
    def of(cls, body):
        if isinstance(body, ProfileBaffle):
            return cls(body.profile.outer_radius, body.profile.stations)
        half = body.thickness / 2
        ends = (-half, half) if half else (0.0,)
        return cls(body.outer[0], tuple((z, body.hole[0]) for z in ends))

    @property
    def midpoint(self):
        return (self.stations[0][0] + self.stations[-1][0]) / 2

    @property
    def thickness(self):
        return self.stations[-1][0] - self.stations[0][0]

    def outer_rims(self, center, axes, theta):
        ring = self.outer * (
            np.outer(np.cos(theta), axes[:, 0]) + np.outer(np.sin(theta), axes[:, 1])
        )
        return [center + z * axes[:, 2] + ring for z in (self.stations[0][0], self.stations[-1][0])]

    def draw(self, p, center, axis, depth, scale, selected=False, hidden=False):
        """Project circular sections orthographically, back to front.

        Axis is projected +z, depth is its component toward the viewer. For
        each linear bore segment the two projected end disks delimit the
        through-opening. Paint exposed walls within the nearer aperture.
        """
        transform = (
            QTransform()
            .translate(center.x(), center.y())
            .rotateRadians(math.atan2(axis[1], axis[0]))
        )
        axial = scale * math.hypot(*axis)
        radius = self.outer * scale
        half = self.thickness * axial / 2
        if not self.thickness and abs(depth) * radius < 0.35:
            # A sheet seen edge-on has line extent only. Widen its pick
            # tolerance in screen pixels without drawing a fictitious wall.
            p.save()
            p.setTransform(transform, True)
            p.setPen(QPen(QColor("#9ac3fa" if selected else "#798a9b"), 1.4))
            p.drawLine(QPointF(0, -radius), QPointF(0, radius))
            p.restore()
            pick = QPainterPath()
            pick.addRect(QRectF(-3, -radius, 6, 2 * radius))
            return transform.map(pick)

        def disk(x, r):
            path = QPainterPath()
            path.addEllipse(QPointF(x, 0), r * abs(depth), r)
            return path

        face = disk(half if depth >= 0 else -half, radius)
        silhouette = face
        if half:
            barrel = QPainterPath()
            barrel.addRect(QRectF(-half, -radius, 2 * half, 2 * radius))
            silhouette = barrel.united(disk(-half, radius)).united(disk(half, radius))
        openings = [disk((z - self.midpoint) * axial, r * scale) for z, r in self.stations]
        if depth < 0:
            openings.reverse()
        aperture = openings[-1]
        through = aperture
        for other in reversed(openings[:-1]):
            through = through.intersected(other)
            if through.isEmpty():
                break

        def graphite(colors):
            gradient = QLinearGradient(0, -radius, 0, radius)
            for i, c in enumerate(colors):
                gradient.setColorAt(i / (len(colors) - 1), QColor(c))
            return gradient

        p.save()
        p.setTransform(transform, True)
        edge = QColor("#145dbd" if selected else "#333c47")
        if half:
            p.fillPath(
                silhouette.subtracted(face), graphite(["#69747e", "#d6dbe0", "#929da9", "#555f6a"])
            )
        p.fillPath(face.subtracted(aperture), graphite(["#a6afb9", "#838e99", "#66727e"]))
        p.fillPath(aperture.subtracted(through), graphite(["#272e37", "#505a64", "#929ca6"]))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if hidden and half:
            p.setPen(QPen(QColor("#cfd6dd"), 0.9, Qt.PenStyle.DashLine))
            for ring in openings[:-1]:
                p.drawPath(ring)
        p.setPen(QPen(QColor("#343b43"), 1))
        p.drawPath(face)
        p.setPen(QPen(QColor("#dde4eb"), 1))
        p.drawPath(aperture)
        if not through.isEmpty():
            p.setPen(QPen(QColor("#28323b"), 0.85))
            p.drawPath(through)
        p.setPen(QPen(edge, 2 if selected else 1.1))
        p.drawPath(silhouette)
        if selected:
            p.setPen(QPen(QColor("#94c3ff"), 1))
            p.drawPath(silhouette)
        p.restore()
        return transform.map(silhouette.subtracted(through))


# Baffle detail views share the same local geometry as the workbench projection.
GRAPHITE = "#343b43"
DIMENSION = "#254869"
FOCUS = "#0754b8"


class BafflePreview(QWidget):
    """Orthographic detail view in the baffle's own frame."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(204, 147)
        self.body = None
        self.tilt = 53
        self.start = None
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setToolTip(
            "Drag left or right to rotate the local view. Dashed curves mark hidden bore rims."
        )

    def orient(self, angle):
        self.tilt = angle
        self.update()

    def mousePressEvent(self, event):
        self.start = event.position().x(), self.tilt

    def mouseMoveEvent(self, event):
        if self.start:
            x, angle = self.start
            self.orient(min(180, max(0, angle + (event.position().x() - x) * 0.7)))

    def mouseReleaseEvent(self, event):
        self.start = None

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.fillRect(self.rect(), QColor("#fcfdfe"))
            if not self.body:
                return
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            b = self.body
            a = math.radians(self.tilt)
            depth = -math.cos(a)
            az = math.radians(-18)
            axis = np.array([math.cos(az), math.sin(az)]) * math.sin(a)
            extent = 2 * b.outer * np.sqrt(np.maximum(0, 1 - axis**2)) + b.thickness * np.abs(axis)
            scale = min(
                (self.width() - 28) / max(extent[0], 1e-20),
                (self.height() - 46) / max(extent[1], 1e-20),
            )
            center = QPointF(self.width() / 2, self.height() / 2 - 7)
            b.draw(p, center, axis, depth, scale, hidden=True)
            side = "Entrance" if self.tilt < 90 else "Exit" if self.tilt > 90 else "Edge"
            p.setPen(QColor(DIMENSION))
            p.drawText(
                QRectF(0, self.height() - 22, self.width(), 20),
                Qt.AlignmentFlag.AlignCenter,
                f"{side} view    ·    Drag to rotate",
            )
        finally:
            p.end()


class BaffleSection(QWidget):
    """Live meridional section. Axial expansion is labelled and optional."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(370, 320)
        self.body = None
        self.equal = False
        self.station = -1

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillRect(self.rect(), QColor("#fcfdfe"))
            if self.body:
                self.draw(p, self.body)
            else:
                p.setPen(QColor(GRAPHITE))
                p.drawText(
                    self.rect(),
                    Qt.AlignmentFlag.AlignCenter,
                    "Check the dimensions to view the section.",
                )
        finally:
            p.end()

    def draw(self, p, b):
        w, h = self.width(), self.height()
        mid = w / 2
        y0 = h / 2 + 7
        stations = b.stations
        z1, r1 = stations[0]
        z2, r2 = stations[-1]
        width = w - 190
        height = h - 202
        sy = height / (2 * b.outer)
        sx = width / b.thickness if b.thickness else sy
        if self.equal or not b.thickness:
            sx = sy = min(sx, sy)

        def x(z):
            return mid + ((z - z1) - b.thickness / 2) * sx

        lo, hi = x(z1), x(z2)
        top, bottom = y0 - b.outer * sy, y0 + b.outer * sy

        def line(ax, ay, bx, by, color="#8193a6", weight=1, style=Qt.PenStyle.SolidLine):
            p.setPen(QPen(QColor(color), weight, style))
            p.drawLine(QPointF(ax, ay), QPointF(bx, by))

        def text(cx, cy, value, color=DIMENSION, bold=False, size=12):
            f = QFont(p.font())
            f.setPixelSize(size)
            f.setBold(bold)
            p.setFont(f)
            p.setPen(QColor(color))
            length = p.fontMetrics().horizontalAdvance(value)
            p.drawText(QPointF(cx - length / 2, cy + 4), value)

        def arrow(px, py, dx, dy):
            c = QPointF(px, py)
            v = QPointF(dx, dy)
            n = QPointF(-dy, dx)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(DIMENSION))
            p.drawPolygon(QPolygonF([c, c - v * 7 + n * 2.5, c - v * 7 - n * 2.5]))
            p.setBrush(Qt.BrushStyle.NoBrush)

        for i in range(0, w, 22):
            line(i, 0, i, h, "#edf1f5", 0.65)
        for j in range(0, h, 22):
            line(0, j, w, j, "#edf1f5", 0.65)
        # Exterior radius, entrance/exit radii and axial limits are all read
        # from the real stations. Neither drawing scale feeds the form.
        for sign in (-1, 1):
            points = [QPointF(x(z), y0 + sign * r * sy) for z, r in stations]
            if b.thickness:
                points.extend(
                    [QPointF(hi, y0 + sign * b.outer * sy), QPointF(lo, y0 + sign * b.outer * sy)]
                )
                path = QPainterPath()
                path.addPolygon(QPolygonF(points))
                path.closeSubpath()
                p.fillPath(path, QColor("#e4e9ef"))
                p.save()
                p.setClipPath(path)
                for i in range(-h, w, 9):
                    line(i, 0, i + h, h, "#9da9b6", 0.75)
                p.restore()
                p.setPen(QPen(QColor(GRAPHITE), 1.6))
                p.drawPath(path)
            else:
                line(mid, y0 + sign * r1 * sy, mid, y0 + sign * b.outer * sy, GRAPHITE, 2)
            for i, pt in enumerate(points[: len(stations)]):
                if i == self.station or len(stations) < 20:
                    p.setPen(QPen(QColor(FOCUS), 1.4))
                    p.setBrush(QColor(FOCUS if i == self.station else "white"))
                    radius = 4 if i == self.station else 2.5
                    p.drawEllipse(pt, radius, radius)
                    p.setBrush(Qt.BrushStyle.NoBrush)
        line(12, y0, w - 16, y0, "#5b7186", 1, Qt.PenStyle.DashDotLine)
        arrow(w - 13, y0, 1, 0)
        text(w - 42, y0 + 16, "Axis  +z", DIMENSION, True)
        if z1 <= 0 <= z2 and b.thickness and lo + 4 < x(0) < hi - 4:
            line(x(0), top - 6, x(0), bottom + 6, "#6783a3", 0.85, Qt.PenStyle.DashLine)

        # Dimension the two mouths with leaders, keeping text outside the solid.
        for i, (px, rad, side) in enumerate(((lo, r1, -1), (hi, r2, 1))):
            yy = y0 - sy * rad
            tip = px + side * 25
            line(px, yy, tip, yy, FOCUS)
            line(tip, yy, tip + side * 10, yy - 14, FOCUS)
            text(px + side * 47, yy - 24, f"R {rad:.6g}", FOCUS, True)
            tx = mid + side * max(71, (hi - lo) / 2)
            text(tx, 19, "ENTRANCE" if i == 0 else "EXIT", GRAPHITE, True)
            text(tx, 38, f"z = {(z1,z2)[i]:.8g}", DIMENSION)
        rx = lo - 51
        line(lo - 4, bottom, rx - 6, bottom)
        line(rx, y0, rx, bottom, DIMENSION)
        arrow(rx, y0, 0, -1)
        arrow(rx, bottom, 0, 1)
        p.save()
        p.translate(rx - 12, (bottom + y0) / 2)
        p.rotate(-90)
        text(0, 0, f"Outer R {b.outer:.6g}", DIMENSION, True)
        p.restore()
        # Segment chain for standard profiles and short custom stations.
        span = hi - lo
        if b.thickness:
            for px in (lo, hi):
                line(px, top - 5, px, top - 33)
            line(lo, top - 28, hi, top - 28, DIMENSION)
            outside = span < 26
            for px, s in ((lo, -1), (hi, 1)):
                if outside:
                    line(px, top - 28, px + s * 14, top - 28, DIMENSION)
                arrow(px, top - 28, s if not outside else -s, 0)
        text(mid, top - 42, f"Thickness   {b.thickness:.6g} mm", DIMENSION, True)
        if len(stations) > 2 and len(stations) <= 6 and span > 155:
            for z, r in stations:
                line(x(z), bottom + 4, x(z), bottom + 26)
            line(lo, bottom + 20, hi, bottom + 20, DIMENSION)
            for (za, ra), (zb, rb) in zip(stations, stations[1:]):
                a, c = x(za), x(zb)
                if c - a > 18:
                    arrow(a, bottom + 20, -1, 0)
                    arrow(c, bottom + 20, 1, 0)
                label = f"{zb-za:.5g}"
                if c - a > len(label) * 7 + 5 or ra == rb and len(stations) <= 4:
                    text(
                        (a + c) / 2, bottom + 36, label, FOCUS if ra == rb else DIMENSION, ra == rb
                    )
        if 0 <= self.station < len(stations):
            z, r = stations[self.station]
            message = f"Station {self.station+1}     z {z:.7g}     R {r:.7g} mm"
        elif not b.thickness:
            message = "Sheet   ·   Coincident faces"
        else:
            message = f"Open bore     ·     Minimum R {min(r for z,r in stations):.6g} mm"
        text(mid, h - 34, message, GRAPHITE, True)
        text(
            mid,
            h - 14,
            "Equal scale" if sx == sy else f"Axial scale ×{sx/sy:.3g} relative to radial",
            DIMENSION,
            False,
            11,
        )
