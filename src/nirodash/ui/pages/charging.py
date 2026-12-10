"""Charging tab: live charge session, charger/pilot data, power-vs-SOC curve."""

from __future__ import annotations

import pyqtgraph as pg
from PySide6.QtWidgets import QLabel

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.viz import StatTile, TrendChart, palette
from nirodash.ui.widgets import Card, KeyValueGrid, styled

USABLE_KWH_NOMINAL = 64.8     # Kia spec for the 2nd-gen Niro EV pack; used only for the time estimate


class ChargingPage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        g = self.grid
        self.t_state, self.t_power, self.t_soc = StatTile(big=True), StatTile(big=True), StatTile(big=True)
        g.addWidget(self.t_state, 0, 0, 1, 2)
        g.addWidget(self.t_power, 0, 2, 1, 2)
        g.addWidget(self.t_soc, 0, 4, 1, 2)
        self.t_added, self.t_eta, self.t_ac, self.t_evse = StatTile(), StatTile(), StatTile(), StatTile()
        self.t_inlet, self.t_cpwr = StatTile(), StatTile()
        for c, t in enumerate((self.t_added, self.t_eta, self.t_cpwr, self.t_ac, self.t_evse, self.t_inlet)):
            g.addWidget(t, 1, c)
        self.curve_card = Card()
        self.curve_hint = styled(QLabel(""), "sectionHint")
        self.curve_card.header.addWidget(self.curve_hint)
        self.curve = pg.PlotWidget()
        self.curve.setMenuEnabled(False)
        self.curve.setMouseEnabled(x=False, y=False)
        self.curve.hideButtons()
        self.curve.setMinimumHeight(220)
        self.curve_line = self.curve.plot([], [], pen=None, symbol="o", symbolSize=5)
        self.curve_card.body.addWidget(self.curve)
        g.addWidget(self.curve_card, 2, 0, 1, 3)
        self.time_card = Card()
        self.chart = TrendChart("kW", window_s=1800, decimals=1, min_span=4)
        self.time_card.body.addWidget(self.chart)
        g.addWidget(self.time_card, 2, 3, 1, 3)
        self.info_card = Card()
        self.kv = KeyValueGrid()
        for k in ("cp", "relay", "plug", "counts", "hours", "soc_vcms"):
            self.kv.add(k, "")
        self.info_card.body.addWidget(self.kv)
        g.addWidget(self.info_card, 3, 0, 1, 6)
        for c in range(6):
            g.setColumnStretch(c, 1)
        g.setRowStretch(4, 1)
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
        for t, k in ((self.t_state, "state"), (self.t_power, "power"), (self.t_soc, "soc"), (self.t_added, "added"),
                     (self.t_eta, "eta"), (self.t_cpwr, "charger_power"), (self.t_ac, "ac_current"),
                     (self.t_evse, "evse"), (self.t_inlet, "inlet")):
            t.title.setText(tr(f"chg.{k}"))
        self.curve_card.set_title(tr("chg.curve"))
        self.curve_hint.setText(tr("chg.curve_hint"))
        self.curve.setLabel("bottom", "SOC %")
        self.curve.setLabel("left", "kW")
        self.time_card.set_title(tr("chg.power_chart"))
        self.info_card.set_title(tr("chg.info"))
        for k in self.kv.keys:
            self.kv.set_key(k, tr(f"chg.kv.{k}"))
        super().retranslate()

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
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
        self.t_power.set(fmt.num(into, 1), "kW", tr("chg.power_sub"), verified=self.verified("hv_current"),
                         unverified_tip=tip)
        soc = v.get("soc_display")
        self.t_soc.set(fmt.num(soc, 1), "%", tr("ov.soc_sub", bms=fmt.num(v.get("soc_bms"), 1)),
                       verified=self.verified("soc_display"), unverified_tip=tip)
        self.t_added.set(fmt.num(d.get("charge_session_kwh"), 2), "kWh", tr("chg.added_sub"))
        eta, eta_sub = "—", tr("chg.eta_sub")
        if charging and isinstance(into, (int, float)) and into > 0.3 and isinstance(soc, (int, float)):
            h80 = max(0.0, (80 - soc) / 100 * USABLE_KWH_NOMINAL / into)
            h100 = max(0.0, (100 - soc) / 100 * USABLE_KWH_NOMINAL / into)
            eta = self._hm(h100)
            eta_sub = tr("chg.eta_val", h80=self._hm(h80) if soc < 80 else tr("chg.reached")) + " · " + eta_sub
        self.t_eta.set(eta, "", eta_sub)
        w = v.get("est_charge_power_w")
        self.t_cpwr.set(fmt.num(w / 1000 if isinstance(w, (int, float)) else None, 2), "kW", "",
                        verified=self.verified("est_charge_power_w"), unverified_tip=tip)
        self.t_ac.set(fmt.num(v.get("ac_input_current"), 1), "A", "", verified=self.verified("ac_input_current"),
                      unverified_tip=tip)
        duty = v.get("cp_duty_pct")
        evse = round(duty * 0.6, 1) if isinstance(duty, (int, float)) and 8 <= duty <= 85 else None
        self.t_evse.set(fmt.num(evse, 1), "A", tr("chg.evse_sub"), verified=False, unverified_tip=tip)
        temps = [v.get(k) for k in ("dc_inlet_t1", "dc_inlet_t2", "ac_inlet_t")]
        tmax = max((t for t in temps if isinstance(t, (int, float))), default=None)
        self.t_inlet.set(fmt.num(tmax, 0), "°C", tr("chg.inlet_sub", dc1=fmt.num(temps[0], 0),
                                                    dc2=fmt.num(temps[1], 0), ac=fmt.num(temps[2], 0)),
                         verified=False, unverified_tip=tip)
        self.kv.set("cp", tr("chg.kv.cp_val", v=fmt.num(v.get("cp_voltage"), 1), d=fmt.num(duty, 1)))
        self.kv.set("relay", tr(f"chg.onoff.{v.get('main_relay', 'na')}"))
        self.kv.set("plug", tr(f"chg.yesno.{v.get('plug_connected', 'na')}"))
        self.kv.set("counts", tr("chg.kv.counts_val", ac=fmt.num(v.get("ac_charge_count"), 0),
                                 dc=fmt.num(v.get("dc_charge_count"), 0)))
        self.kv.set("hours", tr("chg.kv.hours_val", ac=fmt.num(v.get("ac_charge_hours"), 0),
                                dc=fmt.num(v.get("dc_charge_hours"), 0)))
        self.kv.set("soc_vcms", f"{fmt.num(v.get('soc_vcms'), 1)} %")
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
