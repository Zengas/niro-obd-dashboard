from __future__ import annotations

import pytest

from nirodash.elm.isotp import IsoTpError, reassemble
from nirodash.elm.parser import ElmError, parse_response, parse_voltage, split_lines
from nirodash.obd.uds import Malformed, Negative, Positive, interpret, pick_final
from nirodash.transport.mock import segment_isotp


# ------------------------------------------------------------------ parser
def test_split_lines_strips_prompt_echo_and_lf():
    assert split_lines("ATI\r\nELM327 v1.5\r\n\r\n>", echo="ATI") == ["ELM327 v1.5"]


@pytest.mark.parametrize(
    "raw,err",
    [("NO DATA\r\r>", ElmError.NO_DATA), ("CAN ERROR\r\r>", ElmError.CAN_ERROR),
     ("BUFFER FULL\r>", ElmError.BUFFER_FULL), ("STOPPED\r\r>", ElmError.STOPPED), ("?\r\r>", ElmError.UNKNOWN_COMMAND),
     ("SEARCHING...\rUNABLE TO CONNECT\r\r>", ElmError.UNABLE_TO_CONNECT), ("BUS INIT: ...ERROR\r>", ElmError.BUS_INIT),
     ("ERR94\r>", ElmError.ERR), ("<RX ERROR\r>", ElmError.RX_ERROR), ("LV RESET\r>", ElmError.LV_RESET)],
)
def test_error_tokens(raw, err):
    r = parse_response(raw)
    assert err in r.errors and not r.ok and not r.frames


def test_frames_with_and_without_spaces():
    r1 = parse_response("7EC 06 41 00 BE 3F A8 13 00\r\r>")
    r2 = parse_response("7EC064100BE3FA81300\r\r>")
    assert r1.frames == [("7EC", bytes.fromhex("064100BE3FA81300"))]
    assert r2.frames == r1.frames


def test_searching_flag_and_text_lines():
    r = parse_response("SEARCHING...\r7E8064100BE3FA813\r\r>")
    assert r.searching and r.frames and r.ok
    r = parse_response("OK\r\r>")
    assert r.text_lines == ["OK"]


def test_odd_garbage_kept_as_text():
    r = parse_response("7EC1\r\r>")
    assert not r.frames and r.text_lines == ["7EC1"]


def test_parse_voltage():
    assert parse_voltage("12.6V") == 12.6
    assert parse_voltage("14.35 V") == 14.35
    assert parse_voltage("?") is None


# ------------------------------------------------------------------ isotp
def _frames(hdr: str, payload: bytes):
    return [(hdr, f) for f in segment_isotp(payload)]


@pytest.mark.parametrize("n", [1, 6, 7, 8, 13, 14, 62, 120, 300])
def test_roundtrip_lengths(n):
    payload = bytes((i * 7) & 0xFF for i in range(n))
    out = reassemble(_frames("7EC", payload))
    assert out == {"7EC": [payload]}


def test_sequence_wraps_past_F():
    payload = bytes(range(256)) * 1  # 256 bytes -> 37 CFs, seq wraps twice
    assert reassemble(_frames("7EC", payload))["7EC"] == [payload]


def test_missing_consecutive_frame_rejected():
    frames = _frames("7EC", bytes(range(40)))
    del frames[2]
    out = reassemble(frames)["7EC"]
    assert all(isinstance(m, IsoTpError) for m in out)


def test_duplicate_consecutive_frame_rejected():
    frames = _frames("7EC", bytes(range(40)))
    frames.insert(2, frames[1])
    out = reassemble(frames)["7EC"]
    assert isinstance(out[0], IsoTpError)


def test_incomplete_message_reported():
    frames = _frames("7EC", bytes(range(40)))[:-1]
    out = reassemble(frames)["7EC"]
    assert len(out) == 1 and isinstance(out[0], IsoTpError) and "incomplete" in out[0].reason


def test_interleaved_ecus_reassembled_independently():
    a, b = _frames("7EC", bytes(range(30))), _frames("7EA", bytes(range(100, 120)))
    mixed = [x for pair in zip(a, b) for x in pair] + a[len(b):] + b[len(a):]
    out = reassemble(mixed)
    assert out["7EC"] == [bytes(range(30))] and out["7EA"] == [bytes(range(100, 120))]


def test_cf_without_ff_and_bad_sf():
    out = reassemble([("7EC", bytes.fromhex("21AABBCCDDEEFF00")), ("7EC", bytes.fromhex("09AABB"))])
    assert all(isinstance(m, IsoTpError) for m in out["7EC"])


def test_short_first_frame_from_real_hvac():
    # Real capture (7B3 22F189): HVAC answers with a first frame announcing 7 bytes, then one CF.
    frames = [("7BB", bytes.fromhex("100762F189313030")), ("7BB", bytes.fromhex("2130AAAAAAAAAAAA"))]
    out = reassemble(frames)["7BB"]
    assert out[0] == bytes.fromhex("62F18931303030")


def test_first_frame_length_fits_in_frame():
    out = reassemble([("7EC", bytes.fromhex("100562F1873131AA"))])["7EC"]
    assert out == [bytes.fromhex("62F1873131")]


def test_flow_control_ignored_and_unknown_pci():
    out = reassemble([("7EC", bytes.fromhex("300000")), ("7EC", bytes.fromhex("F0"))])
    assert len(out["7EC"]) == 1 and isinstance(out["7EC"][0], IsoTpError)


# --------------------------------------------------------------------- uds
def test_interpret_positive_22():
    r = interpret("7EC", bytes.fromhex("220101"), bytes.fromhex("620101FFF7E7"))
    assert isinstance(r, Positive) and r.echo == b"\x01\x01" and r.data == bytes.fromhex("FFF7E7")


def test_interpret_negative_and_pending():
    req = bytes.fromhex("220101")
    assert isinstance(interpret("7EC", req, bytes.fromhex("7F2231")), Negative)
    final = pick_final("7EC", req, [bytes.fromhex("7F2278"), bytes.fromhex("62010101")])
    assert isinstance(final, Positive)
    assert interpret("7EC", req, bytes.fromhex("7F2231")).name == "requestOutOfRange"


def test_interpret_malformed():
    req = bytes.fromhex("220101")
    assert isinstance(interpret("7EC", req, bytes.fromhex("620102AA")), Malformed)
    assert isinstance(interpret("7EC", req, bytes.fromhex("5001")), Malformed)
    assert isinstance(interpret("7EC", req, b""), Malformed)
    assert isinstance(interpret("7EC", req, bytes.fromhex("7F22")), Malformed)
