"""Battery tab: all BMS data - cells, temperatures, lifetime counters."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.thresholds import status
from nirodash.ui.viz import HeatGrid, StatTile, TrendChart
from nirodash.ui.widgets import Card, KeyValueGrid, set_status, styled


class BatteryPage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        g = self.grid
        self.tiles = {k: StatTile() for k in ("soc_bms", "soc_display", "soh", "voltage", "current", "power")}
        for col, t in enumerate(self.tiles.values()):
            g.addWidget(t, 0, col)

        # Cells
        self.cells_card = Card()
        self.cells_hint = styled(QLabel(""), "sectionHint")
        self.cells_card.header.addWidget(self.cells_hint)
        row = QHBoxLayout()
        self.cells = HeatGrid(cols=12, count=96, unit="V", decimals=3, min_span=0.03)
        self.cells.value_fmt = lambda v: fmt.num(v, 2)
        self.cells.setMinimumHeight(300)
        row.addWidget(self.cells, 3)
        side = QVBoxLayout()
        self.cell_kv = KeyValueGrid()
        for k in ("max", "min", "delta", "avg", "sum", "count"):
            self.cell_kv.add(k, "")
        side.addWidget(self.cell_kv)
        side.addStretch(1)
        row.addLayout(side, 1)
        self.cells_card.body.addLayout(row)
        g.addWidget(self.cells_card, 1, 0, 1, 6)

        # Temperatures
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
        g.addWidget(self.temp_card, 2, 0, 1, 3)

        # Trend
        self.trend_card = Card()
        self.delta_chart = TrendChart("mV", window_s=900, decimals=0, zero_line=False, min_span=40)
        self.trend_card.body.addWidget(self.delta_chart)
        g.addWidget(self.trend_card, 2, 3, 1, 3)

        # Lifetime
        self.life_card = Card()
        self.life_kv = KeyValueGrid()
        for k in ("charges", "charges_ac", "charges_dc", "cycles", "cec", "ced", "cac", "cad", "optime", "kwh100", "eff",
                  "isolation", "aux"):
            self.life_kv.add(k, "")
        self.life_card.body.addWidget(self.life_kv)
        g.addWidget(self.life_card, 3, 0, 1, 6)
        for c in range(6):
            g.setColumnStretch(c, 1)
        g.setRowStretch(4, 1)
        self.retranslate()

    def retranslate(self) -> None:
        for k, t in self.tiles.items():
            t.title.setText(tr(f"bat.{k}"))
        self.cells_card.set_title(tr("bat.cells"))
        self.cells_hint.setText(tr("bat.cells_hint"))
        self.cells.tip_fmt = tr("bat.cell_tip")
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
        super().retranslate()

    def _tile(self, key, value, unit, sig, decimals=1, signed=False, kind=None, sub=""):
        self.tiles[key].set(fmt.num(value, decimals, signed), unit, sub, status(kind, value) if kind else "",
                            self.verified(sig), self.unverified_tip())

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        v, d, a = s.values, s.derived, s.arrays
        self._tile("soc_bms", v.get("soc_bms"), "%", "soc_bms", kind="soc_bms")
        self._tile("soc_display", v.get("soc_display"), "%", "soc_display", kind="soc_display")
        self._tile("soh", v.get("soh"), "%", "soh", kind="soh")
        self._tile("voltage", v.get("hv_voltage"), "V", "hv_voltage")
        self._tile("current", v.get("hv_current"), "A", "hv_current", signed=True, sub=tr("ov.current_sub"))
        self._tile("power", d.get("hv_power_kw"), "kW", "hv_current", signed=True)

        cells = a.get("cell_v") or {}
        if cells:
            mx, mn = v.get("cell_v_max_no"), v.get("cell_v_min_no")
            self.cells.preferred_max = int(mx) - 1 if isinstance(mx, (int, float)) else None
            self.cells.preferred_min = int(mn) - 1 if isinstance(mn, (int, float)) else None
            self.cells.set_values(cells, count=max(96, max(cells) + 1))
        n = d.get("cell_count")
        self.cell_kv.set("max", f"{fmt.num(v.get('cell_v_max'), 2)} V  ·  #{fmt.num(v.get('cell_v_max_no'), 0)}")
        self.cell_kv.set("min", f"{fmt.num(v.get('cell_v_min'), 2)} V  ·  #{fmt.num(v.get('cell_v_min_no'), 0)}")
        delta = d.get("cell_delta_mv")
        self.cell_kv.set("delta", f"{fmt.num(delta, 0)} mV")
        set_status(self.cell_kv.values["delta"], status("cell_delta_mv", delta))
        self.cell_kv.set("avg", f"{fmt.num(d.get('cell_avg'), 3)} V")
        self.cell_kv.set("sum", tr("bat.cell.sum_val", sum=fmt.num(d.get("cell_sum_v"), 1),
                                   pack=fmt.num(v.get("hv_voltage"), 1)))
        self.cell_kv.set("count", fmt.num(n, 0))
        if isinstance(delta, (int, float)) and "cell_v" in s.updated:
            self.delta_chart.add(delta)

        temps = a.get("module_t") or {}
        if temps:
            self.temps.set_values(temps, count=max(16, max(temps) + 1))
        self.temp_kv.set("max", f"{fmt.num(v.get('batt_t_max'), 0)} °C")
        self.temp_kv.set("min", f"{fmt.num(v.get('batt_t_min'), 0)} °C")

        self.life_kv.set("cec", f"{fmt.num(v.get('cum_charge_kwh'), 1)} kWh")
        self.life_kv.set("ced", f"{fmt.num(v.get('cum_discharge_kwh'), 1)} kWh")
        self.life_kv.set("cac", f"{fmt.num(v.get('cum_charge_ah'), 1)} Ah")
        self.life_kv.set("cad", f"{fmt.num(v.get('cum_discharge_ah'), 1)} Ah")
        self.life_kv.set("optime", fmt.hours(v.get("op_time_h")))
        self.life_kv.set("kwh100", f"{fmt.num(d.get('lifetime_kwh_100km'), 1)} kWh/100 km")
        self.life_kv.set("eff", f"{fmt.num(d.get('lifetime_efficiency_pct'), 1)} %")
        self.life_kv.set("charges", fmt.num(d.get("charge_count_total"), 0))
        self.life_kv.set("charges_ac", tr("bat.life.charges_val", n=fmt.num(v.get("ac_charge_count"), 0),
                                          h=fmt.num(v.get("ac_charge_hours"), 0)))
        self.life_kv.set("charges_dc", tr("bat.life.charges_val", n=fmt.num(v.get("dc_charge_count"), 0),
                                          h=fmt.num(v.get("dc_charge_hours"), 0)))
        self.life_kv.set("cycles", tr("bat.life.cycles_val", n=fmt.num(d.get("equivalent_full_cycles"), 1)))
        iso = v.get("isolation_kohm")
        self.life_kv.set("isolation", f"{fmt.num(iso, 0)} kΩ  ○ {tr('val.unverified_short')}")
        self.life_kv.set("aux", f"{fmt.num(v.get('aux_v_bms'), 1)} V")
