"""Interactive baffle design and inspection of completed sweep and trace results."""

import math
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from baffle_profile import AxisymmetricProfile, ProfileBaffle
from bench import Plate, apply_candidate
from bench_view import BaffleDisplay, BafflePreview, BaffleSection, View

SHAPES = {"ellipse": "Ellipse", "circle": "Circle", "box": "Rectangle", "solid": "Solid"}
AXES = {"az": "Azimuth", "el": "Elevation", "roll": "Roll"}
VIOLATIONS = {
    "axis_contact": "Axis contact",
    "gaussian_violation": "Gaussian envelope violated",
    "alignment_violation": "Alignment allowance violated",
    "reserve_exceeded": "Reserve violated",
    "reserve_exceeded_alignment_unresolved": "Reserve violated · alignment unresolved",
    "envelope_violation": "Protected envelope violated",
}
TUBE_FAILED = "Tube reserve failed"
COLORS = {
    "Clear": "#00796e",
    "Violated": "#bb3b26",
    "Unresolved": "#a46100",
    TUBE_FAILED: "#963459",
}
BLUE = "#155fd0"
VIOLET = "#7655b9"
INK = "#162f48"
MUTED = "#53697e"
CENTER = Qt.AlignmentFlag.AlignCenter


def feasibility(row):
    """Legacy main supplies only a lower bound. A negative one cannot establish contact."""
    status = row.get("clearance_status")
    nominal = row.get("nominal_clearance_status")
    source = row.get("tube_reserve_status")
    if status in VIOLATIONS or nominal in VIOLATIONS:
        return "Violated"
    if status == "tube_reserve_failed" or source == "failed_reserve":
        return TUBE_FAILED
    if (
        row["clear"]
        and status in (None, "clear")
        and nominal in (None, "clear")
        and source in (None, "clear", "no_vanes")
    ):
        return "Clear"
    return "Unresolved"


def frontier(rows):
    """Indices of observed trade-offs on the full grid. Keep exact ties together."""
    eligible = [
        i
        for i, r in enumerate(rows)
        if feasibility(r) == "Clear"
        and r["remaining_mw"] > 0
        and r.get("clearance_converged", True)
    ]

    # At most 500 rows. Dominance requires at least one strict improvement.
    def dominates(a, b):
        return (
            a["margin_mm"] >= b["margin_mm"]
            and a["remaining_mw"] <= b["remaining_mw"]
            and (a["margin_mm"] > b["margin_mm"] or a["remaining_mw"] < b["remaining_mw"])
        )

    return {i for i in eligible if not any(dominates(rows[j], rows[i]) for j in eligible)}


def filtered(rows, shape, state, front_only, front):
    return [
        i
        for i, r in enumerate(rows)
        if (not shape or r["shape"] == shape)
        and (not state or feasibility(r) == state)
        and (not front_only or i in front)
    ]


def table_order(rows, column, descending=False):
    """Return solver indices. Stable ties and reset always use solver order."""
    ids = list(range(len(rows)))
    if column < 0:
        return ids
    key = (
        lambda r: SHAPES[r["shape"]],
        lambda r: r["degrees"],
        lambda r: r["scale"],
        lambda r: (r["half_u_mm"], r["half_v_mm"]),
        lambda r: r["margin_mm"],
        lambda r: r["remaining_mw"],
        lambda r: (feasibility(r), r.get("clearance_status") or ""),
    )[column]
    ids.sort(key=lambda i: key(rows[i]), reverse=descending)
    if column == 5:
        # A zero estimate supplies no evidence of extinction, in either direction.
        ids.sort(key=lambda i: rows[i]["remaining_mw"] == 0)
    return ids


def current_point(results, order, seed):
    """The committed scene uses the same receiver, sample order and scramble."""
    if not results or results.get("seed") != seed or results.get("samples_per_pair") != 2**order:
        return None
    pairs = results["pairs"]
    margin = results["min_margin_mm"]
    if len({r["receiver"] for r in pairs}) != 1 or margin is None:
        return None
    return margin, math.fsum(r["remaining_mw"] for r in pairs)


def unit(mw):
    for factor, name in ((0.001, "W"), (1, "mW"), (1e3, "µW"), (1e6, "nW"), (1e9, "pW")):
        if mw * factor >= 1:
            return factor, name
    return (1e12, "fW") if mw else (1, "mW")


def power_text(mw):
    factor, name = unit(mw)
    return f"{mw * factor:.5g} {name}" if mw else "No hits"


def comparison(mw, current):
    if current is None:
        return "Unavailable · no matched analysis"
    before = current[1]
    if not before or not mw:
        return "Unavailable · no hits in one or both designs"
    change = (mw - before) / before
    if abs(change) < 1e-12:
        return "Same sampled power as current"
    if abs(change) < 0.00005:
        return "Within 0.005% of current power"
    # Never round a nonzero estimate to a claim of complete suppression.
    if change <= -0.99995:
        return ">99.99% lower than current"
    direction = "lower" if change < 0 else "higher"
    return f"{abs(change):.2%} {direction} than current"


def marker(p, point, shape, state):
    """Geometry by silhouette, feasibility by fill and stroke as well as color."""
    color = QColor(COLORS[state])
    p.setPen(QPen(color, 1.65))
    p.setBrush(color if state == "Clear" else QColor("white"))
    x, y = point.x(), point.y()
    if shape == "ellipse":
        p.drawEllipse(point, 6, 3)
    elif shape == "circle":
        p.drawEllipse(point, 4.5, 4.5)
    else:
        p.drawRect(QRectF(x - 4.5, y - 4.5, 9, 9))
    if state == "Violated":
        for dy in (-4, 4):
            p.drawLine(QPointF(x - 4, y - dy), QPointF(x + 4, y + dy))
    elif state == TUBE_FAILED:
        p.drawLine(QPointF(x - 5, y + 5), QPointF(x + 5, y - 5))
    elif shape == "solid":
        p.setPen(QPen(QColor("white") if state == "Clear" else color, 1.5))
        p.drawLine(QPointF(x - 3, y), QPointF(x + 3, y))


def ring(p, point, color, radius):
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(color), 2))
    p.drawEllipse(point, radius, radius)


def ticks(lo, hi, count):
    """Choose legible 1, 2, 5 steps in display units."""
    raw = (hi - lo) / max(1, count)
    base = 10 ** math.floor(math.log10(raw))
    step = next(m * base for m in (1, 2, 5, 10) if m * base >= raw)
    return [i * step for i in range(math.ceil(lo / step), math.floor(hi / step) + 1)]


