"""Tyres tab: TPMS pressure/temperature per wheel on a top-view car outline."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.thresholds import status
from nirodash.ui.viz import palette
from nirodash.ui.widgets import Card, styled

WHEELS = ("fl", "fr", "rl", "rr")


class CarTyres(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.data: dict[str, tuple[float | None, float | None]] = {w: (None, None) for w in WHEELS}
        self.setMinimumHeight(420)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(self, data) -> None:
        self.data = data
        self.update()

    def paintEvent(self, _e) -> None:  # noqa: N802
        pal = palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        car_w, car_h = min(220, w * 0.28), min(h * 0.86, 420)
        cx, cy = w / 2, h / 2
        body = QRectF(cx - car_w / 2, cy - car_h / 2, car_w, car_h)
        p.setPen(QPen(QColor(pal.border), 2))
        p.setBrush(QColor(pal.surface2))
        p.drawRoundedRect(body, car_w * 0.35, car_w * 0.35)
        p.setBrush(QColor(pal.surface))
        p.drawRoundedRect(QRectF(body.left() + car_w * 0.14, body.top() + car_h * 0.22, car_w * 0.72, car_h * 0.16), 10, 10)
        p.drawRoundedRect(QRectF(body.left() + car_w * 0.14, body.bottom() - car_h * 0.30, car_w * 0.72, car_h * 0.12), 10, 10)
        p.setPen(QColor(pal.muted))
        p.drawText(QRectF(body.left(), body.top() - 26, car_w, 22), Qt.AlignmentFlag.AlignCenter, tr("tyr.front"))
        tw, th = car_w * 0.22, car_h * 0.2
        boxes = {
            "fl": (body.left() - tw * 0.55, body.top() + car_h * 0.12, -1),
            "fr": (body.right() - tw * 0.45, body.top() + car_h * 0.12, 1),
            "rl": (body.left() - tw * 0.55, body.bottom() - car_h * 0.12 - th, -1),
            "rr": (body.right() - tw * 0.45, body.bottom() - car_h * 0.12 - th, 1),
        }
        big = QFont(self.font())
        big.setPointSizeF(self.font().pointSizeF() * 2.0)
        big.setWeight(QFont.Weight.DemiBold)
        small = QFont(self.font())
        for key, (x, y, side) in boxes.items():
            pres, temp = self.data.get(key, (None, None))
            st = status("tyre_bar", pres)
            col = QColor({"warn": pal.warn, "crit": pal.crit}.get(st, pal.accent))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col if pres is not None else QColor(pal.border))
            p.drawRoundedRect(QRectF(x, y, tw, th), 8, 8)
            label_w = min(220, (w - car_w) / 2 - tw - 30)
            lx = x - label_w - 16 if side < 0 else x + tw + 16
            p.setPen(QColor(pal.text))
            p.setFont(big)
            align = (Qt.AlignmentFlag.AlignRight if side < 0 else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
            p.drawText(QRectF(lx, y, label_w, th * 0.6), align, f"{fmt.num(pres, 2)} bar")
            p.setFont(small)
            p.setPen(QColor(pal.muted))
            p.drawText(QRectF(lx, y + th * 0.55, label_w, th * 0.45), align,
                       f"{tr('tyr.' + key)} · {fmt.num(temp, 0)} °C ○")
        p.end()


class TyresPage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        self.card = Card()
        self.hint = styled(QLabel(""), "sectionHint")
        self.card.header.addWidget(self.hint)
        self.car = CarTyres()
        self.card.body.addWidget(self.car)
        self.note = styled(QLabel(""), "muted")
        self.note.setWordWrap(True)
        self.card.body.addWidget(self.note)
        self.grid.addWidget(self.card, 0, 0)
        self.grid.setRowStretch(1, 1)
        self.retranslate()

    def retranslate(self) -> None:
        self.card.set_title(tr("tyr.title"))
        self.hint.setText(tr("tyr.hint"))
        self.note.setText(tr("tyr.note"))
        super().retranslate()

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        v = s.values
        self.car.set_data({w: (v.get(f"tp_{w}"), v.get(f"tt_{w}")) for w in WHEELS})
