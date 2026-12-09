"""Proof that the safety guard only lets read-only commands through.

SECURITY-CRITICAL tests. See CLAUDE.md section 1.
"""

from __future__ import annotations

import copy
import dataclasses
import logging
import pickle

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from nirodash.safety import allowlist as AL
from nirodash.safety.guard import (
    AuthorizedCommand,
    CommandKind,
    ForbiddenCommandError,
    SafeCommandGuard,
    normalise,
    verify_authorized,
)


@pytest.fixture
def g() -> SafeCommandGuard:
    return SafeCommandGuard()


@pytest.fixture
def bms(g: SafeCommandGuard) -> SafeCommandGuard:
    g.authorize("ATSH7E4")
    return g


# ---------------------------------------------------------------- allowed set
@pytest.mark.parametrize(
    "cmd",
    ["ATZ", "atz", "AT Z", "ATE0", "ATL0", "ATS0", "ATH1", "ATSP6", "ATSP0", "ATDP", "ATDPN",
     "ATRV", "ATI", "AT@1", "ATAT1", "ATST32", "ATSH7E4", "ATSH 7DF", "ATCRA7EC", "ATCRA",
     "ATAR", "ATMA", "ATCAF1", "ATD", "ATD0", "ATWS", "ATCFC1", "ATPC", "ATTP6", "ATSH7F7"],
)
def test_allowed_at(g, cmd):
    out = g.authorize(cmd)
    assert out.kind is CommandKind.AT
    assert out.wire_bytes().endswith(b"\r") and b"\r" not in out.wire_bytes()[:-1]


@pytest.mark.parametrize(
    "cmd", ["0100", "010C", "010C0D", "0902", "03", "07", "0A", "0201 00", "0601", "01 00 20 40 60 80 A0"]
)
def test_allowed_obd_functional(g, cmd):
    out = g.authorize(cmd)
    assert out.kind is CommandKind.OBD and out.header == "7DF"


@pytest.mark.parametrize(
    "cmd", ["220101", "22 01 01", "22f190", "22B002C00B", "220101010201 03", "1902FF", "1901FF", "190A",
            "1904 C11600 FF", "1906C1160001"]
)
def test_allowed_uds_physical(bms, cmd):
    out = bms.authorize(cmd)
    assert out.kind is CommandKind.UDS and out.header == "7E4"


# ------------------------------------------------------------- forbidden: SID
@pytest.mark.parametrize("sid", sorted(AL.FORBIDDEN_SERVICES_DOC))
@pytest.mark.parametrize("header_first", [None, "ATSH7E4", "ATSH7DF", "ATSH7A0"])
def test_every_documented_forbidden_service_rejected(g, sid, header_first):
    if header_first:
        g.authorize(header_first)
    for payload in (bytes([sid]), bytes([sid, 0x01]), bytes([sid, 0x03]), bytes([sid, 0x01, 0x01]),
                    bytes([sid, 0xFF, 0xFF, 0xFF])):
        for text in (payload.hex(), payload.hex().upper(), " ".join(f"{b:02x}" for b in payload)):
            with pytest.raises(ForbiddenCommandError):
                g.authorize(text)


@pytest.mark.parametrize("sid", range(256))
def test_exhaustive_sid_space_only_allowlisted_pass(bms, sid):
    """Try each of the 256 first bytes with a range of lengths: only allowed SIDs ever pass."""
    accepted = False
    for tail in (b"", b"\x00", b"\x01\x01", b"\x02\xff", b"\x01\x01\x01\x02", b"\xc1\x16\x00\xff",
                 b"\x01\x02\x03\x04\x05\x06"):
        try:
            cmd = bms.authorize((bytes([sid]) + tail).hex())
        except ForbiddenCommandError:
            continue
        accepted = True
        assert cmd.service == sid
    if accepted:
        assert sid in AL.ALL_SERVICES_ALLOWED
    if sid in AL.FORBIDDEN_SERVICES_DOC or sid == 0x3E:
        assert not accepted


def test_clear_dtc_mode04_impossible_in_all_spellings(g):
    for text in ("04", "04 ", " 04", "0 4", "4", "004", "0x04", "04\r", "\r04", "04\n", "04;", "04\t",
                 "０４", "04" + "​"):
        with pytest.raises(ForbiddenCommandError):
            g.authorize(text)