class TradePlot(QWidget):
    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(480, 240)
        self.setMouseTracking(True)
        self.setAccessibleName(
            "Receiver power versus beam clearance. Select via the candidates table."
        )
        self.rows = []
        self.visible = []
        self.front = set()
        self.current = None
        self.selected = -1
        self.log = True
        self.last_click = None
        self.points = {}

    def nearby(self, point):
        distances = sorted(
            (math.hypot(pos.x() - point.x(), pos.y() - point.y()), i)
            for i, pos in self.points.items()
        )
        return [i for d, i in distances if d <= 10]

    def mouseMoveEvent(self, event):
        choices = self.nearby(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if choices else Qt.CursorShape.ArrowCursor)
        if not choices:
            QToolTip.hideText()
            return
        i = self.selected if self.selected in choices else choices[0]
        r = self.rows[i]
        text = (
            f"#{i+1}   {SHAPES[r['shape']]}   {r['degrees']:g}°   ×{r['scale']:g}\n"
            f"{r['margin_mm']:+.5g} mm   ·   {power_text(r['remaining_mw'])}   ·   {feasibility(r)}"
        )
        if len(choices) > 1:
            text += f"\n{len(choices)} nearby · click again to cycle"
        QToolTip.showText(event.globalPosition().toPoint(), text, self)

    def mousePressEvent(self, event):
        choices = self.nearby(event.position())
        if choices and event.button() == Qt.MouseButton.LeftButton:
            # Cycle overlapping symbols without jittering their data coordinates.
            repeat = self.last_click == event.position() and self.selected in choices
            i = choices.index(self.selected) + 1 if repeat else 0
            self.last_click = event.position()
            self.picked.emit(choices[i % len(choices)])

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.points = {}
            if not self.visible:
                p.setPen(QColor(MUTED))
                p.drawText(self.rect(), CENTER, "No matching candidates. Try a different filter.")
                return
            self.draw(p)

    def draw(self, p):
        data = {i: (self.rows[i]["margin_mm"], self.rows[i]["remaining_mw"]) for i in self.visible}
        values = list(data.values()) + ([self.current] if self.current else [])
        xs, powers = zip(*values)
        positive = [v for v in powers if v > 0]
        factor, name = unit(max(powers))
        has_zero = min(powers) == 0
        low, high = min(0, min(xs)), max(0, max(xs))
        pad = (high - low or 1) * 0.06
        low, high = low - pad, high + pad
        box = QRectF(76, 25, self.width() - 100, self.height() - 79 - 32 * has_zero)

        def x(v):
            return box.left() + box.width() * (v - low) / (high - low)

        zero_y = box.bottom() + 22
        p.fillRect(box, QColor("#f6f9fc"))
        p.fillRect(QRectF(x(0), box.top(), box.right() - x(0), box.height()), QColor("#edf8f6"))
        if has_zero:
            band = QRectF(box.left(), zero_y - 12, box.width(), 24)
            p.fillRect(band, QColor("#f2f1f8"))
            p.setPen(QColor(MUTED))
            p.drawText(
                QRectF(0, zero_y - 11, 68, 22),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                "No hits",
            )
        if positive:
            count = max(2, int(box.height() / 40))
            if self.log:
                a, b = math.log10(min(positive) * factor), math.log10(max(positive) * factor)
                pad = max(0.18, (b - a) * 0.07)
                a, b = a - pad, b + pad
                levels = (
                    ticks(a, b, count)
                    if b - a < 1
                    else range(math.ceil(a), math.floor(b) + 1, math.ceil((b - a) / count))
                )
                levels = [10**v for v in levels]
            else:
                a, b = 0, max(positive) * factor * 1.08
                levels = ticks(a, b, count)

            def y(value):
                v = math.log10(value) if self.log else value
                return box.bottom() - box.height() * (v - a) / (b - a)

            for value in levels:
                py = y(value)
                p.setPen(QColor("#dce6ec"))
                p.drawLine(QPointF(box.left(), py), QPointF(box.right(), py))
                p.setPen(QColor(MUTED))
                p.drawText(
                    QRectF(15, py - 10, 52, 20),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    f"{value:.3g}",
                )
            p.save()
            p.translate(10, box.center().y())
            p.rotate(-90)
            p.drawText(QRectF(-110, -10, 220, 20), CENTER, f"Receiver power ({name})")
            p.restore()
        else:
            p.setPen(QColor(MUTED))
            p.drawText(box, CENTER, "No sampled hits · transmission is unresolved")

        for value in ticks(low, high, int(box.width() / 80)):
            px = x(value)
            if value:
                p.setPen(QColor("#dce6ec"))
                p.drawLine(QPointF(px, box.top()), QPointF(px, box.bottom()))
            p.setPen(QColor(INK if not value else MUTED))
            p.drawText(QRectF(px - 40, self.height() - 49, 80, 20), CENTER, f"{value:.4g}")
        p.setPen(QColor(INK))
        p.drawText(
            QRectF(box.left(), self.height() - 25, box.width(), 20),
            CENTER,
            "Nominal beam clearance lower bound (mm)",
        )
        p.setPen(QPen(QColor("#50677d"), 1.5, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x(0), box.top()), QPointF(x(0), box.bottom() + 34 * has_zero))

        def position(margin, mw):
            return QPointF(x(margin), y(mw * factor) if mw else zero_y)

        for i, pair in data.items():
            pos = self.points[i] = position(*pair)
            marker(p, pos, self.rows[i]["shape"], feasibility(self.rows[i]))
        for i in self.front.intersection(self.points):
            ring(p, self.points[i], VIOLET, 8)
        if self.current:
            c = position(*self.current)
            ring(p, c, INK, 10)
            tag = QRectF(c.x() - 30, 0, 60, 20)
            p.setPen(QPen(QColor(INK), 1, Qt.PenStyle.DotLine))
            p.drawLine(c - QPointF(0, 10), tag.center())
            p.fillRect(tag, QColor(INK))
            p.setPen(QColor("white"))
            p.drawText(tag, CENTER, "Current")
        if self.selected in self.points:
            pos = self.points[self.selected]
            marker(p, pos, self.rows[self.selected]["shape"], feasibility(self.rows[self.selected]))
            ring(p, pos, BLUE, 13)


def symbol(shape="circle", state="Clear", outline=None):
    pix = QPixmap(40, 40)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.GlobalColor.transparent)
    with QPainter(pix) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if outline:
            ring(p, QPointF(10, 10), outline, 7)
        else:
            marker(p, QPointF(10, 10), shape, state)
    return pix


class Aperture(QWidget):
    """True aspect ratio in the local plate plane, independent of camera pose."""

    plate = None

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(78)
        self.setMaximumHeight(135)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)

    def paintEvent(self, event):
        if not self.plate:
            return
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillRect(self.rect(), QColor("#f2f6fa"))
            w, h = self.width(), self.height()
            a, b = self.plate.outer
            scale = min((w - 32) / (2 * a), (h - 16) / (2 * b))
            p.translate(w / 2, h / 2)
            for shape, (u, v), color in (
                (self.plate.outline, self.plate.outer, "#bcd2ea"),
                (self.plate.opening, self.plate.hole, "white"),
            ):
                if shape == "solid":
                    continue
                p.setPen(QPen(QColor("#395e84"), 1.4))
                p.setBrush(QColor(color))
                rect = QRectF(-u * scale, -v * scale, 2 * u * scale, 2 * v * scale)
                if shape == "ellipse":
                    p.drawEllipse(rect)
                else:
                    p.drawRect(rect)
            p.setPen(QPen(QColor("#7e94aa"), 1, Qt.PenStyle.DashDotLine))
            p.drawLine(QPointF(-w / 2 + 8, 0), QPointF(w / 2 - 8, 0))
            p.drawLine(QPointF(0, -h / 2 + 2), QPointF(0, h / 2 - 2))


