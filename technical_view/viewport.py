"""Drop-in optical_trace viewport. Navigation never submits a trace."""

import math

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from bench import frame
from baffle_profile import ProfileBaffle
from optical_trace import Absorber, Laser, scene_from_snapshot

from .drawing import Camera, Draft
from .parts import axial_limits, body_pose, description, foot, illustrate, mount, pose, radius
from .theme import UI, VIEW, font


def segments(example):
    """Classify the outgoing leg by events up to and including its start."""
    scattered = False
    steps = example["steps"]
    for a, b in zip(steps, steps[1:]):
        scattered |= a["event"] == "lambertian"
        if a["position_mm"] is not None and b["position_mm"] is not None:
            yield np.array([a["position_mm"], b["position_mm"]]), scattered


def arrow(p, a, b, where, size):
    delta = b - a
    length = np.linalg.norm(delta)
    if length < 3 * size:
        return
    direction = delta / length
    cross = np.array([-direction[1], direction[0]])
    tip = a + where * delta
    back = tip - size * direction
    poly = QPolygonF(
        [
            QPointF(*q)
            for q in (
                tip,
                back + 0.38 * size * cross,
                back + 0.18 * size * direction,
                back - 0.38 * size * cross,
            )
        ]
    )
    p.save()
    p.setBrush(p.pen().color())
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPolygon(poly)
    p.restore()