def test_uds_clear_14_impossible(bms):
    for text in ("14FFFFFF", "14 ff ff ff", "14", "14FF"):
        with pytest.raises(ForbiddenCommandError):
            bms.authorize(text)


def test_tester_present_disabled(bms):
    assert AL.TESTER_PRESENT_ENABLED is False
    for text in ("3E80", "3E00", "3E"):
        with pytest.raises(ForbiddenCommandError):
            bms.authorize(text)


# --------------------------------------------------------- forbidden: UDS 19
@pytest.mark.parametrize("sub", [s for s in range(256) if s not in AL.UDS_19_SUBFUNCTIONS])
def test_19_unknown_subfunctions_rejected(bms, sub):
    for n in range(0, 5):
        with pytest.raises(ForbiddenCommandError):
            bms.authorize((bytes([0x19, sub]) + b"\xff" * n).hex())


@pytest.mark.parametrize("text", ["19", "1902", "1902FFFF", "190AFF", "1904C11600", "1906C116000102"])
def test_19_wrong_lengths_rejected(bms, text):
    with pytest.raises(ForbiddenCommandError):
        bms.authorize(text)


# ---------------------------------------------------------- shapes & headers
@pytest.mark.parametrize("text", ["22", "2201", "220101FF", "22010101", "22010101020103FF"])
def test_22_bad_lengths(bms, text):
    with pytest.raises(ForbiddenCommandError):
        bms.authorize(text)


@pytest.mark.parametrize("text", ["01", "0301", "0700", "0A00", "06", "0601FF", "09", "090201", "0201",
                                  "020100FF", "0100204060 80A0C0"])
def test_obd_malformed(g, text):
    with pytest.raises(ForbiddenCommandError):
        g.authorize(text)


def test_uds_requires_physical_header(g):
    with pytest.raises(ForbiddenCommandError):
        g.authorize("220101")          # default header is 7DF
    g.authorize("ATSH7E4")
    g.authorize("220101")
    g.authorize("ATSH7DF")
    with pytest.raises(ForbiddenCommandError):
        g.authorize("1902FF")
    g.authorize("ATSH7E4")
    g.authorize("ATZ")                  # reset restores functional header
    with pytest.raises(ForbiddenCommandError):
        g.authorize("220101")


def test_header_change_does_not_unlock_writes(g):
    for hdr in ("ATSH7E4", "ATSH7A0", "ATSH7C6", "ATSH700", "ATSH7F7"):
        g.authorize(hdr)
        for text in ("2E010100", "2F010103", "3101FF00", "1003", "1101", "2701", "14FFFFFF", "04", "85 02",
                     "2803 01", "3D 14 00 00 01", "3400", "3E00"):
            with pytest.raises(ForbiddenCommandError):
                g.authorize(text)


def test_odd_digit_frame_count_suffix_rejected(bms):
    for text in ("2201011", "0100 1", "031"):
        with pytest.raises(ForbiddenCommandError):
            bms.authorize(text)


# ------------------------------------------------------------- forbidden: AT
@pytest.mark.parametrize("text", list(AL.FORBIDDEN_AT_EXAMPLES_DOC) + [
    "ATPP 0C SV 0A", "atpp0con", "at@3 x", "ATSH 18 DA 10 F1", "ATSH800", "ATSH6FF", "ATSHFFF", "ATFC SH 7E0",
    "ATSP A6", "ATZ ATCAF0", "ATZ;ATPP0CON", "ATZ\rATPP0CON", "ATZ\nATCAF0", "ATZ\t", "AT", "ATE2", "ATH2",
    "ATST", "ATST1", "ATST123", "ATCRA7E", "ATCRA12345678", "ATI\x00",
])
def test_forbidden_at(g, text):
    with pytest.raises(ForbiddenCommandError):
        g.authorize(text)


# ------------------------------------------------------- normalisation edge
@pytest.mark.parametrize("raw", [None, b"ATZ", 0x04, ["ATZ"], "", "   ", "A" * 65, "01-00", "01,00",
                                 "01:00", "ＡＴＺ", "AТZ"])  # last has Cyrillic 'Т'
def test_normalise_rejects(raw):
    with pytest.raises(ForbiddenCommandError):
        normalise(raw)


@pytest.mark.parametrize("raw", ["0x0100", "0X22F190", "0b0100", "h0100", "GG"])
def test_non_hex_requests_rejected(bms, raw):
    with pytest.raises(ForbiddenCommandError):
        bms.authorize(raw)