def label(text="", style=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if style:
        widget.setStyleSheet(style)
    return widget


def line(*items):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for it in items:
        if it is None:
            layout.addStretch()
        else:
            layout.addWidget(it)
    return layout


def card(parent):
    widget = QFrame(parent)
    widget.setObjectName("card")
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(15, 11, 15, 12)
    layout.setSpacing(8)
    return layout


HEADING = "font-size:15px; font-weight:700; color:#152f48"
SMALL = "font-size:11px; color:#566c82; font-weight:600"
VALUE = "font-size:21px; font-weight:700; color:#132e47"
EXPLORER_STYLE = """
QFrame#card {background:white; border:1px solid #d6e0ea; border-radius:7px}
QLabel, QScrollArea {background:transparent; border:none}
QPushButton:checked {color:#135b96;background:#e1efff;border-color:#86add9}
QPushButton[action="true"]:disabled {background:#dce5ed;color:#6b7b8d;border-color:#dce5ed}
"""


class Explorer(QWidget):
    """A second page sharing the bench's original table and stable sweep indices."""

    back = Signal()
    applyRequested = Signal()
    exportRequested = Signal()
    canApply = Signal(bool)

    def __init__(self, table):
        super().__init__()
        self.table = table
        self.order = []
        header = table.horizontalHeader()
        header.setSectionsClickable(True)
        header.setToolTip("Click to sort ascending, descending, then restore sweep order")
        # Qt toggles its indicator before sectionClicked. Own the three-state cycle.
        self.sort_column = -1
        self.descending = False
        header.sectionClicked.connect(self.sort_table)
        table.setWordWrap(False)
        for column in (1, 2, 3, 4, 6):
            table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        self.scene = None
        self.setStyleSheet(EXPLORER_STYLE)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 10, 16, 8)
        root.setSpacing(12)
        back = QPushButton("‹  Back to bench")
        back.clicked.connect(self.back)
        export = QPushButton("Export CSV")
        export.clicked.connect(self.exportRequested)
        export.setToolTip("Export the complete sweep, including filtered candidates")
        self.context = label("", "color:#53697e")
        root.addLayout(
            line(
                back,
                label("Baffle explorer", "font-size:20px; font-weight:700; color:#095f59"),
                None,
                self.context,
                export,
            )
        )
        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)
        left = QVBoxLayout()
        left.setSpacing(12)
        body.addLayout(left, 1)
        self.pages = QStackedWidget()
        left.addWidget(self.pages, 3)
        self.make_plot()
        self.make_preview()

        self.list_panel = card(self)
        left.addWidget(self.list_panel.parentWidget(), 2)
        self.shape = QComboBox()
        self.shape.setAccessibleName("Opening shape filter")
        self.shape.addItem("All openings", "")
        for key, name in SHAPES.items():
            self.shape.addItem(name, key)
        self.state = QComboBox()
        self.state.setAccessibleName("Clearance filter")
        self.state.addItem("All statuses", "")
        for name in COLORS:
            self.state.addItem(name, name)
        self.only = QPushButton("Frontier only")
        self.only.setCheckable(True)
        self.only.setToolTip(
            "Keep clear designs with positive sampled power and no reported refinement failure for which no other "
            "eligible design has at least as much clearance and at most as much power, "
            "with one strict improvement. Filters do not change this set."
        )
        self.count = label("", SMALL)
        self.list_panel.addLayout(
            line(label("Candidates", HEADING), self.count, None, self.shape, self.state, self.only)
        )
        self.shape.currentIndexChanged.connect(self.filter)
        self.state.currentIndexChanged.connect(self.filter)
        self.only.toggled.connect(self.filter)
        self.table.itemSelectionChanged.connect(self.inspect)
        self.plot.picked.connect(self.select_candidate)
        self.make_details(body)
        QShortcut("Esc", self, activated=self.escape)

    def escape(self):
        if self.preview.isChecked():
            self.preview.setChecked(False)
        else:
            self.back.emit()

    def make_plot(self):
        layout = card(self)
        self.pages.addWidget(layout.parentWidget())
        self.scale = QComboBox()
        self.scale.addItems(["Linear", "Logarithmic"])
        self.scale.setCurrentIndex(1)
        self.scale.setAccessibleName("Power axis scale")
        self.scale.currentIndexChanged.connect(self.set_scale)
        layout.addLayout(
            line(
                label("Design space", HEADING),
                label("Lower power ↓   ·   More clearance →", SMALL),
                None,
                label("Power axis", SMALL),
                self.scale,
            )
        )
        self.plot = TradePlot()
        layout.addWidget(self.plot, 1)
        legend = QHBoxLayout()
        legend.setSpacing(4)
        self.shape_legend = {}
        for key, name in SHAPES.items():
            item = label()
            item.setPixmap(symbol(key))
            title = label(name)
            self.shape_legend[key] = (item, title)
            legend.addWidget(item)
            legend.addWidget(title)
        legend.addStretch()
        for state in COLORS:
            icon = label()
            icon.setPixmap(symbol(state=state))
            legend.addWidget(icon)
            legend.addWidget(label(state))
        legend.addStretch()
        for title, color in (("Frontier", VIOLET), ("Selected", BLUE)):
            icon = label()
            icon.setPixmap(symbol(outline=color))
            legend.addWidget(icon)
            legend.addWidget(label(title))
        layout.addLayout(legend)

    def make_preview(self):
        layout = card(self)
        self.pages.addWidget(layout.parentWidget())
        # Reuse the bench renderer with isolated geometry. No result or ray cache.
        self.view = View()
        self.view.draw_rays = False
        toolbar = line(
            label("3D preview", HEADING), label("Geometry only · rays hidden", SMALL), None
        )
        for text, az, el in (("3D", -65, 24), ("Top", -90, 90), ("Side", -90, 0), ("End", 0, 0)):
            btn = QPushButton(text)
            btn.clicked.connect(lambda checked=False, a=az, e=el: self.view.orient(a, e))
            toolbar.addWidget(btn)
        layout.addLayout(toolbar)
        layout.addWidget(self.view, 1)
        layout.addWidget(
            label(
                "Unapplied design   /   Drag to orbit   ·   Right drag to pan   ·   Scroll to zoom   ·   Double-click to fit",
                SMALL,
            )
        )

    def make_details(self, body):
        right = card(self)
        right.parentWidget().setFixedWidth(326)
        body.addWidget(right.parentWidget())
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        detail = QWidget()
        detail.setStyleSheet("background:transparent")
        scroll.setWidget(detail)
        right.addWidget(scroll, 1)
        col = QVBoxLayout(detail)
        col.setContentsMargins(0, 0, 4, 0)
        col.setSpacing(8)
        self.title = label("", "font-size:19px; font-weight:700; color:#132e47")
        self.badge = label()
        self.rank = label("", SMALL)
        col.addWidget(self.rank)
        col.addLayout(line(self.title, None, self.badge))
        self.drawing = Aperture()
        col.addWidget(self.drawing, 1)
        self.geometry = label()
        self.geometry.setWordWrap(True)
        col.addWidget(self.geometry)
        self.power = label("", VALUE)
        self.change = label()
        self.reference = label("", SMALL)
        self.margin = label("", VALUE)
        self.delta = label()
        self.diagnostic = label()
        self.advice = label("", "background:#eef4fa; color:#354f69; padding:9px; border-radius:4px")
        for text in (self.change, self.diagnostic, self.advice, self.reference):
            text.setWordWrap(True)
        for name, widgets in (
            ("ESTIMATED RECEIVER POWER", (self.power, self.change, self.reference)),
            ("NOMINAL CLEARANCE LOWER BOUND", (self.margin, self.delta, self.diagnostic)),
        ):
            col.addSpacing(5)
            divider = QFrame()
            divider.setFixedHeight(1)
            divider.setStyleSheet("background:#dae4ee")
            col.addWidget(divider)
            col.addWidget(label(name, SMALL))
            for widget in widgets:
                col.addWidget(widget)
        col.addWidget(self.advice)
        col.addStretch(1)
        self.preview = QPushButton("Preview in 3D")
        self.preview.setCheckable(True)
        self.preview.toggled.connect(self.show_preview)
        self.apply = QPushButton("Apply design")
        self.apply.setProperty("action", True)
        self.apply.clicked.connect(self.applyRequested)
        self.canApply.connect(self.apply.setEnabled)
        right.addLayout(line(self.preview, self.apply))

    def set_scale(self, index):
        self.plot.log = bool(index)
        self.plot.last_click = None
        self.plot.update()

    def load(self, scene, index, results, rows, order, seed):
        self.scene, self.index = scene, index
        self.order = list(range(len(rows)))
        self.plot.rows = rows
        self.plot.current = current_point(results, order, seed)
        self.plot.front = frontier(rows)
        self.context.setText(
            f"{scene.plates[index].name[:28]}    /    {2**order:,} samples per pair    /    Seed {seed}"
        )
        for key, widgets in self.shape_legend.items():
            for widget in widgets:
                widget.setVisible(any(row["shape"] == key for row in rows))
        icons = {}
        front_icon = QIcon(symbol(outline=VIOLET))
        for i, row in enumerate(rows):
            key = row["shape"], feasibility(row)
            if key not in icons:
                icons[key] = QIcon(symbol(*key))
            self.table.item(i, 0).setIcon(icons[key])
            status = self.table.item(i, 6)
            if "clearance_status" not in row and key[1] == "Unresolved":
                status.setToolTip("The lower bound cannot establish a violation.")
            status.setForeground(QColor(COLORS[key[1]]))
            for col in range(1, 6):
                self.table.item(i, col).setTextAlignment(CENTER)
            if i in self.plot.front:
                self.table.item(i, 5).setIcon(front_icon)
        self.view.orient(-65, 24)
        self.filter()

    def selected_candidate(self):
        pos = self.table.currentRow()
        if 0 <= pos < len(self.order) and self.table.selectedItems():
            return self.order[pos]
        return -1

    def select_candidate(self, candidate):
        if candidate in self.plot.visible:
            self.table.selectRow(self.order.index(candidate))

    def sort_table(self, column):
        if not self.order:
            return
        selected = self.selected_candidate()
        if self.sort_column != column:
            self.sort_column, self.descending = column, False
        elif not self.descending:
            self.descending = True
        else:
            self.sort_column, self.descending = -1, False
        header = self.table.horizontalHeader()
        header.setSortIndicatorShown(self.sort_column >= 0)
        header.setSortIndicator(
            self.sort_column,
            Qt.SortOrder.DescendingOrder if self.descending else Qt.SortOrder.AscendingOrder,
        )
        # Move the existing decorated cells together. No observer sees a partial permutation.
        with QSignalBlocker(self.table):
            cells = {
                i: [self.table.takeItem(pos, c) for c in range(self.table.columnCount())]
                for pos, i in enumerate(self.order)
            }
            self.order = table_order(self.plot.rows, self.sort_column, self.descending)
            visible = set(self.plot.visible)
            for pos, i in enumerate(self.order):
                for c, item in enumerate(cells[i]):
                    self.table.setItem(pos, c, item)
                self.table.setRowHidden(pos, i not in visible)
            self.select_candidate(selected)
        self.inspect()

    def leave(self):
        """Return the full, unfiltered sweep to the bench tab."""
        self.preview.setChecked(False)
        self.shape.setCurrentIndex(0)
        self.state.setCurrentIndex(0)
        self.only.setChecked(False)

    def clear(self):
        self.preview.setChecked(False)
        self.scene = None
        self.order = []
        self.sort_column, self.descending = -1, False
        self.table.horizontalHeader().setSortIndicatorShown(False)
        self.plot.rows = []
        self.plot.current = None
        self.plot.points = {}
        self.plot.visible = []
        self.plot.selected = -1
        self.plot.front.clear()
        self.leave()
        self.table.setRowCount(0)
        self.inspect()

    def filter(self):
        if self.scene is None:
            return
        rows = self.plot.rows
        visible = filtered(
            rows,
            self.shape.currentData(),
            self.state.currentData(),
            self.only.isChecked(),
            self.plot.front,
        )
        self.plot.visible = visible
        allowed = set(visible)
        selected = self.selected_candidate()
        self.plot.points = {}
        self.plot.last_click = None
        self.count.setText(f"{len(visible)} of {len(rows)}")
        for pos, i in enumerate(self.order):
            self.table.setRowHidden(pos, i not in allowed)
        if selected not in allowed:
            if visible:
                # Do not preselect a zero-hit estimate as a winner over positive estimates.
                self.select_candidate(
                    next((i for i in visible if i in self.plot.front), visible[0])
                )
            else:
                self.table.clearSelection()
                self.table.setCurrentCell(-1, -1)
        self.inspect()

    def inspect(self):
        i = self.selected_candidate()
        valid = i in self.plot.visible
        self.plot.selected = i if valid else -1
        self.plot.update()
        self.preview.setEnabled(valid)
        if not valid:
            self.canApply.emit(False)
            self.preview.setChecked(False)
            self.drawing.plate = None
            self.drawing.update()
            self.title.setText("No selection")
            for item in (
                self.badge,
                self.rank,
                self.geometry,
                self.change,
                self.diagnostic,
                self.reference,
                self.delta,
            ):
                item.clear()
            self.power.setText("—")
            self.margin.setText("—")
            self.advice.setText("Select a candidate or change the filters.")
            return

        row = self.plot.rows[i]
        plate = apply_candidate(self.scene.plates[self.index], row)
        self.drawing.plate = plate
        self.drawing.update()
        state = feasibility(row)
        self.canApply.emit(state == "Clear")
        self.badge.setText(state)
        self.badge.setStyleSheet(
            f"font-weight:700; color:{COLORS[state]}; background:#f2f5f8; padding:5px 8px; border-radius:4px"
        )
        self.title.setText(SHAPES[row["shape"]])
        self.rank.setText(
            f"CANDIDATE  {i+1:03d}" + ("    /    ON FRONTIER" if i in self.plot.front else "")
        )
        u, v = plate.hole
        dims = (
            "No opening" if plate.opening == "solid" else f"U × V half sizes   {u:.5g} × {v:.5g} mm"
        )
        fixed_angles = "     ".join(
            f"{name}   {getattr(plate, key):g}°" for key, name in AXES.items() if key != row["axis"]
        )
        self.geometry.setText(
            f"{AXES[row['axis']]}   {row['degrees']:g}°     /     Scale   {row['scale']:g}×\n"
            f"{fixed_angles}\n{dims}\nThickness   {plate.thickness:g} mm"
        )
        mw = row["remaining_mw"]
        self.power.setText(power_text(mw))
        self.change.setText(comparison(mw, self.plot.current))
        self.reference.setText(
            f"Current   {power_text(self.plot.current[1])}   /   {self.plot.current[0]:+.5g} mm"
            if self.plot.current
            else "Current design unavailable at this sampling"
        )
        self.margin.setText(f"{row['margin_mm']:+.6g} mm")
        self.delta.setText(
            f"{row['margin_mm']-self.plot.current[0]:+.5g} mm vs. current bound"
            if self.plot.current
            else ""
        )
        status = row.get("nominal_clearance_status", row.get("clearance_status"))
        if status is None:
            text = (
                "Reserved clearance passes."
                if state == "Clear"
                else "A failed lower bound alone cannot prove a violation."
            )
            text += " Detailed diagnostics unavailable."
        else:
            text = VIOLATIONS.get(status, state)
            if "nominal_clearance_status" in row:
                nominal = VIOLATIONS.get(status, "Clear" if status == "clear" else "Unresolved")
                text = "Nominal bench · " + nominal
            for key, title in (
                ("reserved_status", "Reserve"),
                ("alignment_status", "Alignment"),
                ("gaussian_status", "Gaussian"),
                ("axis_contact", "Axis"),
            ):
                if key in row:
                    text += f"\n{title}   {row[key]}"
            if row.get("clearance_gap_mm") is not None:
                text += f"\nLargest gap   {row['clearance_gap_mm']:.4g} mm"
            if not row.get("clearance_converged", True):
                text += "\nRefinement incomplete"
        self.diagnostic.setText(text)
        if state == TUBE_FAILED or row.get("tube_reserve_status") == "failed_reserve":
            note = "The original tube failed its reserve check. Requalify edits in the tube solver."
        elif row.get("tube_reserve_status") == "inconclusive":
            note = "The original tube reserve check was inconclusive. Recheck in the tube solver."
        elif state != "Clear":
            note = "Resolve clearance before applying. More light samples cannot verify beam clearance."
        else:
            note = "Verify finalists at higher sampling. Power differences have no uncertainty estimate."
        if not mw:
            note = "Zero sampled hits cannot prove extinction. " + note
        self.advice.setText(note)
        if self.preview.isChecked():
            self.show_preview(True)

    def show_preview(self, enabled):
        if enabled:
            row = self.plot.rows[self.plot.selected]
            plate = apply_candidate(self.scene.plates[self.index], row)
            self.view.scene = self.scene.change("plates", self.index, plate)
            self.view.selection = ("plates", self.index)
        else:
            self.view.scene = None
        self.view.update()
        self.pages.setCurrentIndex(int(enabled))
        self.preview.setText("Cancel preview" if enabled else "Preview in 3D")


