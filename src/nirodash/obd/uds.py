"""Interpretation of reassembled diagnostic responses (OBD-II and UDS)."""

from __future__ import annotations

from dataclasses import dataclass

# ISO 14229-1 negative response codes (subset relevant to reading).
NRC_NAMES = {
    0x10: "generalReject",
    0x11: "serviceNotSupported",
    0x12: "subFunctionNotSupported",
    0x13: "incorrectMessageLengthOrInvalidFormat",
    0x14: "responseTooLong",
    0x21: "busyRepeatRequest",
    0x22: "conditionsNotCorrect",
    0x24: "requestSequenceError",
    0x25: "noResponseFromSubnetComponent",
    0x26: "failurePreventsExecutionOfRequestedAction",
    0x31: "requestOutOfRange",
    0x33: "securityAccessDenied",
    0x78: "requestCorrectlyReceived-ResponsePending",
    0x7E: "subFunctionNotSupportedInActiveSession",
    0x7F: "serviceNotSupportedInActiveSession",
}

RESPONSE_PENDING = 0x78


@dataclass(frozen=True)
class Positive:
    header: str
    service: int
    echo: bytes      # e.g. DID (22) / PID (01) / sub-function (19) echoed by the ECU
    data: bytes      # payload after SID + echo (byte 0 of the PID-file convention)
    raw: bytes       # full message incl. positive SID


@dataclass(frozen=True)
class Negative:
    header: str
    service: int
    nrc: int

    @property
    def name(self) -> str:
        return NRC_NAMES.get(self.nrc, f"NRC 0x{self.nrc:02X}")


@dataclass(frozen=True)
class Malformed:
    header: str
    reason: str
    raw: bytes


def echo_length(request: bytes) -> int:
    """How many request bytes after the SID are echoed in a positive response."""
    sid = request[0]
    if sid == 0x22:
        return 2               # one DID (multi-DID responses are split by the caller)
    if sid in (0x01, 0x02):
        return 1               # PID
    if sid == 0x09:
        return 1               # InfoType
    if sid == 0x06:
        return 1               # MID
    if sid == 0x19:
        return 1               # sub-function
    return 0                   # 03, 07, 0A


def interpret(header: str, request: bytes, message: bytes) -> Positive | Negative | Malformed:
    sid = request[0]
    if not message:
        return Malformed(header, "empty message", message)
    if message[0] == 0x7F:
        if len(message) < 3:
            return Malformed(header, "short negative response", message)
        return Negative(header, message[1], message[2])
    if message[0] != (sid + 0x40) & 0xFF:
        return Malformed(header, f"unexpected response SID 0x{message[0]:02X}", message)
    n = echo_length(request)
    echo = message[1 : 1 + n]
    if n and echo != request[1 : 1 + n]:
        return Malformed(header, f"echo mismatch {echo.hex()} vs {request[1:1 + n].hex()}", message)
    return Positive(header, sid, bytes(echo), bytes(message[1 + n :]), bytes(message))


def pick_final(header: str, request: bytes, messages: list[bytes]) -> Positive | Negative | Malformed | None:
    """Choose the final answer from one ECU, skipping 'response pending' (0x78) NRCs."""
    final = None
    for msg in messages:
        r = interpret(header, request, msg)
        if isinstance(r, Negative) and r.nrc == RESPONSE_PENDING:
            final = final or r
            continue
        final = r
    return final
