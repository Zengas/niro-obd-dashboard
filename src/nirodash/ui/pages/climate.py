"""Climate tab: cabin/ambient/vent temperatures and heater loop."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.viz import StatTile, TrendChart
from nirodash.ui.widgets import Card, styled


class ClimatePage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        g = self.grid
        self.t_cabin, self.t_amb = StatTile(big=True), StatTile(big=True)
        self.t_vent, self.t_legs, self.t_cool, self.t_batt = StatTile(), StatTile(), StatTile(), StatTile()
        g.addWidget(self.t_cabin, 0, 0, 1, 2)
        g.addWidget(self.t_amb, 0, 2, 1, 2)
        for c, t in enumerate((self.t_vent, self.t_legs, self.t_cool, self.t_batt)):
            g.addWidget(t, 1, c)
        self.chart_card = Card()
        self.hint = styled(QLabel(""), "sectionHint")
        self.chart_card.header.addWidget(self.hint)
        self.chart = TrendChart("°C", window_s=1800, decimals=1, zero_line=False, min_span=4)
        self.chart_card.body.addWidget(self.chart)
        g.addWidget(self.chart_card, 2, 0, 1, 4)
        for c in range(4):
            g.setColumnStretch(c, 1)
        g.setRowStretch(3, 1)
        self.retranslate()

    def retranslate(self) -> None:
        for t, k in ((self.t_cabin, "cabin"), (self.t_amb, "ambient"), (self.t_vent, "vent"), (self.t_legs, "legs"),
                     (self.t_cool, "coolant"), (self.t_batt, "battery")):
            t.title.setText(tr(f"clm.{k}"))
        self.chart_card.set_title(tr("clm.chart"))
        self.hint.setText(tr("clm.hint"))
        super().retranslate()

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        v = s.values
        tip = self.unverified_tip()
        for tile, key in ((self.t_cabin, "cabin_t"), (self.t_amb, "ambient_t"), (self.t_vent, "vent_t"),
                          (self.t_legs, "vent_legs_t"), (self.t_cool, "hvac_coolant_t")):
            tile.set(fmt.num(v.get(key), 1), "°C", "", verified=self.verified(key), unverified_tip=tip)
        self.t_batt.set(f"{fmt.num(v.get('batt_t_min'), 0)} – {fmt.num(v.get('batt_t_max'), 0)}", "°C", "",
                        verified=self.verified("batt_t_max"), unverified_tip=tip)
        if "cabin_t" in s.updated and isinstance(v.get("cabin_t"), (int, float)):
            self.chart.add(v["cabin_t"])