class TechnicalView(QWidget):
    supports_profiles = True
    picked = Signal(str)
    cameraChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(310, 220)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Optical bench. Arrow keys orbit, F fits, plus and minus zoom.")
        self.setToolTip(
            "Drag to orbit · Shift + drag or right drag to pan · Wheel to zoom · Double-click to fit"
        )
        self.layers = dict(
            grid=True,
            mounts=True,
            labels=True,
            details=True,
            paths=True,
            normals=False,
            axes=True,
            dimensions=False,
        )
        self.scene = self.result = self.selection = self.path = self.measure = None
        self.suppress_paths = False
        self.names = {}
        self._parts = ()
        self.hidden = set()
        self.excluded = frozenset()
        self.objects = []
        self.pan = np.zeros(2)
        self.framed = None
        self.zoom = 1.0
        self.az, self.el = -65.0, 24.0
        self._drag = None
        self._draft = None
        self._legs = None
        self._key = None
        self._labels = {}
        self._avoid = []
        self._settle = QTimer(self, singleShot=True, interval=110)
        self._settle.timeout.connect(self.update)

    def set_scene(self, scene, *, fit=True, draft=()):
        objects = [scene.laser, *scene.surfaces] if scene else list(draft)
        self.scene = scene
        self.objects = objects
        self.hidden.intersection_update(o.id for o in self.objects)
        self.result = self.path = None
        self._legs = None
        if self.selection not in {o.id for o in self.objects}:
            self.selection = None
        if self.framed is not None and self.framed not in {o.id for o in self.objects}:
            self.fit()
        if self.objects:
            self.floor = min(foot(o, 0)[0][2] - 1.25 * radius(o) for o in self.objects)
        if fit:
            self.fit()
        self.invalidate()

    def set_result(self, result):
        if result is not None and (
            self.scene is None or scene_from_snapshot(result["scene"]) != self.scene
        ):
            raise ValueError("Trace belongs to a different bench.")
        self.result = result
        self._legs = None
        self.suppress_paths = False
        self.path = None
        self.invalidate()

    def select(self, key):
        self.selection = key
        self.update()

    @property
    def parts(self):
        return self._parts

    @parts.setter
    def parts(self, parts):
        from optical_trace import Scene

        parts = tuple(p for p in parts if p.id not in self.excluded)

        laser = next((p.optic for p in parts if isinstance(p.optic, Laser)), None)
        surfaces = tuple(p.optic for p in parts if not isinstance(p.optic, Laser))
        self.set_scene(Scene(laser, surfaces) if laser else None, fit=False, draft=surfaces)
        self.names = {p.id: p.name for p in parts}
        self._parts = parts

    def orient(self, az, el):
        self.fit(az, el)

    def isometric(self):
        self.fit(106, 23)

    def set_layer(self, key, visible):
        if key not in self.layers:
            raise KeyError(key)
        self.layers[key] = visible
        self.update()

    def set_visible(self, key, visible):
        (self.hidden.discard if visible else self.hidden.add)(key)
        if self.framed == key and not visible:
            self.fit()
        self.update()

    def invalidate(self):
        self._key = None
        self.update()

    def fit(self, az=None, el=None):
        if az is not None:
            self.az, self.el = az, el
        self.framed = None
        self.zoom = 1.0
        self.pan[:] = 0
        self.update()
        self.cameraChanged.emit()

    def frame_selection(self):
        if self.selection in self.hidden or self.selection in self.excluded:
            return
        self.framed = self.selection
        self.zoom = 1.0
        self.pan[:] = 0
        self._navigate()

    def camera(self):
        basis = frame(self.az, self.el)
        basis[:, 1] *= -1
        bounds = []
        for obj in self.objects:
            if self.framed and obj.id != self.framed:
                continue
            c, axes = body_pose(obj)
            r = radius(obj)
            bounds.extend(
                [c - r * basis[:, 0], c + r * basis[:, 0], c - r * basis[:, 1], c + r * basis[:, 1]]
            )
            if isinstance(obj, Laser):
                bounds.append(c - 4.9 * r * axes[:, 2])
            if isinstance(obj, Absorber):
                origin = pose(obj)[0]
                profile = isinstance(obj.plate, ProfileBaffle)
                dims = (r, r) if profile else obj.plate.outer
                if self.layers["normals"]:
                    bounds.append(origin)
                for z in axial_limits(obj):
                    end = origin + z * axes[:, 2]
                    for i in (0, 1):
                        extent = np.abs(axes[:, :2].T @ basis[:, i]) * dims
                        width = (
                            extent.sum()
                            if not profile and obj.plate.outline == "box"
                            else np.linalg.norm(extent)
                        )
                        bounds.extend([end - width * basis[:, i], end + width * basis[:, i]])
            if self.layers["mounts"] and not self.framed:
                _, base, width = foot(obj, self.floor)
                for v in basis[:, :2].T:
                    bounds.extend([base - width * v, base + width * v])
        if self.measure and not self.framed:
            bounds.extend(pose(o)[0] for o in self.measure)
        center = np.mean(bounds, axis=0)
        points = (np.array(bounds) - center) @ basis[:, :2]
        low, high = points.min(axis=0), points.max(axis=0)
        center += basis[:, :2] @ ((high + low) * 0.5)
        size = np.array([self.width(), self.height()])
        scale = np.min(size * [0.88, 0.69] / np.maximum(high - low, 1e-8))
        return Camera(center, basis, size * [0.495, 0.53] + self.pan, self.zoom * scale)

    def _render(self):
        w, h = self.width(), self.height()
        fast = self._settle.isActive()
        sampling = min(0.50 if fast else 2.0, math.sqrt(4200000 / (w * h)))
        key = (
            w,
            h,
            self.az,
            self.el,
            self.zoom,
            *self.pan,
            self.framed,
            self.layers["mounts"],
            self.layers["normals"],
            tuple(obj.id for obj in self.measure) if self.measure else (),
            self.selection,
            frozenset(self.hidden),
            sampling,
        )
        if key == self._key:
            return
        d = Draft(self.camera(), w, h, sampling)
        selected = 0
        for i, obj in enumerate(self.objects, 1):
            if obj.id in self.hidden:
                continue
            d.item = i
            if obj.id == self.selection:
                selected = i
            if self.layers["mounts"] and not fast:
                mount(d, obj, self.floor, True)
            sensor = self.result["detectors"].get(obj.id) if self.result else None
            illustrate(d, obj, self.layers["mounts"], sensor, fine=not fast)
        self._image = d.finish(selected)
        self._draft = d
        self._key = key

    def _grid(self, p, cam):
        p.save()
        # Stable world origin and spacing in decades of 1, 2, 5.
        unit = 10 ** math.floor(math.log10(42 / cam.scale))
        spacing = next(unit * k for k in (1, 2, 5, 10) if unit * k * cam.scale >= 28)
        n = cam.basis[:, 2]
        if abs(n[2]) < 0.045:
            p.restore()
            return
        center = cam.origin - cam.basis[:, :2] @ (self.pan / cam.scale)
        center += (self.floor - center[2]) / n[2] * n
        center = np.round(center / spacing) * spacing
        center[2] = self.floor
        span = int(math.hypot(self.width(), self.height()) / (spacing * cam.scale * abs(n[2]))) + 2
        # Project the four screen corners onto the floor to bound the useful
        # grid. A single batch per pen avoids hundreds of Qt state changes.
        corners = np.array(
            [[0, 0], [self.width(), 0], [0, self.height()], [self.width(), self.height()]]
        )
        world = cam.origin + ((corners - cam.offset) / cam.scale) @ cam.basis[:, :2].T
        world += ((self.floor - world[:, 2]) / n[2])[:, None] * n
        lo = np.floor(world.min(axis=0)[:2] / spacing)
        hi = np.ceil(world.max(axis=0)[:2] / spacing)
        lines = [[], []]
        for axis in (0, 1):
            ticks = np.arange(lo[axis], hi[axis] + 1)
            ends = np.empty((len(ticks), 2, 3))
            ends[:, :, axis] = ticks[:, None] * spacing
            ends[:, :, 1 - axis] = np.array([lo[1 - axis], hi[1 - axis]]) * spacing
            ends[:, :, 2] = self.floor
            for tick, (a, b) in zip(ticks, cam.project(ends)):
                lines[int(tick) % 5 == 0].append(QLineF(*a, *b))
        for group, width in zip(lines, (0.46, 0.85)):
            p.setPen(QPen(QColor(VIEW["grid"]), width))
            p.drawLines(group)
        # Faint mounting-hole pattern on the nonphysical construction plane.
        if self.layers["mounts"] and not self._settle.isActive():
            feet = np.array(
                [foot(o, self.floor)[1] for o in self.objects if o.id not in self.hidden]
            )
            if feet.size:
                start = np.maximum(feet.min(0)[:2] - 12, center[:2] - span * spacing)
                end = np.minimum(feet.max(0)[:2] + 12, center[:2] + span * spacing)
                pitch = max(10, spacing)
                gx, gy = np.meshgrid(
                    *(
                        np.arange(math.ceil(a / pitch), math.floor(b / pitch) + 1)
                        for a, b in zip(start, end)
                    )
                )
                coords = np.column_stack(
                    (gx.flatten() * pitch, gy.flatten() * pitch, np.full(gx.size, self.floor))
                )
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(70, 80, 85, 76))
                for x, y in cam.project(coords):
                    if 0 < x < self.width() and 0 < y < self.height():
                        p.drawEllipse(QPointF(x, y), 1.35, 0.8)
        p.restore()

    def _paths(self, p, d):
        if not self.layers["paths"] or not self.result or self.suppress_paths:
            return
        cam = d.camera
        # Always draw the actual incoming path to each displayed scatter point.
        # Overlapping shared segments from split rays are drawn once.
        focused = self.path is not None
        if self._legs is None or self._legs[0] is not self.path:
            records = (
                [self.path]
                if focused
                else (r for f in self.result["families"] for r in f["examples"])
            )
            groups = ({}, {})
            for record in records:
                for xyz, scattered in segments(record):
                    groups[scattered][xyz.tobytes()] = xyz
            self._legs = self.path, tuple(np.asarray(list(g.values())) for g in groups)
        fast = self._settle.isActive()
        for scattered, legs in enumerate(self._legs[1]):
            if not len(legs):
                continue
            ink = QColor(VIEW["scatteredPath" if scattered else "unscatteredPath"])
            ink.setAlpha(244 if focused else (148 if scattered else 108))
            stroke = (
                "unscattered"
                if not scattered
                else ("selectedScattered" if focused else "scattered")
            )
            width = VIEW[stroke + "StrokeLogicalPx"]
            p.setPen(QPen(ink, width if scattered or focused else 1.65))
            positions = cam.project(legs)
            depths = cam.depth(legs)
            if not fast and self.layers["labels"] and (focused or not scattered):
                self._avoid.append(np.linspace(positions[:, 0], positions[:, 1], 24).reshape(-1, 2))
            for i in range(0, len(legs), 24):
                self._visible_legs(
                    p, d, positions[i : i + 24], depths[i : i + 24], focused, scattered, fast
                )

    @staticmethod
    def _visible_legs(p, d, points, depths, focused, scattered, fast):
        """Depth-test a bounded batch of recorded finite segments in screen space."""
        a = points[:, 0]
        delta = points[:, 1] - a
        lengths = np.hypot(*delta.T)
        # Match the coarser navigation target. On settle use the original
        # sample density. Include both exact endpoints at either scale.
        count = min(8192, int(lengths.max() * (0.8 if fast else 1.6)) + 2)
        t = np.linspace(0, 1, count)
        x, y = (
            np.floor((a[:, i, None] + t * delta[:, i, None]) * d.sampling).astype(int)
            for i in (0, 1)
        )
        valid = (x >= 0) & (x < d.z.shape[1]) & (y >= 0) & (y < d.z.shape[0])
        z = depths[:, :1] + t * (depths[:, 1:] - depths[:, :1])
        valid[valid] = z[valid] >= d.z[y[valid], x[valid]] - 0.65 / d.camera.scale
        valid[lengths < 0.5] = False
        edges = np.diff(valid, axis=1, prepend=False, append=False)
        lines = []
        for (row, start), (_, stop) in np.argwhere(edges).reshape(-1, 2, 2):
            v, w = a[row] + delta[row] * t[start], a[row] + delta[row] * t[stop - 1]
            lines.append(QLineF(*v, *w))
            if (focused or not fast) and (stop - start - 1) * lengths[row] > 42 * (count - 1):
                arrow(p, v, w, 0.62, (9 if scattered else 11) if focused else 6)
        if lines:
            p.drawLines(lines)

    def _guides(self, p, cam, obj):
        c, axes = pose(obj)
        origin = cam.project(c)
        if self.layers["normals"] or (isinstance(obj, Laser) and not self.result):
            end = cam.project(c + 1.85 * radius(obj) * axes[:, 2])
            p.setPen(QPen(QColor(VIEW["outline"]), 1.15, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(*origin), QPointF(*end))
            arrow(p, origin, end, 1, 7)
            p.drawText(QPointF(*(end + [4, -3])), "N")
            if self.layers["normals"] and obj.id == self.selection:
                for vector, tag in zip(axes.T[:2], "UV"):
                    end = cam.project(c + 1.4 * radius(obj) * vector)
                    p.drawLine(QPointF(*origin), QPointF(*end))
                    arrow(p, origin, end, 1, 6)
                    p.drawText(QPointF(*(end + [4, -3])), tag)
        if self.layers["dimensions"] and self.selection == obj.id and not isinstance(obj, Laser):
            r = radius(obj)
            if isinstance(obj, Absorber):
                c, axes = body_pose(obj)
                origin = cam.project(c)
                if not isinstance(obj.plate, ProfileBaffle):
                    r = obj.plate.outer[0]
            a, b = cam.project([c - axes[:, 0] * r, c + axes[:, 0] * r])
            p.setPen(QPen(QColor(VIEW["outline"]), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(*a), QPointF(*b))
            arrow(p, a, b, 1, 7)
            arrow(p, b, a, 1, 7)
            text = f"U span  {2*r:g} mm"
            box = QRectF(0, 0, p.fontMetrics().horizontalAdvance(text) + 12, 21)
            box.moveCenter(QPointF(*(origin + [0, 15])))
            p.fillRect(box, QColor("white"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _annotate(self, p, cam):
        busy = [QRectF(0, 0, 96, 98), QRectF(0, self.height() - 30, self.width(), 30)]
        order = sorted(self.objects, key=lambda o: o.id != self.selection)
        for obj in order:
            if obj.id not in self.hidden:
                r = radius(obj) * cam.scale
                center, axes = body_pose(obj)
                span = np.zeros(2)
                if isinstance(obj, Absorber):
                    lo, hi = axial_limits(obj)
                    span = abs(axes[:, 2] @ cam.basis[:, :2]) * (hi - lo) * cam.scale / 2
                dx, dy = span + r
                busy.append(QRectF(*cam.project(center), 0, 0).adjusted(-dx, -dy, dx, dy))
                if self.layers["mounts"]:
                    _, base, size = foot(obj, self.floor)
                    self._avoid.append(np.linspace(cam.project(base), cam.project(center), 14))
                    ext = size * cam.scale
                    busy.append(
                        QRectF(*cam.project(base), 0, 0).adjusted(
                            -ext, -ext * 0.55, ext, ext * 0.55
                        )
                    )
        avoid = np.concatenate(self._avoid) if self._avoid else np.empty((0, 2))
        for obj in order:
            if obj.id in self.hidden:
                continue
            c, axes = body_pose(obj)
            r = radius(obj) * cam.scale
            if isinstance(obj, Laser) and self.layers["mounts"]:
                c -= radius(obj) * 2.5 * axes[:, 2]
            anchor = cam.project(c)
            if not self.rect().contains(QPointF(*anchor).toPoint()):
                continue
            title, rows = description(obj)
            title = self.names.get(obj.id, title)
            if (not self.layers["details"] or self.width() < 750) and self.selection != obj.id:
                rows = []
            p.setFont(font(12, True))
            title = p.fontMetrics().elidedText(
                f"{obj.id}    {title}", Qt.TextElideMode.ElideRight, 163
            )
            w = max(112, p.fontMetrics().horizontalAdvance(title) + 18)
            p.setFont(font(12))
            w = max([w] + [p.fontMetrics().horizontalAdvance(row) + 16 for row in rows])
            p.setFont(font(12, True))
            h = 23 + (17 * len(rows) + 5 if rows else 0)
            choices = []
            for side in (-1, 1):
                for dx in (0, -0.75, 0.75, -1.35, 1.35):
                    for dy in (1, 1.55, 0.55):
                        x = np.clip(anchor[0] + dx * w - w / 2, 7, self.width() - w - 7)
                        y = np.clip(
                            anchor[1] + side * (r + 32 * dy) - (h if side < 0 else 0),
                            6,
                            self.height() - h - 32,
                        )
                        box = QRectF(round(x), round(y), w, h)
                        if any(rect.intersects(box.adjusted(-4, -4, 4, 4)) for rect in busy):
                            continue
                        q = np.clip(anchor, [x, y], [x + w, y + h])
                        score = abs(dx) * 18 + abs(dy - 1) * 32 + 0.14 * np.linalg.norm(q - anchor)
                        if np.any(
                            (avoid[:, 0] > x - 4)
                            & (avoid[:, 0] < x + w + 4)
                            & (avoid[:, 1] > y - 4)
                            & (avoid[:, 1] < y + h + 4)
                        ):
                            score += 100
                        if side == 1:
                            score += 12
                        choices.append((score, box, q))
            if not choices:
                continue
            _, box, target = min(choices, key=lambda k: k[0])
            busy.append(box)
            self._labels[obj.id] = box
            pen = QColor(VIEW["selectionOutline" if obj.id == self.selection else "outline"])
            p.setPen(QPen(pen, 0.95))
            line = target - anchor
            # Intersect the leader with the projected face, even when foreshortened.
            direction = line / max(1, np.linalg.norm(line))
            normal = axes[:, 2] @ cam.basis
            angular = direction @ normal[:2]
            fraction = abs(normal[2]) / max(1e-12, math.hypot(angular, normal[2]))
            if isinstance(obj, Laser) and self.layers["mounts"]:
                fraction = 0.85
            start = anchor + 0.92 * r * fraction * direction
            if isinstance(obj, Absorber):
                # Anchor the leader on visible material even in a long or
                # edge-on bore. Never point at the empty centre of a ring.
                samples = np.linspace(anchor, target, max(2, int(np.linalg.norm(line) * 2)))
                d = self._draft
                x, y = np.floor(samples * d.sampling).astype(int).T
                seen = d.owner[y.clip(0, d.owner.shape[0] - 1), x.clip(0, d.owner.shape[1] - 1)]
                material = samples[seen == self.objects.index(obj) + 1]
                if len(material):
                    start = material[-1]
            p.drawLine(QPointF(*start), QPointF(*target))
            p.fillRect(box, QColor(255, 255, 255, 249))
            p.drawRect(box)
            p.drawText(box.topLeft() + QPointF(8, 16), title)
            p.setPen(QPen(QColor(VIEW["innerEdge"]), 0.6))
            if rows:
                p.drawLine(box.topLeft() + QPointF(0, 22), box.topRight() + QPointF(0, 22))
            p.setFont(font(12))
            p.setPen(QColor(UI["text"]))
            for j, row in enumerate(rows):
                p.drawText(box.topLeft() + QPointF(8, 38 + j * 17), row)

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            self.draw(p)
        finally:
            p.end()

    def draw(self, p):
        p.fillRect(self.rect(), QColor(VIEW["background"]))
        self._labels.clear()
        self._avoid.clear()
        if not self.objects:
            p.setPen(QColor(UI["secondaryText"]))
            p.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Use + Add to place your first component.",
            )
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self._render()
        d = self._draft
        cam = d.camera
        if self.layers["grid"]:
            self._grid(p, cam)
        if self.layers["mounts"] and not self._settle.isActive():
            for obj in self.objects:
                if obj.id in self.hidden:
                    continue
                _, base, r = foot(obj, self.floor)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(48, 50, 59, 22))
                p.drawEllipse(
                    QPointF(*(cam.project(base) + [3, 1])),
                    r * cam.scale * 1.4,
                    r * cam.scale * abs(cam.basis[2, 2]) * 1.15,
                )
        p.drawImage(self.rect(), self._image)
        p.setBrush(Qt.BrushStyle.NoBrush)
        self._paths(p, d)
        p.setFont(font(12))
        for obj in self.objects:
            if obj.id not in self.hidden:
                self._guides(p, cam, obj)
        if self.measure and not any(
            o.id in self.hidden or o.id in self.excluded for o in self.measure
        ):
            centers = np.array([pose(o)[0] for o in self.measure])
            a, b = cam.project(centers)
            p.setPen(QPen(QColor(VIEW["outline"]), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(*a), QPointF(*b))
            arrow(p, a, b, 1, 7)
            arrow(p, b, a, 1, 7)
            text = f"{np.linalg.norm(centers[0]-centers[1]):.6g} mm"
            box = QRectF(0, 0, p.fontMetrics().horizontalAdvance(text) + 12, 21)
            box.moveCenter(QPointF(*((a + b) * 0.5)))
            p.fillRect(box, QColor("white"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        if self.layers["axes"]:
            p.setFont(font(12, True))
            for axis, name in zip(cam.basis[:, :2], "XYZ"):
                a = np.array([48, 54])
                b = a + 33 * axis
                p.setPen(QPen(QColor(UI["selectionText"]), 1.35))
                p.drawLine(QPointF(*a), QPointF(*b))
                arrow(p, a, b, 1, 6)
                p.drawText(QPointF(*(a + 43 * axis + [-4, 4])), name)
        if self.layers["labels"] and not self._settle.isActive():
            self._annotate(p, cam)
        p.setFont(font(12))
        x, y = 12, self.height() - 15
        for label, role, width in (
            ("Unscattered", "unscatteredPath", 1.65),
            ("After scatter", "scatteredPath", 1.3),
            ("Guide", "constructionGuide", 1.0),
        ):
            p.setPen(
                QPen(
                    QColor(VIEW[role]),
                    width,
                    Qt.PenStyle.DashLine if role == "constructionGuide" else Qt.PenStyle.SolidLine,
                )
            )
            p.drawLine(x, y, x + 22, y)
            p.setPen(QColor(UI["text"]))
            p.drawText(x + 26, y + 4, label)
            x += p.fontMetrics().horizontalAdvance(label) + 40

    def mousePressEvent(self, event):
        self._drag = event.position().toPoint()
        self._moved = False
        self._panning = bool(
            event.button() != Qt.MouseButton.LeftButton
            or event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        )
        if self._panning:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return
        pos = event.position().toPoint()
        delta = pos - self._drag
        if not self._moved and delta.manhattanLength() < 3:
            return
        self._moved = True
        self._drag = pos
        if not self._panning:
            self.az -= delta.x() * 0.5
            self.el = min(90, max(-90, self.el + delta.y() * 0.5))
        else:
            self.pan += [delta.x(), delta.y()]
        self._navigate()

    def _navigate(self):
        self._settle.start()
        self.update()
        self.cameraChanged.emit()

    def mouseReleaseEvent(self, event):
        self._drag = None
        self.unsetCursor()
        if getattr(self, "_panning", False) or getattr(self, "_moved", False) or not self.objects:
            return
        pos = event.position()
        for key, rect in self._labels.items():
            if rect.contains(pos):
                self.picked.emit(key)
                return
        self._render()
        d = self._draft
        x, y = np.floor(np.array(pos.toTuple()) * d.sampling).astype(int)
        if 0 <= y < d.owner.shape[0] and 0 <= x < d.owner.shape[1]:
            i = d.owner[y, x]
            if i:
                self.picked.emit(self.objects[i - 1].id)

    def mouseDoubleClickEvent(self, event):
        self.fit()

    def wheelEvent(self, event):
        self.zoom = min(25, max(0.1, self.zoom * 1.16 ** (event.angleDelta().y() / 120)))
        self._navigate()

    def keyPressEvent(self, event):
        k = Qt.Key
        key = event.key()
        if key == k.Key_F:
            self.fit()
        elif key in (k.Key_Left, k.Key_Right, k.Key_Up, k.Key_Down):
            self.az += (key == k.Key_Right) * 5 - (key == k.Key_Left) * 5
            self.el = np.clip(self.el + (key == k.Key_Up) * 5 - (key == k.Key_Down) * 5, -90, 90)
        elif key in (k.Key_Plus, k.Key_Minus, k.Key_Equal):
            self.zoom = np.clip(self.zoom * (0.8 if key == k.Key_Minus else 1.25), 0.1, 25)
        else:
            return super().keyPressEvent(event)
        self._navigate()
