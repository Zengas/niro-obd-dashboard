"""Data widgets: stat tile, heat-map grid (cells / temperature sensors), live trend chart."""

from __future__ import annotations

import time
from collections import deque

import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from nirodash.ui.theme import DARK, Palette
from nirodash.ui.widgets import set_status, styled

_palette: Palette = DARK


def set_viz_palette(p: Palette) -> None:
    global _palette
    _palette = p


def palette() -> Palette:
    return _palette


# ---------------------------------------------------------------- stat tile
class StatTile(QFrame):
    """Card with a title, a large value + unit, a sub-line and a status colour.

    Unverified values get a hollow dot marker with an explanatory tooltip.
    """

    def __init__(self, title: str = "", big: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        styled(self, "card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(2)
        top = QHBoxLayout()
        self.title = styled(QLabel(title), "key")
        self.title.setWordWrap(True)
        self.marker = styled(QLabel(""), "key")
        top.addWidget(self.title)
        top.addStretch(1)
        top.addWidget(self.marker)
        lay.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.value = styled(QLabel("—"), "heroValue" if big else "bigValue")
        self.unit = styled(QLabel(""), "unit")
        row.addWidget(self.value, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self.unit, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        lay.addLayout(row)
        self.sub = styled(QLabel(""), "muted")
        self.sub.setWordWrap(True)
        lay.addWidget(self.sub)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        lay.addStretch(1)

    def set(self, value: str, unit: str = "", sub: str | None = None, status: str = "",
            verified: bool = True, unverified_tip: str = "") -> None:
        self.value.setText(value)
        self.unit.setText(unit)
        if sub is not None:
            self.sub.setText(sub)
        set_status(self.value, status)
        self.marker.setText("" if verified else "○")
        self.marker.setToolTip("" if verified else unverified_tip)


# ---------------------------------------------------------------- heat grid
def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


class HeatGrid(QWidget):
    """Grid of numbered cells coloured on a single-hue sequential ramp.

    The highest and lowest values are ringed and marked ▲ / ▼. Hover shows a
    tooltip. ``min_span`` keeps tiny spreads (e.g. 20 mV) from looking dramatic.
    """

    def __init__(self, cols: int, count: int, unit: str, decimals: int, min_span: float,
                 label_fmt: str = "{n}", parent: QWidget | None = None):
        super().__init__(parent)
        self.cols, self.count, self.unit, self.decimals = cols, count, unit, decimals
        self.min_span = min_span
        self.gap_s = 15.0          # seconds without data before the line is broken
        self.label_fmt = label_fmt
        self.values: dict[int, float] = {}
        self.tip_fmt = "{n}: {v}"
        self.value_fmt = None   # callable(v) -> str for in-cell text; None = number only on hover
        self.preferred_max: int | None = None   # 0-based index reported by the ECU (used when values tie)
        self.preferred_min: int | None = None
        self.setMouseTracking(True)
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:  # noqa: N802
        rows = -(-self.count // self.cols)
        return QSize(self.cols * 48, rows * 34)

    def set_values(self, values: dict[int, float], count: int | None = None) -> None:
        self.values = dict(values)
        if count:
            self.count = count
        self.update()

    def _geometry(self):
        rows = -(-self.count // self.cols)
        gap = 3
        w = (self.width() - gap * (self.cols - 1)) / self.cols
        h = min(46.0, (self.height() - gap * (rows - 1)) / max(rows, 1))
        return rows, gap, w, h

    def _cell_rect(self, i: int) -> QRectF:
        _rows, gap, w, h = self._geometry()
        r, c = divmod(i, self.cols)
        return QRectF(c * (w + gap), r * (h + gap), w, h)

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = palette()
        lo_c, hi_c = QColor(pal.surface2), QColor(pal.accent)
        lo_c = _mix(lo_c, hi_c, 0.15)
        vals = [v for v in self.values.values()]
        vmin = min(vals) if vals else 0.0
        vmax = max(vals) if vals else 1.0
        span = max(vmax - vmin, self.min_span)
        base = (vmin + vmax) / 2 - span / 2
        imax = max(self.values, key=self.values.get) if vals else -1
        imin = min(self.values, key=self.values.get) if vals else -1
        if self.preferred_max in self.values and self.values[self.preferred_max] == vmax:
            imax = self.preferred_max
        if self.preferred_min in self.values and self.values[self.preferred_min] == vmin:
            imin = self.preferred_min
        f = QFont(self.font())
        f.setPointSizeF(max(6.5, self.font().pointSizeF() * 0.78))
        p.setFont(f)
        for i in range(self.count):
            rect = self._cell_rect(i)
            v = self.values.get(i)
            if v is None:
                fill = QColor(pal.surface2)
            else:
                fill = _mix(lo_c, hi_c, (v - base) / span)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(rect, 4, 4)
            if i in (imax, imin) and imax != imin:
                p.setPen(QPen(QColor(pal.text), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 4, 4)
            lum = 0.299 * fill.red() + 0.587 * fill.green() + 0.114 * fill.blue()
            p.setPen(QColor("#0B0F14") if lum > 140 else QColor(pal.text))
            label = self.label_fmt.format(n=i + 1)
            if v is not None and self.value_fmt and rect.width() > 52:
                label = f"{label}\n{self.value_fmt(v)}"
            if i == imax and imax != imin:
                label = "▲ " + label
            elif i == imin and imax != imin:
                label = "▼ " + label
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        p.end()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        pos: QPointF = e.position()
        for i in range(self.count):
            if self._cell_rect(i).contains(pos):
                v = self.values.get(i)
                txt = self.tip_fmt.format(n=i + 1, v="—" if v is None else f"{v:.{self.decimals}f} {self.unit}")
                QToolTip.showText(e.globalPosition().toPoint(), txt, self)
                return
        QToolTip.hideText()


# ---------------------------------------------------------------- trend chart
class TimeAxis(pg.AxisItem):
    """Seconds-ago axis with whole-minute ticks."""

    def tickValues(self, minVal, maxVal, size):  # noqa: N802
        span = maxVal - minVal
        step = 60 if span <= 660 else 120 if span <= 1200 else 300
        first = -int(-minVal // step) * step
        return [(step, [float(x) for x in range(int(first), 1, step)])]

    def tickStrings(self, values, scale, spacing):  # noqa: N802
        return ["0" if v > -1 else f"−{round(-v / 60)} min" for v in values]


class TrendChart(QWidget):
    """Single-series live line (2 px) over the last ``window_s`` seconds, with a zero line and hover readout."""

    def __init__(self, unit: str, window_s: float = 600, decimals: int = 1, zero_line: bool = True,
                 min_span: float = 1.0, parent: QWidget | None = None):
        super().__init__(parent)
        self.unit, self.window_s, self.decimals = unit, window_s, decimals
        self.min_span = min_span
        self.gap_s = 15.0          # seconds without data before the line is broken
        self.data: deque[tuple[float, float]] = deque(maxlen=4000)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.plot = pg.PlotWidget(axisItems={"bottom": TimeAxis(orientation="bottom")})
        self.plot.setMenuEnabled(False)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.hideButtons()
        self.plot.setMinimumHeight(150)
        self.plot.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay.addWidget(self.plot)
        self.curve = self.plot.plot([], [])
        self.zero = pg.InfiniteLine(pos=0, angle=0) if zero_line else None
        if self.zero:
            self.plot.addItem(self.zero)
        self.vline = pg.InfiniteLine(angle=90)
        self.vline.hide()
        self.plot.addItem(self.vline)
        self.readout = pg.TextItem(anchor=(0, 1))
        self.readout.hide()
        self.plot.addItem(self.readout)
        self.plot.scene().sigMouseMoved.connect(self._hover)
        self.apply_palette()

    def sizeHint(self) -> QSize:  # noqa: N802 - ask only for the minimum height; rows size from their content
        return QSize(400, max(self.minimumHeight(), 150))

    def apply_palette(self) -> None:
        pal = palette()
        self.plot.setBackground(pal.surface)
        for ax in ("left", "bottom"):
            a = self.plot.getAxis(ax)
            a.setPen(pg.mkPen(pal.chart_grid))
            a.setTextPen(pg.mkPen(pal.muted))
        self.plot.showGrid(x=False, y=True, alpha=0.25)
        self.curve.setPen(pg.mkPen(pal.accent, width=2))
        if self.zero:
            self.zero.setPen(pg.mkPen(pal.muted, width=1, style=Qt.PenStyle.DashLine))
        self.vline.setPen(pg.mkPen(pal.muted, width=1))
        self.readout.setColor(pal.text)

    def add(self, value: float, t: float | None = None) -> None:
        self.data.append((t or time.monotonic(), float(value)))
        self.redraw()

    def redraw(self) -> None:
        if not self.data:
            return
        now = time.monotonic()
        pts = [(t - now, v) for t, v in self.data if now - t <= self.window_s]
        if not pts:
            return
        xs, ys = zip(*pts)
        # Break the line where samples are missing (e.g. car OFF), instead of drawing a slope.
        gx, gy = [xs[0]], [ys[0]]
        for (x0, _y0), (x1, y1) in zip(pts, pts[1:]):
            if x1 - x0 > self.gap_s:
                gx.append(x0 + 0.001)
                gy.append(float("nan"))
            gx.append(x1)
            gy.append(y1)
        self.curve.setData(gx, gy, connect="finite")
        self.plot.setXRange(-self.window_s, 0, padding=0.01)
        lo, hi = min(ys), max(ys)
        if self.zero is not None:
            lo, hi = min(lo, 0.0), max(hi, 0.0)
        if hi - lo < self.min_span:
            mid = (hi + lo) / 2
            lo, hi = mid - self.min_span / 2, mid + self.min_span / 2
            if self.zero is not None and lo > 0:
                lo, hi = 0.0, self.min_span
        pad = (hi - lo) * 0.08
        self.plot.setYRange(lo - pad, hi + pad, padding=0)

    def _hover(self, pos) -> None:
        vb = self.plot.getViewBox()
        if not self.plot.sceneBoundingRect().contains(pos) or not self.data:
            self.vline.hide()
            self.readout.hide()
            return
        x = vb.mapSceneToView(pos).x()
        now = time.monotonic()
        nearest = min(self.data, key=lambda tv: abs((tv[0] - now) - x))
        nx = nearest[0] - now
        self.vline.setPos(nx)
        self.vline.show()
        self.readout.setText(f"{nearest[1]:.{self.decimals}f} {self.unit}  ({-nx:.0f} s)")
        self.readout.setPos(nx, nearest[1])
        self.readout.show()


# ---------------------------------------------------------------- ring gauge (mockup 6)
class RingGauge(QWidget):
    """Large ring: value arc (full circle, or 270° speedometer) + optional inner arc, text in the centre."""

    def __init__(self, speedo: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.speedo = speedo
        self.pct = 0.0
        self.color = None
        self.arc_pct = None
        self.arc_color = None
        self.label = self.value = self.unit = self.sub = self.sub2 = ""
        self.sub2_color = None
        self.setMinimumSize(260, 290)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(320, 300)

    def set(self, pct, value: str, unit: str = "", label: str | None = None, sub: str = "", sub2: str = "",
            sub2_color: str | None = None, arc_pct=None, arc_color: str | None = None, color: str | None = None) -> None:
        self.pct = max(0.0, min(1.0, pct)) if isinstance(pct, (int, float)) else 0.0
        self.value, self.unit, self.sub, self.sub2 = value, unit, sub, sub2
        if label is not None:
            self.label = label
        self.sub2_color, self.color = sub2_color, color
        self.arc_pct = max(0.0, min(1.0, arc_pct)) if isinstance(arc_pct, (int, float)) else None
        self.arc_color = arc_color
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        pal = palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height()) - 8
        thick = max(10.0, side * 0.053)
        r = QRectF((self.width() - side) / 2 + thick / 2, (self.height() - side) / 2 + thick / 2, side - thick, side - thick)
        start, span = (225 * 16, -270 * 16) if self.speedo else (90 * 16, -360 * 16)
        p.setPen(QPen(QColor(pal.surface2), thick, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap if self.speedo else Qt.PenCapStyle.FlatCap))
        p.drawArc(r, start, span)
        if self.pct > 0:
            p.setPen(QPen(QColor(self.color or pal.accent), thick, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, start, int(span * self.pct))
        if self.arc_pct is not None:
            inner_t = thick * 0.45
            ir = r.adjusted(thick * 1.6, thick * 1.6, -thick * 1.6, -thick * 1.6)
            p.setPen(QPen(QColor(pal.surface2), inner_t))
            p.drawArc(ir, 90 * 16, -360 * 16)
            if self.arc_pct > 0:
                p.setPen(QPen(QColor(self.arc_color or pal.warn), inner_t, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(ir, 90 * 16, int(-360 * 16 * self.arc_pct))
        # centre text
        base = self.font().pointSizeF()
        lines = [(self.label, base, pal.muted, False), (self.value + self.unit, base * max(2.6, side / 95), pal.text, True),
                 (self.sub, base, pal.muted, False)]
        if self.sub2:
            lines.append((self.sub2, base * 1.7, self.sub2_color or pal.text, True))
        metrics = []
        for text, size, color, bold in lines:
            f = QFont(self.font())
            f.setPointSizeF(size)
            f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
            metrics.append((text, f, color, QFontMetricsF(f).height()))
        total = sum(m[3] for m in metrics) + 4 * (len(metrics) - 1)
        y = self.height() / 2 - total / 2
        for text, f, color, h in metrics:
            p.setFont(f)
            p.setPen(QColor(color))
            p.drawText(QRectF(0, y, self.width(), h), Qt.AlignmentFlag.AlignCenter, text)
            y += h + 4
        p.end()


class RingCard(QFrame):
    """A card holding only a RingGauge."""

    def __init__(self, speedo: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        styled(self, "card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        self.gauge = RingGauge(speedo)
        lay.addWidget(self.gauge)


# ---------------------------------------------------------------- car drawing (Pneus / Climatização)
class CarSketch(QWidget):
    """Top view of the car (same proportions as mockup 6) with an 'Exterior' box.

    mode "tyres": pressures beside each wheel (self.data = {fl: (bar, °C), ...}).
    mode "climate": temperature tags joined to the car by leader lines (self.tags).
    """

    WHEELS = ("fl", "fr", "rl", "rr")

    def __init__(self, mode: str = "tyres", parent: QWidget | None = None):
        super().__init__(parent)
        self.mode = mode
        self.data: dict[str, tuple[float | None, float | None]] = {w: (None, None) for w in self.WHEELS}
        self.exterior: tuple[str, str] = ("—", "")       # value text, sub text
        self.ext_label = "Exterior"
        self.front = "FRENTE"
        self.wheel_names = {w: w.upper() for w in self.WHEELS}
        self.cabin: tuple[str, str] = ("", "—")             # label, value (climate mode)
        self.tags: list[tuple[str, int, str, str, int]] = []  # side, y, label, value, dot_x
        self.status_fn = None
        self.setMinimumHeight(440)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def _font(self, scale: float, bold: bool = False) -> QFont:
        f = QFont(self.font())
        f.setPointSizeF(self.font().pointSizeF() * scale)
        f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        return f

    def _label(self, p, side: str, cx: float, y: float, value: str, label: str) -> None:
        pal = palette()
        w = 220
        x = cx - 148 - w if side == "l" else cx + 148
        align = (Qt.AlignmentFlag.AlignRight if side == "l" else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignTop
        p.setFont(self._font(2.0, True))
        p.setPen(QColor(pal.text))
        p.drawText(QRectF(x, y, w, 40), align, value)
        p.setFont(self._font(1.0))
        p.setPen(QColor(pal.muted))
        p.drawText(QRectF(x, y + 38, w, 22), align, label)

    def paintEvent(self, _e) -> None:  # noqa: N802
        pal = palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() / 2
        top = 40 + max(0.0, (self.height() - 440) / 2)
        # exterior box
        box = QRectF(0, top - 32, 128, 80)
        p.setPen(QPen(QColor(pal.border), 1))
        p.setBrush(QColor(pal.surface2))
        p.drawRoundedRect(box, 12, 12)
        p.setPen(QColor(pal.muted))
        p.setFont(self._font(0.85))
        p.drawText(box.adjusted(14, 8, -8, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self.ext_label)
        p.setPen(QColor(pal.text))
        p.setFont(self._font(1.8, True))
        p.drawText(box.adjusted(14, 24, -8, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self.exterior[0])
        p.setPen(QColor(pal.muted))
        p.setFont(self._font(0.85))
        p.drawText(box.adjusted(14, 56, -8, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self.exterior[1])
        p.drawText(QRectF(cx - 60, top - 28, 120, 20), Qt.AlignmentFlag.AlignCenter, self.front)
        # body
        body = QRectF(cx - 100, top, 200, 370)
        p.setPen(QPen(QColor(pal.border), 2))
        p.setBrush(QColor(pal.surface2))
        path = QPainterPath()
        path.addRoundedRect(body, 90, 80)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal.bg))
        p.drawRoundedRect(QRectF(cx - 74, top + 70, 148, 56), 14, 14)
        p.drawRoundedRect(QRectF(cx - 70, top + 282, 140, 44), 14, 14)
        if self.mode == "climate":
            cab = QRectF(cx - 82, top + 134, 164, 140)
            p.setPen(QPen(QColor("#5A3A1A"), 1))
            p.setBrush(QColor("#2A1F17") if pal.name == "dark" else QColor("#F6E7D8"))
            p.drawRoundedRect(cab, 14, 14)
            p.setPen(QColor(pal.muted))
            p.setFont(self._font(0.85))
            p.drawText(cab.adjusted(0, 36, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.cabin[0])
            p.setPen(QColor(pal.text))
            p.setFont(self._font(2.4, True))
            p.drawText(cab.adjusted(0, 56, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.cabin[1])
        # leader lines (behind the wheels)
        if self.mode == "climate":
            p.setPen(QPen(QColor(pal.border), 1))
            for side, y, _label, _val, dx in self.tags:
                ly = top - 40 + y + 22
                x1, x2 = (cx + dx, cx + 140) if side == "r" else (cx - 140, cx + dx)
                p.drawLine(QPointF(x1, ly), QPointF(x2, ly))
        # wheels
        for key, (wx, wy) in zip(self.WHEELS, ((-128, 50), (82, 50), (-128, 240), (82, 240))):
            col = QColor(pal.border)
            if self.mode == "tyres":
                pres = self.data.get(key, (None, None))[0]
                st = self.status_fn(pres) if (self.status_fn and pres is not None) else ""
                col = QColor({"warn": pal.warn, "crit": pal.crit}.get(st, pal.accent)) if pres is not None else QColor(pal.border)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(cx + wx, top + wy, 46, 96), 12, 12)
        if self.mode == "tyres":
            from nirodash.ui import fmt

            for key, side, y in (("fl", "l", 64), ("fr", "r", 64), ("rl", "l", 254), ("rr", "r", 254)):
                pres, temp = self.data.get(key, (None, None))
                self._label(p, side, cx, top + y, f"{fmt.num(pres, 2)} bar", f"{self.wheel_names[key]} · {fmt.num(temp, 0)} °C ○")
        else:
            for side, y, label, val, dx in self.tags:
                ly = top - 40 + y
                p.setPen(QPen(QColor(pal.surface), 2))
                p.setBrush(QColor(pal.warn))
                p.drawEllipse(QPointF(cx + dx, ly + 22), 5, 5)
                self._label(p, side, cx, ly, val, label)
        p.end()
