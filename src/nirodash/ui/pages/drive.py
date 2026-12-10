"""Drive & motor tab: speed, power, motor rpm, pedal, trip computer."""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.viz import StatTile, TrendChart
from nirodash.ui.widgets import Card, KeyValueGrid


class DrivePage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        g = self.grid
        self.t_speed, self.t_power = StatTile(big=True), StatTile(big=True)
        self.t_rpm, self.t_pedal = StatTile(), StatTile()
        g.addWidget(self.t_speed, 0, 0, 1, 2)
        g.addWidget(self.t_power, 0, 2, 1, 2)
        g.addWidget(self.t_rpm, 0, 4)
        g.addWidget(self.t_pedal, 0, 5)
        self.trip_card = Card()
        self.btn_reset = QPushButton()
        self.btn_reset.clicked.connect(backend.reset_trip)
        self.trip_card.header.addWidget(self.btn_reset)
        self.trip = KeyValueGrid()
        for k in ("km", "time", "net", "out", "regen", "cons", "peak", "life"):
            self.trip.add(k, "")
        self.trip_card.body.addWidget(self.trip)
        self.trip_card.body.addStretch(1)
        g.addWidget(self.trip_card, 1, 0, 2, 2)
        self.speed_card, self.power_card = Card(), Card()
        self.speed_chart = TrendChart("km/h", window_s=600, decimals=0, zero_line=True, min_span=20)
        self.power_chart = TrendChart("kW", window_s=600, decimals=1, min_span=10)
        self.speed_card.body.addWidget(self.speed_chart)
        self.power_card.body.addWidget(self.power_chart)
        g.addWidget(self.speed_card, 1, 2, 1, 4)
        g.addWidget(self.power_card, 2, 2, 1, 4)
        for c in range(6):
            g.setColumnStretch(c, 1)
        g.setRowStretch(3, 1)
        self.retranslate()

    def retranslate(self) -> None:
        for t, k in ((self.t_speed, "speed"), (self.t_power, "power"), (self.t_rpm, "rpm"), (self.t_pedal, "pedal")):
            t.title.setText(tr(f"drv.{k}"))
        self.trip_card.set_title(tr("drv.trip"))
        self.btn_reset.setText(tr("drv.reset"))
        for k in self.trip.keys:
            self.trip.set_key(k, tr(f"drv.trip.{k}"))
        self.speed_card.set_title(tr("drv.speed_chart"))
        self.power_card.set_title(tr("ov.power_chart"))
        super().retranslate()

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        v, d = s.values, s.derived
        tip = self.unverified_tip()
        spd = v.get("vehicle_speed_kmh")
        self.t_speed.set(fmt.num(spd, 0), "km/h", tr("drv.speed_sub"), verified=self.verified("vehicle_speed_kmh"),
                         unverified_tip=tip)
        p = d.get("hv_power_kw")
        sub = tr("ov.charging") if isinstance(p, float) and p < -0.3 else tr("ov.discharging") if isinstance(p, float) and p > 0.3 else tr("ov.idle")
        if isinstance(p, float) and p < -0.3 and s.state != "charging":
            sub = tr("drv.regen")
        self.t_power.set(fmt.num(p, 1, signed=True), "kW", sub, verified=self.verified("hv_current"),
                         unverified_tip=tip)
        self.t_rpm.set(fmt.num(v.get("motor_rpm"), 0), "rpm", tr("drv.rpm_sub"), verified=self.verified("motor_rpm"),
                       unverified_tip=tip)
        self.t_pedal.set(fmt.num(v.get("accel_pedal_pct"), 0), "%", "", verified=self.verified("accel_pedal_pct"),
                         unverified_tip=tip)
        self.trip.set("km", f"{fmt.num(d.get('trip_km'), 2)} km")
        self.trip.set("time", f"{fmt.num(d.get('trip_drive_min'), 1)} min")
        self.trip.set("net", f"{fmt.num(d.get('trip_kwh_net'), 2)} kWh")
        self.trip.set("out", f"{fmt.num(d.get('trip_kwh_out'), 2)} kWh")
        self.trip.set("regen", f"{fmt.num(d.get('trip_kwh_regen'), 2)} kWh")
        self.trip.set("cons", f"{fmt.num(d.get('trip_kwh_100km'), 1)} kWh/100 km")
        self.trip.set("peak", tr("drv.trip.peak_val", p=fmt.num(d.get("trip_max_power_kw"), 1),
                                 r=fmt.num(d.get("trip_max_regen_kw"), 1)))
        self.trip.set("life", f"{fmt.num(d.get('lifetime_kwh_100km'), 1)} kWh/100 km")
        if "vehicle_speed_kmh" in s.updated and isinstance(spd, (int, float)):
            self.speed_chart.add(spd)
        if "hv_current" in s.updated and isinstance(p, (int, float)):
            self.power_chart.add(p)
