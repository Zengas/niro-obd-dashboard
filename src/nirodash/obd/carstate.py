"""Car state classification from cheap, verified signals.

Evidence (real SG2 captures, tests/fixtures):
  READY  (sg2_on, sg2_ready_moving): adapter 13.1 V, BMS answers, current >= 0
  CHARGING (sg2_charging_ac):        adapter 13.1 V, BMS current negative (-7.2 A)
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


def classify(adapter_v: float | None, bms_answered: bool, hv_current: float | None) -> CarState:
    if not bms_answered:
        return CarState.ASLEEP
    if hv_current is not None and hv_current < CHARGING_CURRENT_A:
        return CarState.CHARGING
    if adapter_v is not None and adapter_v >= DCDC_ACTIVE_V:
        return CarState.READY
    if adapter_v is None:
        return CarState.UNKNOWN
    return CarState.OFF
