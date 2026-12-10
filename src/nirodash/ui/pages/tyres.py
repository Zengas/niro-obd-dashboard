"""Tyres tab (mockup 6): six key figures, car drawing with each tyre, limits and session min/max."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.thresholds import THRESHOLDS, status
from nirodash.ui.viz import CarSketch, StatTile
from nirodash.ui.widgets import Card, KeyValueGrid, side_column, styled

WHEELS = ("fl", "fr", "rl", "rr")


class TyresPage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        self.t_wheel = {w: StatTile() for w in WHEELS}
        self.t_diff, self.t_ext = StatTile(), StatTile()
        for col, t in enumerate([*self.t_wheel.values(), self.t_diff, self.t_ext]):
            self.place(t, 0, col)
        self.card = Card()
        self.hint = styled(QLabel(""), "sectionHint")
        self.card.header.addWidget(self.hint)
        self.car = CarSketch("tyres")
        self.car.status_fn = lambda v: status("tyre_bar", v)
        self.card.body.addWidget(self.car)
        self.place(self.card, 1, 0, 4)
        self.limits_card, self.session_card, self.note_card = Card(), Card(), Card()
        self.kv_limits, self.kv_session = KeyValueGrid(), KeyValueGrid()
        for k in ("warn", "crit"):
            self.kv_limits.add(k, "")
        for k in ("min", "max"):
            self.kv_session.add(k, "")
        self.limits_card.body.addWidget(self.kv_limits)
        self.session_card.body.addWidget(self.kv_session)
        self.session_note = styled(QLabel(""), "muted")
        self.session_note.setWordWrap(True)
        self.session_card.body.addWidget(self.session_note)
        self.note = styled(QLabel(""), "muted")
        self.note.setWordWrap(True)
        self.note_card.body.addWidget(self.note)
        self.note_card.body.addStretch(1)
        self.place(side_column(self.limits_card, self.session_card, self.note_card), 1, 4, 2)
        self.end_rows(2)
        self.pmin: float | None = None
        self.pmax: float | None = None
        self.retranslate()

    def retranslate(self) -> None:
        for w, t in self.t_wheel.items():
            t.title.setText(tr(f"tyr.{w}"))
        self.t_diff.title.setText(tr("tyr.diff"))
        self.t_ext.title.setText(tr("clm.ambient"))
        self.card.set_title(tr("tyr.title"))
        self.hint.setText(tr("tyr.hint"))
        self.limits_card.set_title(tr("tyr.limits"))
        self.kv_limits.set_key("warn", tr("tyr.limit_warn"))
        self.kv_limits.set_key("crit", tr("tyr.limit_crit"))
        wl, cl, wh, ch = THRESHOLDS["tyre_bar"]
        self.kv_limits.set("warn", tr("tyr.limit_val", lo=fmt.num(wl, 1), hi=fmt.num(wh, 1)))
        self.kv_limits.set("crit", tr("tyr.limit_val", lo=fmt.num(cl, 1), hi=fmt.num(ch, 1)))
        self.session_card.set_title(tr("tyr.session"))
        self.kv_session.set_key("min", tr("tyr.pmin"))
        self.kv_session.set_key("max", tr("tyr.pmax"))
        self.session_note.setText(tr("tyr.warm_note"))
        self.note.setText(tr("tyr.note"))
        self.car.front = tr("tyr.front")
        self.car.ext_label = tr("clm.ambient")
        self.car.wheel_names = {w: tr(f"tyr.{w}") for w in WHEELS}
        self.car.update()
        super().retranslate()

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        v = s.values
        tip = self.unverified_tip()
        pres = {w: v.get(f"tp_{w}") for w in WHEELS}
        for w in WHEELS:
            p = pres[w]
            self.t_wheel[w].set(fmt.num(p, 2), "bar", f"{fmt.num(v.get(f'tt_{w}'), 0)} °C ○", status("tyre_bar", p),
                                self.verified(f"tp_{w}"), tip)
        known = [p for p in pres.values() if isinstance(p, (int, float))]
        if known:
            self.pmin = min([*known, self.pmin] if self.pmin is not None else known)
            self.pmax = max([*known, self.pmax] if self.pmax is not None else known)
        self.t_diff.set(fmt.num(max(known) - min(known) if len(known) == 4 else None, 2), "bar", tr("tyr.diff_sub"))
        amb = v.get("ambient_t")
        self.t_ext.set(fmt.num(amb, 1), "°C", tr("clm.ext_sub"), verified=self.verified("ambient_t"), unverified_tip=tip)
        self.kv_session.set("min", f"{fmt.num(self.pmin, 2)} bar")
        self.kv_session.set("max", f"{fmt.num(self.pmax, 2)} bar")
        self.car.exterior = (f"{fmt.num(amb, 1)} °C", "")
        self.car.data = {w: (pres[w], v.get(f"tt_{w}")) for w in WHEELS}
        self.car.update()
