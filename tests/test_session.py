from __future__ import annotations

import json

import pytest

from nirodash.elm.isotp import reassemble
from nirodash.elm.parser import ElmError, parse_response
from nirodash.elm.session import Elm327Session
from nirodash.obd.uds import Negative, Positive
from nirodash.safety.guard import ForbiddenCommandError
from nirodash.transport.capture import CaptureWriter, mask_vin_in_reply
from nirodash.transport.mock import MockTransport, SimulatedCar, replay_transport, simulator_transport


@pytest.fixture
async def session():
    t, car = simulator_transport("ready", latency=0.001)
    s = Elm327Session(t)
    await s.connect()
    yield s, car
    await s.close()


async def test_init_and_adapter_info(session):
    s, car = session
    assert "ELM327" in s.info.version
    assert s.info.voltage == pytest.approx(13.1)   # real READY reading
    assert s.info.protocol == "6"
    assert car.headers and not car.echo and not car.spaces


async def test_read_vin_functional(session):
    s, _ = session
    vin, src = await s.read_vin()
    assert vin == SimulatedCar.VIN and "09 02" in src


async def test_uds_request_and_negative(session):
    s, _ = session
    r = await s.request("7E4", "22F187")
    assert isinstance(r.responses["7EC"], Positive)
    r = await s.request("7E4", "220199")
    assert isinstance(r.responses["7EC"], Negative) and r.responses["7EC"].nrc == 0x31


async def test_forbidden_never_reaches_transport(session):
    s, car = session
    await s.set_header("7E4")
    before = car.tick
    for bad in ("04", "14FFFFFF", "2E010100", "1003", "ATPP0CON", "ATCAF0", "3E00", "1101"):
        with pytest.raises(ForbiddenCommandError):
            await s.send(bad)
    with pytest.raises(ForbiddenCommandError):
        await s.request("7E4", "2E010100")
    assert car.tick == before  # nothing reached the simulated adapter
    # transport also refuses raw strings / bytes
    with pytest.raises(ForbiddenCommandError):
        await s.transport.write("0100")  # type: ignore[arg-type]


async def test_car_off_no_data():
    t, car = simulator_transport("asleep", latency=0.001)
    s = Elm327Session(t)
    await s.connect()
    assert not await s.probe_car()
    r = await s.request("7E4", "220101", retries=0)
    assert ElmError.NO_DATA in r.errors and r.no_data
    vin, _ = await s.read_vin()
    assert vin is None


async def test_timeout_when_adapter_silent():
    t = MockTransport(lambda cmd: "", latency=0.001)
    s = Elm327Session(t)
    await t.open()
    ex = await s.send("ATI", timeout=0.1)
    assert ex.timed_out and ElmError.TIMEOUT in ex.parsed.errors


async def test_capture_and_replay_roundtrip(tmp_path):
    path = tmp_path / "cap.jsonl"
    t, _ = simulator_transport("ready", latency=0.001)
    cap = CaptureWriter(path, "sim", mask_vin=True)
    s = Elm327Session(t, capture=cap)
    await s.connect()
    vin, _ = await s.read_vin()
    await s.request("7E4", "22F187")
    cap.close()
    await s.close()
    recs = [json.loads(x) for x in path.read_text().splitlines()]
    assert recs[0]["type"] == "meta" and any(r.get("cmd") == "0902" for r in recs)
    assert SimulatedCar.VIN[-6:].encode().hex().upper() not in path.read_text()

    s2 = Elm327Session(replay_transport(path))
    await s2.connect()
    vin2, _ = await s2.read_vin()
    assert vin2 == SimulatedCar.VIN[:11] + "000000"
    r = await s2.request("7E4", "22F187")
    assert isinstance(r.responses["7EC"], Positive)


def test_mask_vin_multiframe():
    car = SimulatedCar()
    car.headers, car.spaces, car.echo = True, False, False
    reply = car.handle("0902")
    masked = mask_vin_in_reply("0902", reply)
    assert masked != reply
    msgs = reassemble(parse_response(masked).frames)
    for hdr in ("7EA",):   # on the real car only the VCU answers 09 02 with the VIN
        payload = msgs[hdr][0]
        assert payload[3:20] == (SimulatedCar.VIN[:11] + "000000").encode()
    assert mask_vin_in_reply("0100", reply) == reply


async def test_late_reply_after_timeout_is_discarded():
    """A reply that arrives after its command timed out must not be taken as the next command's reply."""
    t, car = simulator_transport("ready", latency=0.001)
    s = Elm327Session(t)
    await s.connect()
    t._latency = 0.4                      # adapter becomes slow
    ex = await s.send("ATRV", timeout=0.1)
    assert ex.timed_out and s._dirty
    t._latency = 0.001
    ex2 = await s.send("ATI", timeout=1.0)
    assert not ex2.timed_out and "ELM327" in ex2.raw and "V\r" not in ex2.raw.replace("v1.5", "")
    assert not s._dirty
    await s.close()


async def test_cancelled_request_does_not_poison_next_command():
    import asyncio

    t, car = simulator_transport("ready", latency=0.001)
    s = Elm327Session(t)
    await s.connect()
    t._latency = 0.3
    task = asyncio.create_task(s.request("7DF", "0902"))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    t._latency = 0.001
    r = await s.request("7E4", "22F187")       # must not receive the late VIN frames
    assert isinstance(r.responses.get("7EC"), Positive)
    await s.close()


def test_capture_meta_masks_bluetooth_address(tmp_path):
    from nirodash.transport.capture import CaptureWriter, mask_mac

    assert mask_mac("BLE XX:XX:XX:XX:5B:94 (svc 18f0)") == "BLE XX:XX:XX:XX:5B:94 (svc 18f0)"
    cw = CaptureWriter(tmp_path / "c.jsonl", "BLE XX:XX:XX:XX:5B:94", mask_vin=True)
    cw.close()
    assert "F5:88" not in (tmp_path / "c.jsonl").read_text()
