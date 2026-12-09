"""Poller + car-state detection against real SG2 captures (replayed) and the simulator."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from nirodash.elm.session import Elm327Session
from nirodash.obd.carstate import CarState, classify
from nirodash.obd.derived import derive
from nirodash.obd.pids import load_all
from nirodash.poller import DTC_REQUEST_ID, PollConfig, Poller
from nirodash.transport.mock import replay_transport, simulator_transport

FIX = Path(__file__).parent / "fixtures"


def test_classify_rules():
    assert classify(13.1, True, 2.1) is CarState.READY
    assert classify(13.1, True, -7.2) is CarState.CHARGING
    assert classify(11.9, True, 0.0) is CarState.OFF
    assert classify(12.4, False, None) is CarState.ASLEEP
    assert classify(None, True, 0.0) is CarState.UNKNOWN


def test_derive():
    d = derive({"hv_voltage": 400.0, "hv_current": -10.0, "cum_discharge_kwh": 2721.8, "cum_charge_kwh": 2900.7,
                "odometer_km": 14187}, {"cell_v": {0: 4.14, 1: 4.16, 2: 4.15}, "module_t": {0: 13.0, 1: 14.0}})
    assert d["hv_power_kw"] == -4.0
    assert d["cell_delta_mv"] == 20 and d["cell_max_idx"] == 2 and d["cell_min_idx"] == 1
    assert d["module_t_max"] == 14.0 and d["lifetime_kwh_100km"] == 19.2
    assert d["lifetime_efficiency_pct"] == 93.8


async def _run(path: Path, wanted: set[str], seconds: float = 1.5, cfg: PollConfig | None = None):
    s = Elm327Session(replay_transport(path))
    await s.connect()
    snaps = []
    p = Poller(s, load_all(), cfg or PollConfig(fast_s=0.2, medium_s=0.3, slow_s=0.5, state_s=0.5),
               publish=snaps.append)
    p.set_wanted(wanted)
    task = asyncio.create_task(p.run())
    await asyncio.sleep(seconds)
    p.stop()
    await asyncio.wait_for(task, 5)
    await s.close()
    return p, snaps


@pytest.mark.parametrize("fixture,state", [
    ("sg2_on_20261209.jsonl", CarState.READY),
    ("sg2_ready_moving_20261209.jsonl", CarState.READY),
    ("sg2_charging_ac_20261209.jsonl", CarState.CHARGING),
    ("sg2_off_20261209.jsonl", CarState.OFF),
])
async def test_state_from_real_captures(fixture, state):
    p, snaps = await _run(FIX / fixture, {"bms_0101"}, seconds=0.8)
    assert p.state is state


async def test_poller_decodes_battery_and_derives():
    wanted = {"bms_0101", "bms_0102", "bms_0103", "bms_0104", "bms_0105", "bcm_c00b", DTC_REQUEST_ID}
    p, snaps = await _run(FIX / "sg2_on_20261209.jsonl", wanted)
    last = snaps[-1]
    assert last.values["soc_display"] == 91.5 and last.values["soh"] == 100.0
    assert len(last.arrays["cell_v"]) == 96 and len(last.arrays["module_t"]) == 16
    assert last.derived["cell_count"] == 96 and last.derived["cell_delta_mv"] == 20
    assert last.values["dtc_stored_count"] == 0 and last.values["dtc_pending_count"] == 0
    assert last.values["tp_fl"] == pytest.approx(2.39, abs=0.01)
    assert last.state == "ready"


async def test_odometer_kept_after_cluster_stops_answering():
    p, snaps = await _run(FIX / "sg2_charging_ac_20261209.jsonl", {"bms_0101", "clu_b002"})
    assert p.snapshot.values["odometer_km"] == 14187


async def test_poller_stops_when_car_asleep():
    t, car = simulator_transport("asleep", latency=0.001)
    s = Elm327Session(t)
    await s.connect()
    p = Poller(s, load_all(), PollConfig(state_s=0.1, idle_probe_s=0.05, sleep_stop_s=0.3))
    await asyncio.wait_for(p.run(), 5)
    assert p.stopped_for_sleep and p.state is CarState.ASLEEP
    await s.close()
