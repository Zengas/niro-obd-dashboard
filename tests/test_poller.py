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
    assert classify(13.6, True, -200.1, 2500) is CarState.READY        # regen while driving
    assert classify(13.1, True, -7.2, 0) is CarState.CHARGING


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


def _drive_samples():
    import json

    from nirodash.elm.isotp import reassemble
    from nirodash.elm.parser import parse_response
    from nirodash.obd.pids import decode

    req = next(r for r in load_all()["BMS"].requests if r.id == "bms_0101")
    hdr, out = "7DF", []
    for line in (FIX / "sg2_drive_8km_20261209.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["type"] != "exchange":
            continue
        if r["cmd"].startswith("ATSH"):
            hdr = r["cmd"][4:]
        if (hdr, r["cmd"]) != ("7E4", "220101"):
            continue
        for items in reassemble(parse_response(r["resp"]).frames).values():
            out += [(r["t"], decode(req, m[3:]).values) for m in items if isinstance(m, bytes) and m[0] == 0x62]
    return out


def test_regen_while_driving_is_never_charging():
    samples = _drive_samples()
    regen = [v for _, v in samples if v["hv_current"] < -0.5]
    assert len(regen) > 40 and min(v["hv_current"] for v in regen) <= -200      # real -200 A regen
    for v in regen:
        assert classify(13.6, True, v["hv_current"], v.get("motor_rpm")) is CarState.READY


def test_drive_energy_matches_bms_counters():
    """Integrated V*I must agree with the BMS cumulative counters (verifies current scale and sign)."""
    s = _drive_samples()
    out = inn = 0.0
    for (t0, a), (t1, b) in zip(s, s[1:]):
        if t1 - t0 > 5:
            continue
        p = (a["hv_voltage"] * a["hv_current"] + b["hv_voltage"] * b["hv_current"]) / 2000
        e = p * (t1 - t0) / 3600
        out, inn = (out + e, inn) if e > 0 else (out, inn - e)
    d_out = s[-1][1]["cum_discharge_kwh"] - s[0][1]["cum_discharge_kwh"]
    d_in = s[-1][1]["cum_charge_kwh"] - s[0][1]["cum_charge_kwh"]
    assert abs(out - d_out) < 0.2 and abs(inn - d_in) < 0.2       # 2.06 vs 2.0 kWh, 0.55 vs 0.5 kWh
    assert s[0][1]["motor_rpm"] != 0 or any(v["motor_rpm"] for _, v in s)


def test_charging_needs_consecutive_samples():
    p = Poller.__new__(Poller)
    from nirodash.poller import Snapshot

    p.snapshot, p._state, p._bms_answered, p._charge_votes = Snapshot(adapter_v=13.1), CarState.READY, True, 0
    p.on_state, p.on_log, p.publish = (lambda s: None), (lambda m: None), (lambda s: None)
    from nirodash.obd.trip import TripComputer

    p.trip = TripComputer()
    p.snapshot.values.update({"hv_current": -7.0, "motor_rpm": 0})
    import asyncio

    for expected in (CarState.READY, CarState.READY, CarState.CHARGING):
        asyncio.run(p._update_state(read_voltage=False))
        assert p.state is expected


def test_trip_computer_on_real_drive():
    from nirodash.obd.trip import TripComputer

    tc = TripComputer()
    for t, v in _drive_samples():
        tc.add_power(t, v["hv_voltage"] * v["hv_current"] / 1000, charging=False)
    vals = tc.as_values()
    assert vals["trip_kwh_out"] == pytest.approx(2.06, abs=0.02)
    assert vals["trip_kwh_regen"] == pytest.approx(0.55, abs=0.02)
    assert vals["trip_max_power_kw"] == pytest.approx(59.7, abs=0.1) and vals["trip_max_regen_kw"] == pytest.approx(-81.9, abs=0.1)
    tc.add_speed(0, 50)
    tc.add_speed(3.6, 50)          # 3.6 s at 50 km/h = 50 m
    assert tc.trip.km == pytest.approx(0.05)
    tc.add_speed(100, 50)          # 96 s gap -> not integrated
    assert tc.trip.km == pytest.approx(0.05)


def test_trip_charging_energy():
    from nirodash.obd.trip import TripComputer

    tc = TripComputer()
    for k in range(0, 3601, 2):
        tc.add_power(float(k), -7.0, charging=True)
    assert tc.as_values()["charge_session_kwh"] == pytest.approx(7.0, abs=0.01)
    assert tc.trip.kwh_regen == 0


async def test_incomplete_bms_reply_is_not_asleep():
    """Real capture 2026-12-10 (sg2_charging_ac24a_wakeup): while the car woke up the BMS sent only
    the first frame ('incomplete message: 6/62 bytes'). That is an answer, not ASLEEP."""
    from nirodash.elm.isotp import IsoTpError
    from nirodash.elm.session import RequestResult

    class StubSession:
        async def request(self, tx, req, **_kw):
            return RequestResult(tx, req, isotp_errors=[IsoTpError("7EC", "incomplete message: 6/62 bytes")])

        async def read_voltage(self):
            return 13.6

    p = Poller(StubSession(), load_all())
    for _ in range(3):
        await p._execute("bms_0101")
        assert p._bms_answered and p.state is not CarState.ASLEEP

async def test_asleep_needs_two_silent_polls():
    t, car = simulator_transport("asleep", latency=0.001)
    s = Elm327Session(t)
    await s.connect()
    p = Poller(s, load_all())
    await p._execute("bms_0101")
    assert p._bms_answered            # one silent poll is not enough
    await p._execute("bms_0101")
    assert not p._bms_answered and p.state is CarState.ASLEEP
    await s.close()


def test_charge_sessions_and_equivalent_cycles():
    d = derive({"cum_charge_kwh": 2902.2, "ac_charge_count": 84, "dc_charge_count": 53}, {})
    assert d["charge_count_total"] == 137
    assert d["equivalent_full_cycles"] == 44.8          # 2902.2 kWh / 64.8 kWh
