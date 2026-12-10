"""Climate tab (mockup 6): cabin/outside/difference, car drawing with temperature tags, heating card + chart."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.viz import CarSketch, StatTile, TrendChart
from nirodash.ui.widgets import Card, KeyValueGrid, side_column, styled


class ClimatePage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        self.t_cabin, self.t_amb, self.t_diff = StatTile(), StatTile(), StatTile()
        self.place(self.t_cabin, 0, 0, 2)
        self.place(self.t_amb, 0, 2, 2)
        self.place(self.t_diff, 0, 4, 2)
        self.car_card = Card()
        self.car_hint = styled(QLabel(""), "sectionHint")
        self.car_card.header.addWidget(self.car_hint)
        self.car = CarSketch("climate")
        self.car_card.body.addWidget(self.car)
        self.place(self.car_card, 1, 0, 4)
        self.heat_card = Card()
        self.kv = KeyValueGrid()
        for k in ("coolant", "vent", "legs", "battery"):
            self.kv.add(k, "")
        self.heat_card.body.addWidget(self.kv)
        self.chart_card = Card()
        self.hint = styled(QLabel(""), "sectionHint")
        self.chart_card.header.addWidget(self.hint)
        self.chart = TrendChart("°C", window_s=1800, decimals=1, zero_line=False, min_span=4)
        self.chart.setMinimumHeight(150)
        self.chart_card.body.addWidget(self.chart)
        self.place(side_column(self.heat_card, self.chart_card), 1, 4, 2)
        self.end_rows(2)
        self.retranslate()

    def retranslate(self) -> None:
        self.t_cabin.title.setText(tr("clm.cabin"))
        self.t_amb.title.setText(tr("clm.ambient"))
        self.t_diff.title.setText(tr("clm.diff"))
        self.car_card.set_title(tr("clm.car"))
        self.car_hint.setText(tr("clm.unverified_hint"))
        self.heat_card.set_title(tr("clm.heating"))
        for k in self.kv.keys:
            self.kv.set_key(k, tr(f"clm.{k}"))
        self.chart_card.set_title(tr("clm.chart"))
        self.hint.setText(tr("clm.hint"))
        self.car.front = tr("tyr.front")
        self.car.ext_label = tr("clm.ambient")
        super().retranslate()

    def _mark(self, key: str) -> str:
        return "" if self.verified(key) else " ○"

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        v = s.values
        tip = self.unverified_tip()
        cabin, amb = v.get("cabin_t"), v.get("ambient_t")
        self.t_cabin.set(fmt.num(cabin, 1), "°C", "", verified=self.verified("cabin_t"), unverified_tip=tip)
        self.t_amb.set(fmt.num(amb, 1), "°C", tr("clm.ext_sub"), verified=self.verified("ambient_t"), unverified_tip=tip)
        diff = cabin - amb if isinstance(cabin, (int, float)) and isinstance(amb, (int, float)) else None
        self.t_diff.set(fmt.num(diff, 1), "°C", "")
        batt = f"{fmt.num(v.get('batt_t_min'), 0)}–{fmt.num(v.get('batt_t_max'), 0)} °C"
        self.kv.set("coolant", f"{fmt.num(v.get('hvac_coolant_t'), 1)} °C{self._mark('hvac_coolant_t')}")
        self.kv.set("vent", f"{fmt.num(v.get('vent_t'), 1)} °C{self._mark('vent_t')}")
        self.kv.set("legs", f"{fmt.num(v.get('vent_legs_t'), 1)} °C{self._mark('vent_legs_t')}")
        self.kv.set("battery", batt)
        self.car.exterior = (f"{fmt.num(amb, 1)} °C", "")
        self.car.cabin = (tr("clm.cabin") + self._mark("cabin_t"), f"{fmt.num(cabin, 1)} °C")
        self.car.tags = [
            ("r", 52, tr("clm.coolant") + self._mark("hvac_coolant_t"), f"{fmt.num(v.get('hvac_coolant_t'), 1)} °C", 10),
            ("l", 120, tr("clm.vent") + self._mark("vent_t"), f"{fmt.num(v.get('vent_t'), 1)} °C", -40),
            ("r", 236, tr("clm.legs") + self._mark("vent_legs_t"), f"{fmt.num(v.get('vent_legs_t'), 1)} °C", 64),
            ("l", 270, tr("clm.battery_floor"), batt, -30),
        ]
        self.car.update()
        if "cabin_t" in s.updated and isinstance(cabin, (int, float)):
            self.chart.add(cabin)