def watts(value):
    """Format physical watts, preserving the distinction between power and counts."""
    if value == 0:
        return "0 W"
    for factor, unit in [(1, "W"), (1e-3, "mW"), (1e-6, "µW"), (1e-9, "nW"), (1e-12, "pW")]:
        if abs(value) >= factor:
            return f"{value/factor:.6g} {unit}"
    return f"{value:.4g} W"


def with_error(estimate):
    if not estimate["hits"]:
        return "No hits"
    se = estimate["standard_error_w"]
    return watts(estimate["power_w"]) + ("   ± " + watts(se) if se is not None else "   SE n/a")


def comparison_issue(before, after):
    if not before:
        return "Capture a baseline, add or edit a stop, then run again."
    if (
        before["settings"] != after["settings"]
        or before["scramble_seeds"] != after["scramble_seeds"]
        or before["engine_sha256"] != after["engine_sha256"]
    ):
        return (
            "Settings or solver changed. Restore the baseline settings or capture a new baseline."
        )

    def instrument(run):
        s = run["scene"]
        return s["laser"], [o for o in s["surfaces"] if o["kind"] != "Absorber"]

    if instrument(before) != instrument(after):
        return "The laser, mirrors or detectors changed. Only stop changes can be compared."
    if before["scene"] == after["scene"]:
        return "Baseline captured. Add or edit a stop and retrace."
    if any(
        run["accounting"]["sinks"][key]["power_w"]
        for run in (before, after)
        for key in ("specular_limit", "scatter_limit")
    ):
        return "Truncated power in one or both runs. Review the ledger before comparing."
    return ""


def paired_change(before, after, scatter):
    """Return throughput or reduction and first-order SE of a paired ratio of means."""
    a, b = (np.asarray(layer["replicate_w"]) for layer in (before, after))
    if not a.mean() or not b.mean():
        return "Unresolved · no hits"
    if len(a) > 1 and a.mean() <= 2 * a.std(ddof=1) / math.sqrt(len(a)):
        return "Weak baseline · refine"
    ratio = b.mean() / a.mean()
    value = 1 - ratio if scatter else ratio
    if len(a) == 1:
        return f"{value:.3%}   SE n/a"
    se = (b - ratio * a).std(ddof=1) / (math.sqrt(len(a)) * a.mean())
    return f"{value:.3%}   ± {100*se:.3g} pp"


