"""Status thresholds (normal / warn / crit). Documented in README section "Thresholds".

Each entry: key -> (warn_low, crit_low, warn_high, crit_high); None = no limit.
The user can override values in Settings (stored in settings.extra["thresholds"]).
"""

from __future__ import annotations

DEFAULTS: dict[str, tuple[float | None, float | None, float | None, float | None]] = {
    "soc_display":   (15, 7, None, None),
    "soc_bms":       (15, 7, None, None),
    "soh":           (80, 70, None, None),
    "aux_v":         (12.2, 11.8, 15.0, 15.5),     # 12 V battery, car READY / charging (DC-DC converter on)
    "aux_v_rest":    (11.8, 11.4, 15.0, 15.5),     # 12 V battery, car off / asleep (no DC-DC; adapter reads ~0.4 V low)
    "batt_t":        (0, -10, 40, 50),            # pack temperatures (°C)
    "cell_delta_mv": (None, None, 40, 80),        # cell imbalance
    "cell_v":        (3.3, 3.0, 4.30, 4.35),      # regen spikes reach 4.28 V at ~87 % SOC (drive 2026-12-09)
    "isolation_kohm": (500, 100, None, None),
    "tyre_bar":      (2.0, 1.7, 3.0, 3.3),
}

THRESHOLDS: dict[str, tuple[float | None, float | None, float | None, float | None]] = dict(DEFAULTS)

RESTING_STATES = ("off", "asleep")


def status(kind: str, value) -> str:
    """Return '' (normal), 'warn' or 'crit'."""
    if not isinstance(value, (int, float)) or kind not in THRESHOLDS:
        return ""
    wl, cl, wh, ch = THRESHOLDS[kind]
    if cl is not None and value <= cl or ch is not None and value >= ch:
        return "crit"
    if wl is not None and value <= wl or wh is not None and value >= wh:
        return "warn"
    return ""


def aux_status(value, car_state: str | None) -> str:
    """12 V battery status: resting limits when the car is off or asleep, normal limits otherwise."""
    return status("aux_v_rest" if car_state in RESTING_STATES else "aux_v", value)