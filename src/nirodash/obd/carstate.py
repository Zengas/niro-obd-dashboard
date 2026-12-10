"""Car state classification from cheap, verified signals.

Evidence (real SG2 captures, tests/fixtures):
  READY  (sg2_on, sg2_ready_moving): adapter 13.1 V, BMS answers, current >= 0
  CHARGING (sg2_charging_ac):        adapter 13.1 V, BMS current negative (-7.2 A), motor rpm 0
  DRIVING (sg2_drive):               regen down to -200 A with motor turning -> READY, not charging
  OFF    (sg2_off):                  adapter 11.9 V, BMS still answers, current 0.0,
                                     motor/charger/HVAC ECUs answer NO DATA
  ASLEEP:                            BMS stops answering (no reply / NO DATA)
"""

from __future__ import annotations

from enum import Enum

DCDC_ACTIVE_V = 12.9          # adapter voltage above this => DC-DC converter running
CHARGING_CURRENT_A = -0.5     # pack current below this => energy flowing into the pack


class CarState(str, Enum):
    UNKNOWN = "unknown"
    ASLEEP = "asleep"
    OFF = "off"
    READY = "ready"
    CHARGING = "charging"


MOVING_RPM = 30               # |motor rpm| above this => wheels turning (regen is not charging)


def classify(adapter_v: float | None, bms_answered: bool, hv_current: float | None,
             motor_rpm: float | None = None) -> CarState:
    """Car state. Negative current only means CHARGING when the motor is not turning:
    strong regen while driving gives -200 A (drive capture of 2026-12-09)."""
    if not bms_answered:
        return CarState.ASLEEP
    moving = motor_rpm is not None and abs(motor_rpm) > MOVING_RPM
    if hv_current is not None and hv_current < CHARGING_CURRENT_A and not moving:
        return CarState.CHARGING
    if adapter_v is not None and adapter_v >= DCDC_ACTIVE_V:
        return CarState.READY
    if adapter_v is None:
        return CarState.UNKNOWN
    return CarState.OFF