class DetectorMap(QWidget):
    """The sensor's U/V axes are independent of the current viewport projection."""

    picked = Signal(object)
    hovered = Signal(object)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumSize(178, 118)
        self.setMaximumHeight(345)
        self.pixel = None
        self.layer = None
        self.density = False
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("Detector pixel map, U right and V up")

    def load(self, detector, radius, density):
        self.layer = detector
        self.radius = radius
        self.density = density
        if not detector:
            self.update()
            return
        # Null irradiance is outside the disk and clipped during painting.
        z = (
            np.nan_to_num(np.asarray(detector["irradiance_w_m2"], float))
            if density
            else np.asarray(detector["pixel_w"])
        )
        self.peak = float(z.max())
        self.n = len(z)
        normalized = z / self.peak if self.peak else z
        palette = np.array(
            [[15, 34, 58], [27, 83, 129], [10, 144, 149], [97, 202, 163], [255, 227, 113]]
        )
        levels = normalized * (len(palette) - 1)
        low = np.minimum(levels.astype(int), len(palette) - 2)
        rgb = palette[low] + (levels - low)[..., None] * (palette[low + 1] - palette[low])
        pixels = np.ascontiguousarray(rgb[::-1], dtype=np.uint8)
        self.image = QImage(
            pixels.data, self.n, self.n, 3 * self.n, QImage.Format.Format_RGB888
        ).copy()
        self.update()

    def square(self):
        side = min(self.width() - 54, self.height() - 48)
        return QRectF((self.width() - side) / 2, 21, side, side)

    def cell(self, point):
        if not self.layer:
            return None
        rect = self.square()
        x = (point.x() - rect.x()) / rect.width()
        y = (rect.bottom() - point.y()) / rect.height()
        if (x - 0.5) ** 2 + (y - 0.5) ** 2 > 0.25:
            return None
        return min(self.n - 1, int(y * self.n)), min(self.n - 1, int(x * self.n))

    def mousePressEvent(self, event):
        self.picked.emit(self.cell(event.position()))

    def mouseMoveEvent(self, event):
        self.hovered.emit(self.cell(event.position()))

    def leaveEvent(self, event):
        self.hovered.emit(None)

    def paintEvent(self, event):
        if not self.layer:
            return
        p = QPainter(self)
        try:
            r = self.square()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = QPainterPath()
            path.addEllipse(r)
            p.setClipPath(path)
            p.drawImage(r, self.image)
            step = r.width() / self.n
            if step >= 7:
                p.setPen(QPen(QColor("#407fa3bb"), 0.6))
                for i in range(1, self.n):
                    x, y = r.left() + step * i, r.top() + step * i
                    p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                    p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setClipping(False)
            if self.pixel is not None:
                v, u = self.pixel
                rect = QRectF(r.left() + u * step, r.bottom() - (v + 1) * step, step, step)
                for color, width in (("#071427", 4), ("#ffffff", 2)):
                    p.setPen(QPen(QColor(color), width))
                    p.drawRect(rect)
                if step < 5:
                    p.drawEllipse(rect.center(), 5, 5)
            p.setPen(QColor(INK))
            p.drawText(QRectF(0, 0, self.width(), 19), CENTER, "+V")
            p.drawText(QRectF(r.right() + 2, r.center().y() - 10, 25, 20), CENTER, "+U")
            p.drawText(
                QRectF(0, r.bottom() + 2, self.width(), 23),
                CENTER,
                f"Ø {2*self.radius:g} mm   ·   {self.n} × {self.n} pixels",
            )
        finally:
            p.end()


class MapPanel(QWidget):
    sensorPicked = Signal(str)
    pixelPicked = Signal(object)

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 10)
        layout.setSpacing(6)
        self.sensor = QComboBox()
        self.sensor.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.sensor.setAccessibleName("Detector")
        self.units = QComboBox()
        self.units.addItems(["W / pixel", "W / m²"])
        self.units.setAccessibleName("Map units")
        header = QHBoxLayout()
        header.addWidget(self.sensor, 1)
        header.addWidget(self.units)
        layout.addLayout(header)
        self.map = DetectorMap()
        layout.addWidget(self.map, 1)
        self.scale = QLabel()
        self.scale.setAlignment(CENTER)
        layout.addWidget(self.scale)
        self.readout = QLabel()
        self.readout.setWordWrap(True)
        self.readout.setMinimumHeight(44)
        self.readout.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.readout)
        self.clear = QPushButton("Clear pixel filter")
        layout.addWidget(self.clear)
        self.clear.clicked.connect(lambda: self.pixelPicked.emit(None))
        self.map.picked.connect(self.pixelPicked)
        self.map.hovered.connect(self.describe)
        self.units.currentIndexChanged.connect(self.render)
        self.sensor.currentIndexChanged.connect(
            lambda: self.sensorPicked.emit(self.sensor.currentData())
        )
        self.data = None

    def show_sensor(self, run, uid, pixel, names):
        self.data = run["detectors"][uid]
        with QSignalBlocker(self.sensor):
            self.sensor.clear()
            for id_ in run["detectors"]:
                self.sensor.addItem(f"{id_}  ·  {names[id_]}", id_)
            self.sensor.setCurrentIndex(self.sensor.findData(uid))
        self.radius = next(o["radius_mm"] for o in run["scene"]["surfaces"] if o["id"] == uid)
        self.map.pixel = pixel
        self.clear.setEnabled(pixel is not None)
        self.render()

    def render(self):
        if not self.data:
            return
        density = self.units.currentIndex() == 1
        self.map.load(self.data, self.radius, density)
        maximum = f"{self.map.peak:.4g} W/m²" if density else watts(self.map.peak) + "/pixel"
        self.scale.setText(
            "0  &nbsp; "
            + "".join(
                f'<span style="background:{color}">&nbsp;&nbsp;&nbsp;&nbsp;</span>'
                for color in ("#0f223a", "#1b5381", "#0a9095", "#61caa3", "#ffe371")
            )
            + " &nbsp; "
            + maximum
        )
        self.describe(None)

    def describe(self, pixel):
        if not self.data:
            return
        pixel = pixel or self.map.pixel
        if pixel is None:
            self.readout.setText(
                "Hover for power and active area. Click a pixel to filter path families."
                if self.data["hits"]
                else "No sampled hits. Zero light is not established."
            )
            return
        v, u = pixel
        power = self.data["pixel_w"][v][u]
        area = self.data["area_m2"][v][u]
        if area:
            density = self.data["irradiance_w_m2"][v][u]
            self.readout.setText(
                f"U {u}   V {v}   ·   {watts(power)} / pixel\n{density:.5g} W/m²   ·   {area*1e6:.5g} mm² active"
            )


