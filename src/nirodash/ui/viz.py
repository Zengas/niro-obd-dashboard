"""Data widgets: stat tile, heat-map grid (cells / temperature sensors), live trend chart."""

from __future__ import annotations

import time
from collections import deque

import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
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
        lay.setContentsMargins(16, 12, 16, 14)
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
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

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
