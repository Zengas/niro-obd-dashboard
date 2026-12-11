"""12 V battery limits: separate defaults for a running car and for a car that is off or asleep."""

import pytest

from nirodash.ui.thresholds import DEFAULTS, THRESHOLDS, aux_status, status


@pytest.fixture(autouse=True)
def _defaults():
    saved = dict(THRESHOLDS)
    THRESHOLDS.clear()
    THRESHOLDS.update(DEFAULTS)
    yield
    THRESHOLDS.clear()
    THRESHOLDS.update(saved)


@pytest.mark.parametrize(("volts", "state", "expected"), [
    # car on: the DC-DC converter holds ~13-14 V, so anything near 12 V is already suspicious
    (13.6, "ready", ""), (12.2, "ready", "warn"), (11.8, "charging", "crit"),
    # car off / asleep: resting voltage, read by the adapter ~0.4 V below the battery terminals
    (12.1, "off", ""), (11.9, "asleep", ""), (11.8, "asleep", "warn"), (11.6, "off", "warn"),
    (11.4, "asleep", "crit"),
    (11.3, "asleep", "crit"),          # the user's reading 2026-12-11: 1.5 h parked, ~11 C
    (15.5, "off", "crit"),
    # unknown state (not yet detected) -> normal limits
    (12.0, None, "warn"), (12.0, "unknown", "warn"),
])
def test_aux_status_uses_resting_limits_when_off_or_asleep(volts, state, expected):
    assert aux_status(volts, state) == expected


def test_aux_status_ignores_missing_values():
    assert aux_status(None, "asleep") == ""


def test_resting_limits_are_lower_and_editable():
    wl_on, cl_on, _, _ = DEFAULTS["aux_v"]
    wl_rest, cl_rest, _, _ = DEFAULTS["aux_v_rest"]
    assert wl_rest < wl_on and cl_rest < cl_on
    THRESHOLDS["aux_v_rest"] = (12.0, 11.6, None, None)     # as Settings would store it
    assert aux_status(11.9, "off") == "warn" and status("aux_v_rest", 11.5) == "crit"