class TraceResults(QWidget):
    """The detector list, map and family table all reference one completed run."""

    detectorPicked = Signal(str)
    pathPicked = Signal(object, str)
    capture = Signal()
    export = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(174)
        self.run = self.baseline = None
        self.uid = self.pixel = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 5)
        layout.setSpacing(3)
        bar = QHBoxLayout()
        self.tabs = QTabBar()
        for title in ("Detectors", "Paths", "Compare", "Power ledger"):
            self.tabs.addTab(title)
        bar.addWidget(self.tabs)
        bar.addStretch()
        self.pin = QPushButton("Capture baseline")
        self.save = QPushButton("Export run…")
        self.pin.clicked.connect(self.capture)
        self.save.clicked.connect(self.export)
        bar.addWidget(self.pin)
        bar.addWidget(self.save)
        layout.addLayout(bar)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#34526a;padding:3px")
        layout.addWidget(self.info)
        self.table = QTableWidget()
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(28)
        layout.addWidget(self.table, 1)
        self.tabs.currentChanged.connect(self.render)
        # Click (including on the current row) or Enter opens a detector.
        # Never rebuild the table in the middle of a mouse-press selection.
        self.table.cellClicked.connect(self.open_detector)
        self.table.cellActivated.connect(self.open_detector)
        self.table.itemSelectionChanged.connect(self.pick)
        self.hide()

    def rows(self, heads, rows, widths):
        t = self.table
        with QSignalBlocker(t):
            t.clear()
            t.setRowCount(len(rows))
            t.setColumnCount(len(heads))
            t.setHorizontalHeaderLabels(heads)
            for i, row in enumerate(rows):
                for j, cell in enumerate(row):
                    item = QTableWidgetItem(str(cell))
                    item.setToolTip(str(cell))
                    if j or self.tabs.currentIndex() == 3:
                        item.setTextAlignment(CENTER)
                    t.setItem(i, j, item)
            for j, width in enumerate(widths):
                header = t.horizontalHeader()
                header.setSectionResizeMode(
                    j,
                    QHeaderView.ResizeMode.Interactive if width else QHeaderView.ResizeMode.Stretch,
                )
                if width:
                    t.setColumnWidth(j, width)
            if self.tabs.currentIndex() == 0 and self.uid:
                t.selectRow(list(self.run["detectors"]).index(self.uid))
            elif self.tabs.currentIndex() == 1 and rows:
                t.selectRow(0)
        if self.tabs.currentIndex() == 1:
            self.pick()

    def open_detector(self, i, column):
        if self.run and self.tabs.currentIndex() == 0:
            self.detectorPicked.emit(list(self.run["detectors"])[i])

    def pick(self):
        i = self.table.currentRow()
        if self.run and self.tabs.currentIndex() == 1 and 0 <= i < len(self.families):
            self.highlight(self.families[i])

    def highlight(self, family):
        examples = family["examples"]
        pixel = list(self.pixel) if self.pixel is not None else None
        sample = next(
            (x for x in examples if x.get("pixel_vu") == pixel), examples[0] if examples else None
        )
        if not sample:
            self.pathPicked.emit(None, "No retained example for this family.")
            return
        steps = sample["steps"]
        route = "   →   ".join(f'{s["component"]}  {s["event"].capitalize()}' for s in steps)
        v, u = sample["pixel_vu"]
        mismatch = pixel is not None and [v, u] != pixel
        caption = f"Family example   ·   {sample['path_length_mm']:.5g} mm   ·   U {u} V {v}"
        if mismatch:
            caption += "   ·   Different pixel from selection"
        self.pathPicked.emit(sample, route + "\n" + caption)

    def render(self):
        if not self.run:
            return
        tab = self.tabs.currentIndex()
        detectors = self.run["detectors"]
        self.tabs.setTabEnabled(1, bool(detectors))
        if tab == 0:
            self.info.setText(
                "Mean power ± 1 SE across scrambles. No hits or one scramble gives no SE. Click a detector for paths."
                if detectors
                else "No detectors. Add a terminating detector to measure incident power."
            )
            self.rows(
                ["Detector", "Total", "Unscattered", "First scatter", "Hits"],
                [
                    (
                        f"{k}   {self.names[k]}",
                        with_error(d),
                        *(with_error(s) for s in d["by_scatter_order"]),
                        f'{d["hits"]:,}',
                    )
                    for k, d in detectors.items()
                ],
                [0, 0, 0, 0, 84],
            )
        elif tab == 1:
            d = detectors[self.uid]

            def path_string(f):
                return " → ".join(
                    step["component"]
                    + (
                        " · " + step["face"] + " " + step["event"]
                        if step["event"] in ("lambertian", "specular")
                        else ""
                    )
                    for step in f["path"]
                )

            pixel = self.pixel
            index = None
            title = f"{self.uid}   /   {self.names[self.uid]}   ·   {with_error(d)} total"
            if pixel is not None:
                v, u = pixel
                index = str(v * len(d["pixel_w"]) + u)
                title += f"    |    Pixel U {u} V {v}   ·   {watts(d['pixel_w'][v][u])}"
            self.families = [
                f
                for f in self.run["families"]
                if f["path"][-1]["event"] == "detect"
                and f["path"][-1]["component"] == self.uid
                and (index is None or index in f["pixel_w_by_index"])
            ]
            self.families.sort(
                key=lambda f: f["power_w"] if index is None else f["pixel_w_by_index"][index],
                reverse=True,
            )
            if not self.families:
                title += "   ·   No sampled contribution. Extinction is unproven."
                self.pathPicked.emit(None, "No recorded path for this selection.")
            self.info.setText(title)
            self.rows(
                ["Ordered surfaces", "Specular", "Scatter", "Family power", "In pixel", "Branches"],
                [
                    (
                        path_string(f),
                        f["specular_count"],
                        f["scatter_order"],
                        watts(f["power_w"]),
                        watts(f["pixel_w_by_index"][index]) if index is not None else "—",
                        f'{f["branches"]:,}',
                    )
                    for f in self.families
                ],
                [0, 75, 68, 124, 104, 96],
            )
        elif tab == 2:
            before = self.baseline
            issue = comparison_issue(before, self.run)
            meta = (
                f"Baseline {before['scene_sha256'][:9]}   /   Current {self.run['scene_sha256'][:9]}    ·    "
                if before
                else ""
            )
            self.info.setText(
                meta
                + (
                    issue
                    or "Paired ± 1 SE in percentage points (pp). Zero spread cannot exclude missed paths."
                )
            )
            rows = []
            if not issue:
                for uid, d in detectors.items():
                    a = before["detectors"][uid]["by_scatter_order"]
                    b = d["by_scatter_order"]
                    for k, signal in enumerate(("Unscattered throughput", "Scatter reduction")):
                        rows.append(
                            (
                                uid,
                                signal,
                                with_error(a[k]),
                                with_error(b[k]),
                                paired_change(a[k], b[k], k),
                            )
                        )
            self.rows(
                ["ID", "Relative to baseline", "Baseline", "Current", "Paired comparison"],
                rows,
                [53, 180, 0, 0, 198],
            )
        else:
            acc = self.run["accounting"]
            self.info.setText(
                f"Emitted {watts(acc['emitted_w'])}    ·    Max |residual| {watts(max(map(abs,acc['residual_w'])))}    ·    Each branch ends in one sink."
            )
            self.rows(
                ["Detected", "Absorbed", "Escaped", "Specular limit", "Scatter limit"],
                [
                    [
                        watts(acc["sinks"][key]["power_w"])
                        for key in ("detect", "absorb", "escape", "specular_limit", "scatter_limit")
                    ]
                ],
                [0] * 5,
            )

    def show_run(self, run, names, baseline):
        self.run, self.names, self.baseline = run, names, baseline
        self.pin.setText("Replace baseline" if baseline else "Capture baseline")
        self.uid = next(iter(run["detectors"]), None)
        self.pixel = None
        with QSignalBlocker(self.tabs):
            self.tabs.setCurrentIndex(2 if baseline else 0)
        self.show()


# Baffle design is an isolated draft. No renderer data or editor state enters
# the worker. The parent decides whether to commit the returned component.
BAFFLE_STYLE = """
QDialog, QWidget { background:#fafbfc; color:#172332; font-size:12px; }
QFrame#pane { border:1px solid #b8c0ca; background:#fff; }
QLabel { background:transparent; color:#253647; }
QLabel[heading="true"] { font-weight:700; font-size:13px; padding:6px 9px;
    background:#edf0f4; border-bottom:1px solid #c5ced8; }
QLabel[minor="true"] {color:#465a6f; font-size:11px; font-weight:bold; padding:5px 0 2px}
QLineEdit,QComboBox,QPushButton { border:1px solid #b8c0ca; border-radius:2px;
    padding:3px 7px; min-height:19px; background:#fff; selection-background-color:#145dbd; }
QPushButton { background:#f7f9fc; padding:3px 10px; }
QLineEdit:focus,QComboBox:focus,QPushButton:focus { border-color:#0754b8; }
QPushButton:hover { background:#e2eefc; border-color:#145dbd; }
QPushButton:disabled,QComboBox:disabled {color:#6b7888; background:#edf0f4; }
QPushButton#apply {background:#0754b8;color:#fff;border:1px solid #064494;font-weight:bold;padding:5px 16px}
QPushButton#apply:hover {background:#063f8b}
QPushButton#apply:disabled {background:#c9d5e4;border-color:#c9d5e4;color:#516173}
QHeaderView::section {background:#edf0f4; border:0; border-right:1px solid #d3d9e1; padding:4px;}
QTableWidget {border:1px solid #cbd2db; gridline-color:#dbe1e9; background:#fff;
    selection-color:#173d75;selection-background-color:#d8e9fc;}
QTableWidget QLineEdit {border:1px solid transparent; padding:1px 5px;}
QTableWidget QLineEdit:focus {border:1px solid #145dbd; background:#eaf3ff;}
QScrollArea {border:0;}
"""

BORES = {
    "plate": "Circular Plate stop",
    "cylinder": "Cylindrical bore",
    "cone": "Conical bore",
    "single": "Single bevel",
    "double": "Double bevel",
    "knife": "Knife edge",
    "custom": "Custom stations",
}
DIMENSIONS = {
    "outer": "Outer radius",
    "thickness": "Thickness",
    "bore": "Bore radius",
    "entrance": "Entrance radius",
    "exit": "Exit radius",
    "mouth": "Bevel radius",
    "length": "Bevel length",
    "land": "Central land",
    "edge": "Edge thickness",
}
PARAMETERS = {
    "plate": ("bore",),
    "cylinder": ("bore",),
    "cone": ("entrance", "exit"),
    "single": ("bore", "mouth", "length"),
    "double": ("bore", "entrance", "exit", "land"),
    "knife": ("bore", "mouth", "edge"),
    "custom": (),
}


def number_text(value):
    """Shortest round-tripping value, including off-center imported stations."""
    text = str(value)
    return text[:-2] if text.endswith(".0") else text


def baffle_body(kind, values, side, stations, placement):
    """Build only supported analytical shapes. The constructors validate dimensions."""
    outer = values["outer"]
    if kind == "custom":
        return ProfileBaffle(profile=AxisymmetricProfile(outer, stations), **placement)
    t = values["thickness"]
    bore = values.get("bore")
    if kind == "plate":
        return Plate(
            outline="ellipse",
            outer=(outer, outer),
            opening="ellipse",
            hole=(bore, bore),
            thickness=t,
            **placement,
        )
    if t <= 0:
        raise ValueError("A profile needs positive thickness. Use a Plate for a thin sheet.")
    if any(
        values[key] <= bore
        for key in ("mouth", "entrance", "exit")
        if key in values and bore is not None
    ):
        raise ValueError("Bevel radii must exceed the bore radius.")
    if kind == "cylinder":
        profile = AxisymmetricProfile.cylinder(outer, bore, t)
    elif kind == "cone":
        profile = AxisymmetricProfile.cone(outer, values["entrance"], values["exit"], t)
    elif kind == "single":
        profile = AxisymmetricProfile.single_bevel(
            outer, bore, values["mouth"], t, bevel_length=values["length"], side=side
        )
    elif kind == "double":
        if not 0 < values["land"] < t:
            raise ValueError("Central land must be positive and shorter than the thickness.")
        profile = AxisymmetricProfile.double_bevel(
            outer, bore, values["entrance"], values["exit"], t, land_thickness=values["land"]
        )
    elif kind == "knife":
        if not 0 < values["edge"] < t:
            raise ValueError("Edge thickness must be positive and shorter than the body.")
        profile = AxisymmetricProfile.knife_edge(
            outer, bore, values["mouth"], t, values["edge"], side=side
        )
    else:
        raise ValueError("Choose a supported bore geometry.")
    return ProfileBaffle(profile=profile, **placement)


