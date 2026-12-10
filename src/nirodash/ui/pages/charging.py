"""Charging tab (mockup 6): status band, SOC ring, power-vs-SOC curve, charger/session/lifetime cards."""

from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QLabel

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.viz import RingCard, StatTile, TrendChart, palette
from nirodash.ui.widgets import Card, KeyValueGrid, styled

USABLE_KWH_NOMINAL = 64.8     # Kia spec for the 2nd-gen Niro EV pack; used only for the time estimate


class ChargingPage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        self.t_state, self.t_eta, self.t_ac = StatTile(), StatTile(), StatTile()
        self.place(self.t_state, 0, 0, 2)
        self.place(self.t_eta, 0, 2, 2)
        self.place(self.t_ac, 0, 4, 2)
        self.ring = RingCard()
        self.place(self.ring, 1, 0, 2)
        self.curve_card = Card()
        self.curve_hint = styled(QLabel(""), "sectionHint")
        self.curve_card.header.addWidget(self.curve_hint)
        self.curve = pg.PlotWidget()
        self.curve.setMenuEnabled(False)
        self.curve.setMouseEnabled(x=False, y=False)
        self.curve.hideButtons()
        self.curve.setMinimumHeight(230)
        self.curve.sizeHint = lambda: QSize(400, 230)
        self.curve_line = self.curve.plot([], [], pen=None, symbol="o", symbolSize=5)
        self.curve_card.body.addWidget(self.curve)
        self.place(self.curve_card, 1, 2, 4)

        self.charger_card, self.session_card, self.life_card = Card(), Card(), Card()
        self.kv_charger, self.kv_session, self.kv_life = KeyValueGrid(), KeyValueGrid(), KeyValueGrid()
        for k in ("cpower", "cp", "evse", "relay"):
            self.kv_charger.add(k, "")
        for k in ("power", "added", "inlet", "plug"):
            self.kv_session.add(k, "")
        for k in ("ac", "dc", "total", "cycles"):
            self.kv_life.add(k, "")
        for col, (card, kv) in enumerate(((self.charger_card, self.kv_charger), (self.session_card, self.kv_session),
                                          (self.life_card, self.kv_life))):
            card.body.addWidget(kv)
            card.body.addStretch(1)
            self.place(card, 2, col * 2, 2)

        self.time_card = Card()
        self.chart = TrendChart("kW", window_s=1800, decimals=1, min_span=4)
        self.chart.setMinimumHeight(170)
        self.time_card.body.addWidget(self.chart)
        self.place(self.time_card, 3, 0, 6)
        self.end_rows(4)
        self.points: list[tuple[float, float]] = []
        self.apply_palette()
        self.retranslate()

    def apply_palette(self) -> None:
        pal = palette()
        self.curve.setBackground(pal.surface)
        for ax in ("left", "bottom"):
            a = self.curve.getAxis(ax)
            a.setPen(pg.mkPen(pal.chart_grid))
            a.setTextPen(pg.mkPen(pal.muted))
        self.curve.showGrid(x=True, y=True, alpha=0.2)
        self.curve_line.setSymbolBrush(pal.accent)
        self.curve_line.setSymbolPen(pal.surface)
        self.chart.apply_palette()

    def retranslate(self) -> None:
        self.t_state.title.setText(tr("chg.state"))
        self.t_eta.title.setText(tr("chg.eta"))
        self.t_ac.title.setText(tr("chg.ac_current"))
        self.curve_card.set_title(tr("chg.curve"))
        self.curve_hint.setText(tr("chg.curve_hint"))
        self.curve.setLabel("bottom", "SOC %")
        self.curve.setLabel("left", "kW")
        self.charger_card.set_title(tr("chg.card.charger"))
        self.session_card.set_title(tr("chg.card.session"))
        self.life_card.set_title(tr("chg.card.life"))
        for kv, prefix in ((self.kv_charger, "chg.k."), (self.kv_session, "chg.k."), (self.kv_life, "chg.k.life_")):
            for k in kv.keys:
                kv.set_key(k, tr(prefix + k))
        self.time_card.set_title(tr("chg.power_chart"))
        if self.last is None:
            self.ring.gauge.set(0, "—", "%", tr("chg.soc"))
        super().retranslate()

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        pal = palette()
        v, d = s.values, s.derived
        tip = self.unverified_tip()
        charging = s.state == "charging"
        if v.get("dc_charging") == "on":
            kind = tr("chg.kind.dc")
        elif v.get("ac_charging") == "on" or charging:
            kind = tr("chg.kind.ac")
        elif v.get("plug_connected") == "yes":
            kind = tr("chg.kind.plugged")
        else:
            kind = tr("chg.kind.none")
        self.t_state.set(kind, "", tr("chg.state_sub"), "ok" if charging else "", self.verified("ac_charging"), tip)
        p = d.get("hv_power_kw")
        into = -p if isinstance(p, (int, float)) else None
        soc = v.get("soc_display")
        self.ring.gauge.set(soc / 100 if isinstance(soc, (int, float)) else 0, fmt.num(soc, 1), "%", tr("chg.soc"),
                            tr("ov.soc_sub", bms=fmt.num(v.get("soc_bms"), 1)),
                            f"{fmt.num(into, 1, signed=True)} kW" if charging else "", pal.info, color=pal.info)
        eta, eta_sub = "—", tr("chg.eta_sub")
        if charging and isinstance(into, (int, float)) and into > 0.3 and isinstance(soc, (int, float)):
            h80 = max(0.0, (80 - soc) / 100 * USABLE_KWH_NOMINAL / into)
            h100 = max(0.0, (100 - soc) / 100 * USABLE_KWH_NOMINAL / into)
            eta = self._hm(h100)
            eta_sub = tr("chg.eta_val", h80=self._hm(h80) if soc < 80 else tr("chg.reached")) + " · " + eta_sub
        self.t_eta.set(eta, "", eta_sub)
        duty = v.get("cp_duty_pct")
        evse = round(duty * 0.6, 1) if isinstance(duty, (int, float)) and 8 <= duty <= 85 else None
        self.t_ac.set(fmt.num(v.get("ac_input_current"), 1), "A", tr("chg.ac_sub", evse=fmt.num(evse, 1), d=fmt.num(duty, 1)),
                      verified=self.verified("ac_input_current"), unverified_tip=tip)
        w = v.get("est_charge_power_w")
        self.kv_charger.set("cpower", f"{fmt.num(w / 1000 if isinstance(w, (int, float)) else None, 2)} kW")
        self.kv_charger.set("cp", tr("chg.kv.cp_val", v=fmt.num(v.get("cp_voltage"), 1), d=fmt.num(duty, 1)))
        self.kv_charger.set("evse", f"{fmt.num(evse, 1)} A")
        self.kv_charger.set("relay", tr(f"chg.onoff.{v.get('main_relay', 'na')}"))
        temps = [v.get(k) for k in ("dc_inlet_t1", "dc_inlet_t2", "ac_inlet_t")]
        self.kv_session.set("power", f"{fmt.num(into, 1)} kW")
        self.kv_session.set("added", f"{fmt.num(d.get('charge_session_kwh'), 2)} kWh")
        self.kv_session.set("inlet", tr("chg.inlet_sub", dc1=fmt.num(temps[0], 0), dc2=fmt.num(temps[1], 0), ac=fmt.num(temps[2], 0)))
        self.kv_session.set("plug", tr(f"chg.yesno.{v.get('plug_connected', 'na')}"))
        self.kv_life.set("ac", tr("bat.life.charges_val", n=fmt.num(v.get("ac_charge_count"), 0), h=fmt.num(v.get("ac_charge_hours"), 0)))
        self.kv_life.set("dc", tr("bat.life.charges_val", n=fmt.num(v.get("dc_charge_count"), 0), h=fmt.num(v.get("dc_charge_hours"), 0)))
        self.kv_life.set("total", fmt.num(d.get("charge_count_total"), 0))
        self.kv_life.set("cycles", fmt.num(d.get("equivalent_full_cycles"), 1))
        if charging and isinstance(into, (int, float)) and "hv_current" in s.updated:
            self.chart.add(into)
            if isinstance(soc, (int, float)):
                self.points.append((soc, into))
                xs, ys = zip(*self.points[-2000:])
                self.curve_line.setData(xs, ys)

    @staticmethod
    def _hm(hours: float) -> str:
        m = int(round(hours * 60))
        return f"{m // 60} h {m % 60:02d}" if m >= 60 else f"{m} min"
