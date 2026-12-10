"""Drive & motor tab (mockup 6): status band, speedometer ring, speed/power charts, trip computer."""

from __future__ import annotations

from PySide6.QtWidgets import QPushButton

from nirodash.i18n import tr
from nirodash.ui import fmt
from nirodash.ui.pages.base import LivePage
from nirodash.ui.viz import RingCard, StatTile, TrendChart
from nirodash.ui.widgets import Card, KeyValueGrid

SPEEDO_MAX_KMH = 160.0


class DrivePage(LivePage):
    def __init__(self, backend, parent=None):
        super().__init__(backend, parent)
        self.t_power, self.t_pedal, self.t_trip = StatTile(), StatTile(), StatTile()
        self.place(self.t_power, 0, 0, 2)
        self.place(self.t_pedal, 0, 2, 2)
        self.place(self.t_trip, 0, 4, 2)
        self.ring = RingCard(speedo=True)
        self.place(self.ring, 1, 0, 2)
        self.speed_card, self.power_card = Card(), Card()
        self.speed_chart = TrendChart("km/h", window_s=600, decimals=0, zero_line=True, min_span=20)
        self.speed_chart.setMinimumHeight(230)
        self.power_chart = TrendChart("kW", window_s=600, decimals=1, min_span=10)
        self.power_chart.setMinimumHeight(170)
        self.speed_card.body.addWidget(self.speed_chart)
        self.power_card.body.addWidget(self.power_chart)
        self.place(self.speed_card, 1, 2, 4)
        self.place(self.power_card, 2, 0, 4)
        self.trip_card = Card()
        self.btn_reset = QPushButton()
        self.btn_reset.clicked.connect(backend.reset_trip)
        self.trip_card.header.addWidget(self.btn_reset)
        self.trip = KeyValueGrid()
        for k in ("km", "time", "out", "regen", "net", "cons", "peak", "life"):
            self.trip.add(k, "")
        self.trip_card.body.addWidget(self.trip)
        self.trip_card.body.addStretch(1)
        self.place(self.trip_card, 2, 4, 2)
        self.end_rows(3)
        self.retranslate()

    def retranslate(self) -> None:
        self.t_power.title.setText(tr("drv.power"))
        self.t_pedal.title.setText(tr("drv.pedal"))
        self.t_trip.title.setText(tr("ov.trip"))
        self.trip_card.set_title(tr("drv.trip"))
        self.btn_reset.setText(tr("drv.reset"))
        for k in self.trip.keys:
            self.trip.set_key(k, tr(f"drv.trip.{k}"))
        self.speed_card.set_title(tr("drv.speed_chart"))
        self.power_card.set_title(tr("ov.power_chart"))
        if self.last is None:
            self.ring.gauge.set(0, "—", " km/h", tr("drv.speed"))
        super().retranslate()

    def update_snapshot(self, s) -> None:
        super().update_snapshot(s)
        v, d = s.values, s.derived
        tip = self.unverified_tip()
        spd = v.get("vehicle_speed_kmh")
        rpm_mark = "" if self.verified("motor_rpm") else " ○"
        self.ring.gauge.set(abs(spd) / SPEEDO_MAX_KMH if isinstance(spd, (int, float)) else 0, fmt.num(spd, 0), " km/h",
                            tr("drv.speed"), tr("drv.rpm_line", rpm=fmt.num(v.get("motor_rpm"), 0)) + rpm_mark)
        p = d.get("hv_power_kw")
        sub = tr("ov.charging") if isinstance(p, float) and p < -0.3 else tr("ov.discharging") if isinstance(p, float) and p > 0.3 else tr("ov.idle")
        if isinstance(p, float) and p < -0.3 and s.state != "charging":
            sub = tr("drv.regen")
        self.t_power.set(fmt.num(p, 1, signed=True), "kW", sub, "warn" if isinstance(p, float) and p > 0.3 else "",
                         self.verified("hv_current"), tip)
        self.t_pedal.set(fmt.num(v.get("accel_pedal_pct"), 0), "%", "", verified=self.verified("accel_pedal_pct"),
                         unverified_tip=tip)
        self.t_trip.set(fmt.num(d.get("trip_km"), 2), "km", tr("ov.trip_sub"))
        self.trip.set("km", f"{fmt.num(d.get('trip_km'), 2)} km")
        self.trip.set("time", f"{fmt.num(d.get('trip_drive_min'), 1)} min")
        self.trip.set("net", f"{fmt.num(d.get('trip_kwh_net'), 2)} kWh")
        self.trip.set("out", f"{fmt.num(d.get('trip_kwh_out'), 2)} kWh")
        self.trip.set("regen", f"{fmt.num(d.get('trip_kwh_regen'), 2)} kWh")
        self.trip.set("cons", f"{fmt.num(d.get('trip_kwh_100km'), 1)} kWh/100 km")
        self.trip.set("peak", tr("drv.trip.peak_val", p=fmt.num(d.get("trip_max_power_kw"), 1), r=fmt.num(d.get("trip_max_regen_kw"), 1)))
        self.trip.set("life", f"{fmt.num(d.get('lifetime_kwh_100km'), 1)} kWh/100 km")
        if "vehicle_speed_kmh" in s.updated and isinstance(spd, (int, float)):
            self.speed_chart.add(spd)
        if "hv_current" in s.updated and isinstance(p, (int, float)):
            self.power_chart.add(p)