class StationField(QLineEdit):
    """Keep row selection and keyboard focus aligned after insertions and removals."""

    def __init__(self, table, value):
        super().__init__(number_text(value))
        self.table = table
        self.setAlignment(Qt.AlignmentFlag.AlignRight)

    def focusInEvent(self, event):
        index = self.table.indexAt(self.geometry().center())
        if index.isValid():
            self.table.setCurrentCell(index.row(), index.column())
        super().focusInEvent(event)


class BaffleEditor(QDialog):
    """Transactional editor for one placed absorber, independent of the host viewport."""

    def __init__(self, parent, part, *, creating=False, other_names=()):
        super().__init__(parent)
        self.setWindowTitle("Baffle design   —   VanePlan")
        self.setStyleSheet(BAFFLE_STYLE)
        screen = self.screen().availableGeometry()
        self.resize(min(1140, screen.width() - 32), min(665, screen.height() - 55))
        self.original = part
        self.other_names = set(other_names)
        self.fields = {}
        self.rows = {}
        self.draft = None
        self.loading = True
        body = part.optic.plate
        display = BaffleDisplay.of(body)
        self.last_valid = display
        self.kind = "plate" if isinstance(body, Plate) else part.baffle_kind or "custom"
        if self.kind not in BORES or (part.profiled and self.kind == "plate"):
            self.kind = "custom"
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 9, 10, 9)
        root.setSpacing(8)
        name = self.field("name", part.name, "Component name")
        name.setMaximumWidth(260)
        root.addLayout(
            line(
                label("Baffle design", "font-size:17px;font-weight:bold;color:#173d75"),
                label(part.id, "font-size:13px;font-weight:bold;color:#0754b8;padding:0 6px"),
                name,
                None,
                label("Perfect absorber    /    mm, degrees", "color:#4e5b6a"),
            )
        )
        content = QHBoxLayout()
        content.setSpacing(8)
        root.addLayout(content, 1)
        self.make_controls(content, body, display)
        self.make_drawings(content)
        self.feedback = label()
        self.feedback.setWordWrap(True)
        self.feedback.setMinimumHeight(36)
        self.save = QPushButton("Add baffle" if creating else "Apply baffle")
        self.save.setObjectName("apply")
        self.save.setDefault(True)
        self.save.clicked.connect(self.accept)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        footer = line(self.feedback, cancel, self.save)
        footer.setStretch(0, 1)
        root.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.set_stations(display.stations, self.kind == "custom")
        self.mode.setCurrentIndex(self.mode.findData(self.kind))
        self.select_fields()
        self.loading = False
        self.refresh()
        # A preset label is only an editing hint. Reopen as exact custom
        # stations if its parameters cannot reconstruct every stored bit.
        if (
            part.profiled
            and self.kind != "custom"
            and (not self.draft or self.draft.optic.plate != body)
        ):
            self.loading = True
            self.set_stations(display.stations, True)
            self.mode.setCurrentIndex(self.mode.findData("custom"))
            self.kind = "custom"
            self.select_fields()
            self.loading = False
            self.refresh()
        self.setTabOrder(name, self.mode)

    def field(self, key, value, title):
        e = QLineEdit(value if isinstance(value, str) else number_text(value))
        e.setAccessibleName(title)
        if key != "name":
            e.setAlignment(Qt.AlignmentFlag.AlignRight)
        e.setMinimumWidth(42)
        e.textChanged.connect(self.refresh)
        self.fields[key] = e
        return e

    def pane(self, layout, title, stretch=0):
        pane = QFrame()
        pane.setObjectName("pane")
        layout.addWidget(pane, stretch)
        box = QVBoxLayout(pane)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        header = label(title)
        header.setProperty("heading", True)
        box.addWidget(header)
        return box

    def make_controls(self, layout, body, b):
        panel = self.pane(layout, "Geometry & placement")
        panel.parentWidget().setFixedWidth(272)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        form = QWidget()
        scroll.setWidget(form)
        panel.addWidget(scroll)
        column = QVBoxLayout(form)
        column.setContentsMargins(10, 6, 10, 8)
        column.setSpacing(5)

        def heading(title):
            l = label(title)
            l.setProperty("minor", True)
            column.addWidget(l)

        heading("BORE TYPE")
        self.mode = QComboBox()
        self.mode.setAccessibleName("Bore type")
        for key, title in BORES.items():
            self.mode.addItem(title, key)
        self.mode.currentIndexChanged.connect(self.change_kind)
        column.addWidget(self.mode)
        self.side = QComboBox()
        self.side.setAccessibleName("Bevel side")
        for title, side in (("Entrance", "front"), ("Exit", "back"), ("Both faces", "both")):
            self.side.addItem(title, side)
        self.side.currentIndexChanged.connect(self.refresh)
        heading("DIMENSIONS   /   mm")
        a, c = b.stations[0][1], b.stations[-1][1]
        one_sided = a != c
        front = a > c
        side = "front" if front else "back"
        if self.kind == "knife" and not one_sided:
            side = "both"
        self.side.setCurrentIndex(self.side.findData(side))
        t = b.thickness
        r = min(value for z, value in b.stations)
        length = t
        if len(b.stations) > 2:
            length = (
                b.stations[1][0] - b.stations[0][0]
                if front
                else b.stations[-1][0] - b.stations[-2][0]
            )
        land = sum(
            zb - za for (za, ra), (zb, rb) in zip(b.stations, b.stations[1:]) if ra == rb == r
        )
        values = dict(
            outer=b.outer,
            thickness=t,
            bore=r,
            entrance=a,
            exit=c,
            mouth=max(a, c),
            length=length,
            land=land,
            edge=land,
        )
        for key, title in DIMENSIONS.items():
            caption = label(title)
            caption.setMinimumWidth(115)
            e = self.field(key, values[key], title + " in mm")
            column.addLayout(line(caption, e))
            self.rows[key] = (caption, e)
        self.side_title = label("Bevel side")
        self.side_title.setMinimumWidth(115)
        column.addLayout(line(self.side_title, self.side))
        self.advice = label("", "color:#465a6f;font-size:11px;padding:2px 0")
        self.advice.setWordWrap(True)
        column.addWidget(self.advice)
        heading("LOCAL ORIGIN   /   mm")

        def triple(keys, values):
            grid = QGridLayout()
            grid.setSpacing(4)
            for i, (k, v) in enumerate(zip(keys, values)):
                grid.addWidget(label(k), 0, i)
                grid.addWidget(self.field(k, v, k), 1, i)
                grid.setColumnStretch(i, 1)
            column.addLayout(grid)

        triple("XYZ", body.center)
        heading("ORIENTATION   /   degrees")
        triple(("Azimuth", "Elevation", "Roll"), (body.az, body.el, body.roll))
        self.normal = label("", "color:#173d75;font-weight:bold;padding:5px 0")
        column.addWidget(self.normal)
        order = label(
            "World Z → local −U → local +z.\nXYZ locates z = 0, even outside the solid.",
            "font-size:11px;color:#465a6f",
        )
        order.setWordWrap(True)
        column.addWidget(order)
        column.addStretch()

    def make_drawings(self, content):
        middle = self.pane(content, "Axial section   A–A     /     mm", 1)
        self.section = BaffleSection()
        middle.addWidget(self.section, 1)
        self.equal = QCheckBox("Equal scale")
        self.equal.toggled.connect(self.scale_section)
        self.flip = QPushButton("Reverse bore")
        self.flip.setToolTip(
            "Exchange entrance and exit about the axial midpoint. Keep the pose and axial range."
        )
        self.flip.clicked.connect(self.reverse)
        tools = line(self.equal, None, self.flip)
        tools.setContentsMargins(10, 6, 10, 6)
        middle.addLayout(tools)
        self.summary = label(
            "",
            "border-top:1px solid #d3d9e1;background:#edf3fa;color:#173d75;font-weight:bold;padding:9px",
        )
        self.summary.setAlignment(CENTER)
        middle.addWidget(self.summary)
        right = QVBoxLayout()
        right.setSpacing(8)
        content.addLayout(right)
        view = self.pane(right, "3D preview   /   local frame", 11)
        view.parentWidget().setFixedWidth(269)
        self.preview = BafflePreview()
        view.addWidget(self.preview, 1)
        angles = QHBoxLayout()
        angles.setContentsMargins(6, 5, 6, 6)
        angles.setSpacing(5)
        for caption, angle in (("Entrance", 0), ("Oblique", 53), ("Exit", 180)):
            button = QPushButton(caption)
            button.clicked.connect(lambda checked=False, a=angle: self.preview.orient(a))
            angles.addWidget(button)
        view.addLayout(angles)
        table = self.pane(right, "Bore stations   /   mm", 10)
        table.parentWidget().setFixedWidth(269)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Local z", "Radius"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(27)
        self.table.currentCellChanged.connect(self.focus_station)
        self.table.setMinimumHeight(98)
        table.addWidget(self.table, 1)
        self.insert = QPushButton("+ Station")
        self.remove = QPushButton("Remove")
        self.copy = QPushButton("Edit as custom profile")
        self.insert.clicked.connect(self.insert_station)
        self.remove.clicked.connect(self.delete_station)
        self.copy.clicked.connect(lambda: self.mode.setCurrentIndex(self.mode.findData("custom")))
        buttons = line(self.copy, self.insert, self.remove)
        buttons.setContentsMargins(6, 5, 6, 6)
        table.addLayout(buttons)

    def scale_section(self, value):
        self.section.equal = value
        self.section.update()

    def focus_station(self, i, *args):
        self.section.station = i
        self.section.update()
        self.remove.setEnabled(i >= 0 and self.table.rowCount() > 2)

    def set_stations(self, stations, editable):
        with QSignalBlocker(self.table):
            self.table.clearContents()
            self.table.setRowCount(len(stations))
            for i, row in enumerate(stations):
                for j, v in enumerate(row):
                    item = QTableWidgetItem(number_text(v))
                    item.setTextAlignment(CENTER)
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.table.setItem(i, j, item)
                    if editable:
                        e = StationField(self.table, v)
                        e.setAccessibleName(
                            f"Station {i+1} " + ("radius" if j else "axial coordinate")
                        )
                        e.textChanged.connect(self.refresh)
                        self.table.setCellWidget(i, j, e)
        self.focus_station(-1)

    def custom_rows(self):
        return tuple(
            tuple(self.number(self.table.cellWidget(i, j), f"Station {i+1}") for j in (0, 1))
            for i in range(self.table.rowCount())
        )

    def insert_station(self):
        if not self.draft:
            return
        rows = list(self.draft.optic.plate.profile.stations)
        i = self.table.currentRow()
        if i < 0:
            i = len(rows) - 2
        if i == len(rows) - 1:
            z, r = rows[i]
            rows.append((z + (z - rows[i - 1][0]), r))
        else:
            rows.insert(i + 1, tuple((a + b) / 2 for a, b in zip(rows[i], rows[i + 1])))
        self.set_stations(rows, True)
        self.table.setCurrentCell(i + 1, 0)
        self.table.cellWidget(i + 1, 0).setFocus()
        self.table.cellWidget(i + 1, 0).selectAll()
        self.refresh()

    def delete_station(self):
        i = self.table.currentRow()
        if i >= 0 and self.table.rowCount() > 2:
            self.table.removeRow(i)
            for row in range(i, self.table.rowCount()):
                for j, caption in enumerate(("axial coordinate", "radius")):
                    self.table.cellWidget(row, j).setAccessibleName(f"Station {row+1} {caption}")
            self.refresh()

    def select_fields(self):
        k = self.kind
        for key, pair in self.rows.items():
            visible = (
                key == "outer" or (key == "thickness" and k != "custom") or key in PARAMETERS[k]
            )
            for widget in pair:
                widget.setVisible(visible)
        for widget in (self.side, self.side_title):
            widget.setVisible(k in ("single", "knife"))
        self.side.model().item(2).setEnabled(k == "knife")
        self.insert.setVisible(k == "custom")
        self.remove.setVisible(k == "custom")
        self.copy.setVisible(k != "custom")
        self.advice.setText(
            {
                "plate": "Thickness 0 gives an annular sheet.",
                "cylinder": "Straight bore with a positive thickness.",
                "cone": "Entrance is at minimum z. Reverse to swap radii.",
                "single": "Bevel length runs parallel to the local axis.",
                "double": "The two bevels share the length outside the central land equally.",
                "knife": "Edge thickness is the finite axial land at the minimum radius.",
                "custom": "Edit the station table in increasing z. Each radius must lie inside the outer wall.",
            }[k]
        )

    def change_kind(self):
        if self.loading:
            return
        old = self.last_valid
        self.loading = True
        self.kind = k = self.mode.currentData()
        if old is not None:
            if k == "custom":
                self.set_stations(old.stations, True)
            else:
                r = min(v for _, v in old.stations)
                t = old.thickness or 4.0
                a, c = old.stations[0][1], old.stations[-1][1]
                mouth = min(r * 2, (r + old.outer) / 2)
                values = dict(
                    thickness=t,
                    bore=r,
                    entrance=a if k == "cone" or a > r else mouth,
                    exit=c if c > r or k == "cone" and a != c else mouth,
                    mouth=max(a, c) if a != c else mouth,
                    length=t / 4,
                    land=t / 8,
                    edge=t / 40,
                )
                self.side.setCurrentIndex(2 if k == "knife" else int(a <= c))
                for key, v in values.items():
                    self.fields[key].setText(number_text(v))
        self.select_fields()
        self.loading = False
        self.refresh()

    def reverse(self):
        b = self.section.body
        if not self.draft:
            return
        self.loading = True
        if self.kind == "custom":
            start, end = b.stations[0][0], b.stations[-1][0]
            rows = [(math.fsum((start, end, -z)), r) for z, r in reversed(b.stations)]
            self.set_stations(rows, True)
        elif self.kind in ("single", "knife"):
            self.side.setCurrentIndex(1 - self.side.currentIndex())
        else:
            a, c = self.fields["entrance"], self.fields["exit"]
            left, right = a.text(), c.text()
            a.setText(right)
            c.setText(left)
        self.loading = False
        self.refresh()

    @staticmethod
    def number(field, key):
        try:
            v = float(field.text())
            if not math.isfinite(v):
                raise ValueError
            return v
        except ValueError:
            raise ValueError(f"{key} must be a finite number.") from None

    def value(self):
        name = self.fields["name"].text().strip()
        if not name or len(name) > 80 or name in self.other_names:
            raise ValueError("Use a unique component name of 1 to 80 characters.")
        obj = self.original.optic

        def value(key):
            return self.number(self.fields[key], DIMENSIONS.get(key, key))

        placement = dict(
            name=obj.plate.name,
            center=tuple(value(k) for k in "XYZ"),
            az=value("Azimuth"),
            el=value("Elevation"),
            roll=value("Roll"),
        )
        if self.kind == "plate" and abs(placement["el"]) > 90:
            raise ValueError("Plate elevation must be between −90° and +90°.")
        keys = ["outer", *PARAMETERS[self.kind]]
        if self.kind != "custom":
            keys.append("thickness")
        dimensions = {key: value(key) for key in keys}
        stations = self.custom_rows() if self.kind == "custom" else ()
        body = baffle_body(self.kind, dimensions, self.side.currentData(), stations, placement)
        if isinstance(body, Plate) and isinstance(obj.plate, Plate):
            # Plate snapshots retain JSON integers. Preserve the representation
            # of untouched fields so editing one dimension changes only that key.
            changes = {
                k: getattr(body, k)
                for k in ("center", "az", "el", "roll", "outer", "hole", "thickness")
                if getattr(body, k) != getattr(obj.plate, k)
            }
            body = replace(obj.plate, **changes)
        return replace(
            self.original,
            name=name,
            optic=replace(obj, plate=body),
            baffle_kind=None if self.kind in ("plate", "custom") else self.kind,
        )

    def refresh(self):
        if self.loading:
            return
        try:
            self.draft = self.value()
        except (ValueError, OverflowError) as error:
            self.draft = None
            self.feedback.setStyleSheet("color:#a82020;font-weight:bold")
            self.feedback.setText(str(error))
            self.summary.setText("Invalid dimensions   /   Preview unavailable")
            if self.kind != "custom":
                self.set_stations((), False)
            self.normal.setText("")
            b = None
        else:
            obj = self.draft.optic.plate
            b = BaffleDisplay.of(obj)
            self.last_valid = b
            self.mode.model().item(self.mode.findData("custom")).setEnabled(bool(b.thickness))
            self.normal.setText("N     " + "     ".join(f"{v: .4f}" for v in obj.axes[:, 2]))
            if self.kind != "custom":
                self.set_stations(b.stations, False)
            off_center = b.stations[0][0] != -b.stations[-1][0]
            self.mode.setEnabled(not off_center)
            self.feedback.setStyleSheet("color:#334e69")
            self.feedback.setText(
                "Off-center stations retained. Edit z directly. Centered presets are unavailable."
                if off_center
                else "Draft only. Applying changes updates the optical scene and clears previous results."
            )
            self.summary.setText(
                f"Entrance R {b.stations[0][1]:.6g}     →     Exit R {b.stations[-1][1]:.6g}     ·     {b.thickness:.6g} mm thick"
            )
        for widget in (self.preview, self.section):
            widget.body = b
            widget.update()
        self.save.setEnabled(bool(b))
        self.insert.setEnabled(bool(b) and self.table.rowCount() < 256)
        self.copy.setEnabled(bool(b and b.thickness))
        self.flip.setEnabled(
            bool(b)
            and (
                self.kind in ("custom", "cone", "double", "single")
                or self.kind == "knife"
                and self.side.currentData() != "both"
            )
        )

    def accept(self):
        self.refresh()
        if self.draft:
            super().accept()
