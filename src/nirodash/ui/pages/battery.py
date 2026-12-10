"""Battery tab (mockup 6): six key figures, 96-cell map, sensors and lifetime counters."""

from __future__ import annotations

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.thresholds import status
from nirodash.ui.viz import HeatGrid, StatTile, TrendChart
from nirodash.ui.widgets import Card, KeyValueGrid, set_status, styled
from PySide6.QtWidgets import QLabel


class BatteryPage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        self.tiles = {k: StatTile() for k in ("soc_bms", "soh", "voltage", "current", "delta", "temp")}
        for col, t in enumerate(self.tiles.values()):
            self.place(t, 0, col)

        self.cells_card = Card()
        self.cells_hint = styled(QLabel(""), "sectionHint")
        self.cells_card.header.addWidget(self.cells_hint)
        self.cells = HeatGrid(cols=16, count=96, unit="V", decimals=3, min_span=0.03)
        self.cells.value_fmt = lambda v: fmt.num(v, 2)
        self.cells.setMinimumHeight(260)
        self.cells_card.body.addWidget(self.cells)
        self.place(self.cells_card, 1, 0, 4)

        self.cell_card = Card()
        self.cell_kv = KeyValueGrid()
        for k in ("max", "min", "delta", "avg", "sum", "count"):
            self.cell_kv.add(k, "")
        self.cell_card.body.addWidget(self.cell_kv)
        self.cell_card.body.addStretch(1)
        self.place(self.cell_card, 1, 4, 2)

        self.temp_card = Card()
        self.temp_hint = styled(QLabel(""), "sectionHint")
        self.temp_card.header.addWidget(self.temp_hint)
        self.temps = HeatGrid(cols=8, count=16, unit="°C", decimals=0, min_span=4)
        self.temps.value_fmt = lambda v: fmt.num(v, 0) + "°"
        self.temps.label_fmt = "T{n}"
        self.temps.setFixedHeight(98)
        self.temp_card.body.addWidget(self.temps)
        self.temp_kv = KeyValueGrid()
        for k in ("max", "min"):
            self.temp_kv.add(k, "")
        self.temp_card.body.addWidget(self.temp_kv)
        self.temp_card.body.addStretch(1)
        self.place(self.temp_card, 2, 0, 2)

        self.life_card = Card()
        self.life_kv = KeyValueGrid()
        for k in ("charges", "charges_ac", "charges_dc", "cycles", "optime", "kwh100"):
            self.life_kv.add(k, "")
        self.life_card.body.addWidget(self.life_kv)
        self.life_card.body.addStretch(1)
        self.place(self.life_card, 2, 2, 2)

        self.energy_card = Card()
        self.energy_kv = KeyValueGrid()
        for k in ("cec", "ced", "cac", "cad", "eff", "isolation", "aux"):
            self.energy_kv.add(k, "")
        self.energy_card.body.addWidget(self.energy_kv)
        self.energy_card.body.addStretch(1)
        self.place(self.energy_card, 2, 4, 2)

        self.trend_card = Card()
        self.delta_chart = TrendChart("mV", window_s=900, decimals=0, zero_line=False, min_span=40)
        self.delta_chart.setMinimumHeight(170)
        self.trend_card.body.addWidget(self.delta_chart)
        self.place(self.trend_card, 3, 0, 6)
        self.end_rows(4)
        self.retranslate()

    def retranslate(self) -> None:
        for k, t in self.tiles.items():
            t.title.setText(tr(f"bat.{k}"))
        self.cells_card.set_title(tr("bat.cells"))
        self.cells_hint.setText(tr("bat.cells_hint"))
        self.cells.tip_fmt = tr("bat.cell_tip")
        self.cell_card.set_title(tr("bat.cells_card"))
        for k in self.cell_kv.keys:
            self.cell_kv.set_key(k, tr(f"bat.cell.{k}"))
        self.temp_card.set_title(tr("bat.temps"))
        self.temp_hint.setText(tr("bat.temps_hint"))
        self.temps.tip_fmt = tr("bat.temp_tip")
        for k in self.temp_kv.keys:
            self.temp_kv.set_key(k, tr(f"bat.temp.{k}"))
        self.trend_card.set_title(tr("bat.delta_chart"))
        self.life_card.set_title(tr("bat.lifetime"))
        for k in self.life_kv.keys:
            self.life_kv.set_key(k, tr(f"bat.life.{k}"))
        self.energy_card.set_title(tr("bat.energy"))
        for k in self.energy_kv.keys:
            self.energy_kv.set_key(k, tr(f"bat.life.{k}"))
        super().retranslate()

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        v, d, a = s.values, s.derived, s.arrays
        tip = self.unverified_tip()
        t = self.tiles
        t["soc_bms"].set(fmt.num(v.get("soc_bms"), 1), "%", tr("bat.soc_sub", disp=fmt.num(v.get("soc_display"), 1)),
                         status("soc_bms", v.get("soc_bms")), self.verified("soc_bms"), tip)
        t["soh"].set(fmt.num(v.get("soh"), 1), "%", "", status("soh", v.get("soh")), self.verified("soh"), tip)
        t["voltage"].set(fmt.num(v.get("hv_voltage"), 1), "V", tr("bat.volt_sub", sum=fmt.num(d.get("cell_sum_v"), 1)),
                         verified=self.verified("hv_voltage"), unverified_tip=tip)
        t["current"].set(fmt.num(v.get("hv_current"), 1, signed=True), "A", tr("ov.current_sub"),
                         verified=self.verified("hv_current"), unverified_tip=tip)
        delta = d.get("cell_delta_mv")
        t["delta"].set(fmt.num(delta, 0), "mV", f"{fmt.num(v.get('cell_v_min'), 2)}–{fmt.num(v.get('cell_v_max'), 2)} V",
                       status("cell_delta_mv", delta), self.verified("cell_v"), tip)
        tmin, tmax = v.get("batt_t_min"), v.get("batt_t_max")
        tstat = max((status("batt_t", tmin), status("batt_t", tmax)), key=["", "warn", "crit"].index)
        t["temp"].set(f"{fmt.num(tmin, 0)}–{fmt.num(tmax, 0)}", "°C", tr("ov.sensors", n=d.get("module_t_count", "—")),
                      tstat, self.verified("batt_t_max"), tip)

        cells = a.get("cell_v") or {}
        if cells:
            mx, mn = v.get("cell_v_max_no"), v.get("cell_v_min_no")
            self.cells.preferred_max = int(mx) - 1 if isinstance(mx, (int, float)) else None
            self.cells.preferred_min = int(mn) - 1 if isinstance(mn, (int, float)) else None
            self.cells.set_values(cells, count=max(96, max(cells) + 1))
        self.cell_kv.set("max", f"{fmt.num(v.get('cell_v_max'), 2)} V  ·  #{fmt.num(v.get('cell_v_max_no'), 0)}")
        self.cell_kv.set("min", f"{fmt.num(v.get('cell_v_min'), 2)} V  ·  #{fmt.num(v.get('cell_v_min_no'), 0)}")
        self.cell_kv.set("delta", f"{fmt.num(delta, 0)} mV")
        set_status(self.cell_kv.values["delta"], status("cell_delta_mv", delta))
        self.cell_kv.set("avg", f"{fmt.num(d.get('cell_avg'), 3)} V")
        self.cell_kv.set("sum", tr("bat.cell.sum_val", sum=fmt.num(d.get("cell_sum_v"), 1), pack=fmt.num(v.get("hv_voltage"), 1)))
        self.cell_kv.set("count", fmt.num(d.get("cell_count"), 0))
        if isinstance(delta, (int, float)) and "cell_v" in s.updated:
            self.delta_chart.add(delta)

        temps = a.get("module_t") or {}
        if temps:
            self.temps.set_values(temps, count=max(16, max(temps) + 1))
        self.temp_kv.set("max", f"{fmt.num(tmax, 0)} °C")
        self.temp_kv.set("min", f"{fmt.num(tmin, 0)} °C")

        self.life_kv.set("charges", fmt.num(d.get("charge_count_total"), 0))
        self.life_kv.set("charges_ac", tr("bat.life.charges_val", n=fmt.num(v.get("ac_charge_count"), 0), h=fmt.num(v.get("ac_charge_hours"), 0)))
        self.life_kv.set("charges_dc", tr("bat.life.charges_val", n=fmt.num(v.get("dc_charge_count"), 0), h=fmt.num(v.get("dc_charge_hours"), 0)))
        self.life_kv.set("cycles", fmt.num(d.get("equivalent_full_cycles"), 1))
        self.life_kv.set("optime", fmt.hours(v.get("op_time_h")))
        self.life_kv.set("kwh100", f"{fmt.num(d.get('lifetime_kwh_100km'), 1)} kWh/100 km")
        self.energy_kv.set("cec", f"{fmt.num(v.get('cum_charge_kwh'), 1)} kWh")
        self.energy_kv.set("ced", f"{fmt.num(v.get('cum_discharge_kwh'), 1)} kWh")
        self.energy_kv.set("cac", f"{fmt.num(v.get('cum_charge_ah'), 1)} Ah")
        self.energy_kv.set("cad", f"{fmt.num(v.get('cum_discharge_ah'), 1)} Ah")
        self.energy_kv.set("eff", f"{fmt.num(d.get('lifetime_efficiency_pct'), 1)} %")
        self.energy_kv.set("isolation", f"{fmt.num(v.get('isolation_kohm'), 0)} kΩ  ○")
        self.energy_kv.set("aux", f"{fmt.num(v.get('aux_v_bms'), 1)} V")
