"""Overview tab: the glanceable essentials."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.thresholds import status
from nirodash.ui.viz import StatTile, TrendChart
from nirodash.ui.widgets import Card, styled

STATE_STATUS = {"ready": "ok", "charging": "ok", "off": "warn", "asleep": "warn", "unknown": ""}


class OverviewPage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        g = self.grid
        self.t_soc = StatTile(big=True)
        self.t_power = StatTile(big=True)
        self.t_state = StatTile()
        self.t_aux = StatTile()
        g.addWidget(self.t_soc, 0, 0, 1, 2)
        g.addWidget(self.t_power, 0, 2, 1, 2)
        g.addWidget(self.t_state, 0, 4)
        g.addWidget(self.t_aux, 0, 5)
        self.t_volt, self.t_curr, self.t_soh = StatTile(), StatTile(), StatTile()
        self.t_temp, self.t_odo, self.t_dtc = StatTile(), StatTile(), StatTile()
        for col, t in enumerate((self.t_volt, self.t_curr, self.t_soh, self.t_temp, self.t_odo, self.t_dtc)):
            g.addWidget(t, 1, col)
        self.chart_card = Card()
        self.chart_hint = styled(QLabel(""), "sectionHint")
        self.chart_card.header.addWidget(self.chart_hint)
        self.chart = TrendChart("kW", window_s=600, decimals=1, min_span=10)
        self.chart_card.body.addWidget(self.chart)
        g.addWidget(self.chart_card, 2, 0, 1, 6)
        for c in range(6):
            g.setColumnStretch(c, 1)
        g.setRowStretch(3, 1)
        self.retranslate()

    def retranslate(self) -> None:
        self.t_soc.title.setText(tr("ov.soc"))
        self.t_power.title.setText(tr("ov.power"))
        self.t_state.title.setText(tr("ov.state"))
        self.t_aux.title.setText(tr("ov.aux"))
        self.t_volt.title.setText(tr("ov.voltage"))
        self.t_curr.title.setText(tr("ov.current"))
        self.t_soh.title.setText(tr("ov.soh"))
        self.t_temp.title.setText(tr("ov.batt_temp"))
        self.t_odo.title.setText(tr("ov.odometer"))
        self.t_dtc.title.setText(tr("ov.dtc"))
        self.chart_card.set_title(tr("ov.power_chart"))
        self.chart_hint.setText(tr("ov.power_chart_hint"))
        if self.last is None:
            self.t_state.set(tr("carstate.unknown"), sub=tr("ov.no_data"))
        super().retranslate()

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        v, d = s.values, s.derived
        tip = self.unverified_tip()
        soc = v.get("soc_display")
        self.t_soc.set(fmt.num(soc, 1), "%", tr("ov.soc_sub", bms=fmt.num(v.get("soc_bms"), 1)),
                       status("soc_display", soc), self.verified("soc_display"), tip)
        p = d.get("hv_power_kw")
        if isinstance(p, (int, float)):
            direction = tr("ov.charging") if p < -0.3 else tr("ov.discharging") if p > 0.3 else tr("ov.idle")
            self.t_power.set(fmt.num(p, 1, signed=True), "kW", direction, verified=self.verified("hv_current"),
                             unverified_tip=tip)
            if "hv_current" in s.updated:
                self.chart.add(p)
        st = s.state
        self.t_state.set(tr(f"carstate.{st}"), sub=tr(f"carstate.{st}.hint"), status=STATE_STATUS.get(st, ""))
        av = v.get("adapter_v")
        under_load = st in ("off", "asleep")
        aux_sub = tr("ov.aux_sub_off") if under_load else tr("ov.aux_sub", bms=fmt.num(v.get("aux_v_bms"), 1))
        aux_status = status("aux_v", av)
        if under_load and aux_status == "crit" and isinstance(av, (int, float)) and av > 11.4:
            aux_status = "warn"   # measured with ECUs awake (under load) - not a resting voltage
        self.t_aux.set(fmt.num(av, 1), "V", aux_sub, aux_status)
        self.t_volt.set(fmt.num(v.get("hv_voltage"), 1), "V", "", verified=self.verified("hv_voltage"),
                        unverified_tip=tip)
        cur = v.get("hv_current")
        self.t_curr.set(fmt.num(cur, 1, signed=True), "A", tr("ov.current_sub"),
                        verified=self.verified("hv_current"), unverified_tip=tip)
        soh = v.get("soh")
        self.t_soh.set(fmt.num(soh, 1), "%", "", status("soh", soh), self.verified("soh"), tip)
        tmin, tmax = v.get("batt_t_min"), v.get("batt_t_max")
        tstat = max((status("batt_t", tmin), status("batt_t", tmax)), key=["", "warn", "crit"].index)
        self.t_temp.set(f"{fmt.num(tmin, 0)} – {fmt.num(tmax, 0)}", "°C",
                        tr("ov.sensors", n=d.get("module_t_count", "—")), tstat, self.verified("batt_t_max"), tip)
        odo = v.get("odometer_km")
        self.t_odo.set(fmt.num(odo, 0), "km", self.stale_note(s, "odometer_km") or tr("ov.odo_sub"),
                       verified=self.verified("odometer_km"), unverified_tip=tip)
        stored, pending = v.get("dtc_stored_count"), v.get("dtc_pending_count")
        self.t_dtc.set(fmt.num(stored, 0), "", tr("ov.dtc_sub", pending=fmt.num(pending, 0)),
                       "warn" if isinstance(stored, int) and stored > 0 else "")
