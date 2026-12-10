"""Trip computer: integrates battery power and vehicle speed between samples.

Energy is the trapezoidal integral of V*I (validated on the 8 km drive capture:
2.06 kWh out / 0.55 kWh regen vs. BMS counters 2.0 / 0.5 kWh). Gaps longer than
``max_gap_s`` (car off, adapter busy) are not integrated.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Trip:
    kwh_out: float = 0.0          # energy drawn from the pack while not charging
    kwh_regen: float = 0.0        # energy returned while driving (regen)
    kwh_charged: float = 0.0      # energy into the pack while CHARGING
    km: float = 0.0               # integrated from vehicle speed
    seconds_driving: float = 0.0
    max_power_kw: float = 0.0
    max_regen_kw: float = 0.0
    _last_p: tuple[float, float] | None = field(default=None, repr=False)   # (t, kW)
    _last_v: tuple[float, float] | None = field(default=None, repr=False)   # (t, km/h)

    @property
    def kwh_net(self) -> float:
        return self.kwh_out - self.kwh_regen

    @property
    def kwh_per_100km(self) -> float | None:
        return round(self.kwh_net / self.km * 100, 1) if self.km >= 0.5 else None


class TripComputer:
    def __init__(self, max_gap_s: float = 5.0):
        self.max_gap_s = max_gap_s
        self.trip = Trip()

    def reset(self) -> None:
        self.trip = Trip()

    def add_power(self, t: float, kw: float, charging: bool) -> None:
        tr = self.trip
        if tr._last_p is not None:
            t0, p0 = tr._last_p
            dt = t - t0
            if 0 < dt <= self.max_gap_s:
                e = (p0 + kw) / 2 * dt / 3600.0
                if charging:
                    tr.kwh_charged += max(0.0, -e)
                elif e >= 0:
                    tr.kwh_out += e
                else:
                    tr.kwh_regen += -e
        tr._last_p = (t, kw)
        if not charging:
            tr.max_power_kw = max(tr.max_power_kw, kw)
            tr.max_regen_kw = min(tr.max_regen_kw, kw)

    def add_speed(self, t: float, kmh: float) -> None:
        tr = self.trip
        if tr._last_v is not None:
            t0, v0 = tr._last_v
            dt = t - t0
            if 0 < dt <= self.max_gap_s:
                tr.km += abs(v0 + kmh) / 2 * dt / 3600.0
                if v0 > 1 or kmh > 1:
                    tr.seconds_driving += dt
        tr._last_v = (t, kmh)

    def as_values(self) -> dict[str, float | None]:
        tr = self.trip
        return {
            "trip_kwh_out": round(tr.kwh_out, 3), "trip_kwh_regen": round(tr.kwh_regen, 3),
            "trip_kwh_net": round(tr.kwh_net, 3), "trip_km": round(tr.km, 2),
            "trip_kwh_100km": tr.kwh_per_100km, "trip_max_power_kw": round(tr.max_power_kw, 1),
            "trip_max_regen_kw": round(tr.max_regen_kw, 1), "charge_session_kwh": round(tr.kwh_charged, 3),
            "trip_drive_min": round(tr.seconds_driving / 60, 1),
        }