def test_multiline_input_rejected(bms):
    for text in ("220101\r220102", "220101\n04", "ATSH7E4\r\n2E0101", "220101\r", "\r", "\n"):
        with pytest.raises(ForbiddenCommandError):
            bms.authorize(text)


# ------------------------------------------------------- AuthorizedCommand
def test_authorized_command_cannot_be_forged():
    with pytest.raises(ForbiddenCommandError):
        AuthorizedCommand("04", CommandKind.OBD, 4, "7DF", object())


def test_authorized_command_immutable_and_uncloneable(g):
    cmd = g.authorize("0100")
    with pytest.raises(AttributeError):
        cmd.text = "04"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        cmd._text = "04"  # type: ignore[misc]
    for fn in (copy.copy, copy.deepcopy, pickle.dumps):
        with pytest.raises(TypeError):
            fn(cmd)
    with pytest.raises(TypeError):
        dataclasses.replace(cmd, text="04")  # type: ignore[type-var]
    assert "0100" in repr(cmd)


def test_verify_authorized_rejects_non_guard_objects():
    for obj in ("0100", b"0100\r", object(), None):
        with pytest.raises(ForbiddenCommandError):
            verify_authorized(obj)


def test_verify_authorized_accepts_genuine(bms):
    assert verify_authorized(bms.authorize("220101")) == b"220101\r"
    assert verify_authorized(bms.authorize("ATRV")) == b"ATRV\r"


def test_verify_authorized_revalidates_tampered(bms):
    cmd = bms.authorize("220101")
    object.__setattr__(cmd, "_text", "2E010100")  # simulate memory tampering
    with pytest.raises(ForbiddenCommandError):
        verify_authorized(cmd)


def test_check_is_side_effect_free(g):
    assert g.check("ATSH7E4") is None
    assert g.header == "7DF"
    assert g.check("04") is not None
    assert g.check("220101") is not None


def test_rejections_are_audit_logged(g, caplog):
    with caplog.at_level(logging.WARNING, logger="nirodash.safety.audit"):
        with pytest.raises(ForbiddenCommandError):
            g.authorize("04")
    assert any("BLOCKED" in r.message for r in caplog.records)


def test_no_bypass_switches_exist():
    import nirodash.safety.guard as guard_mod

    names = {n.lower() for n in dir(guard_mod) + dir(SafeCommandGuard)}
    for bad in ("bypass", "unsafe", "advanced", "disable", "override", "debug", "allow_all", "force"):
        assert not any(bad in n for n in names), bad


# ----------------------------------------------------------------- fuzzing
_alphabet = st.sampled_from(list("0123456789ABCDEFabcdef ATSHPZ@\r\n\t;x") + ["AT", "ATSH7E4", "04", "2E", "22"])


@settings(max_examples=3000, deadline=None)
@given(prefix=st.sampled_from([None, "ATSH7E4", "ATSH7DF", "ATSH7A0"]), parts=st.lists(_alphabet, max_size=12))
def test_fuzz_anything_accepted_is_readonly(prefix, parts):
    g = SafeCommandGuard()
    if prefix:
        g.authorize(prefix)
    text = "".join(parts)
    try:
        cmd = g.authorize(text)
    except ForbiddenCommandError:
        return
    if cmd.kind is CommandKind.AT:
        assert any(p.fullmatch(cmd.text) for p in AL.AT_ALLOWED_PATTERNS)
        assert not cmd.text.startswith(("ATPP", "AT@3", "ATBR", "ATCAF0", "ATFC", "ATCE", "ATCP"))
    else:
        assert cmd.service in AL.ALL_SERVICES_ALLOWED
        if cmd.kind is CommandKind.UDS:
            assert cmd.header != "7DF"
    assert "\r" not in cmd.text and "\n" not in cmd.text


@settings(max_examples=2000, deadline=None)
@given(data=st.binary(min_size=1, max_size=7))
def test_fuzz_binary_requests(data):
    g = SafeCommandGuard()
    g.authorize("ATSH7E4")
    try:
        cmd = g.authorize(data.hex())
    except ForbiddenCommandError:
        assert True
        return
    assert data[0] in AL.ALL_SERVICES_ALLOWED
    assert cmd.service == data[0]
