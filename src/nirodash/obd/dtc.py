"""Diagnostic trouble codes: decoding, status bits, failure types, descriptions.

* OBD-II (SAE J1979, modes 03/07/0A): 2-byte DTCs, response ``<count> <A B>...``.
* UDS (ISO 14229, 0x19 02): 3-byte DTC (2 bytes = SAE J2012 code + failure
  type byte) followed by a status byte.
* Descriptions for GENERIC codes come from ``data/dtc_generic.csv`` (OBDex,
  CC0). Manufacturer-range codes are never described (no reliable source):
  "manufacturer-specific – description not available". Nothing is invented.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources

_LETTERS = "PCBU"

# ISO 14229-1 DTC status byte (statusOfDTC), bit -> (key, short label en)
STATUS_BITS: tuple[tuple[int, str], ...] = (
    (0, "test_failed"),
    (1, "test_failed_this_cycle"),
    (2, "pending"),
    (3, "confirmed"),
    (4, "not_completed_since_clear"),
    (5, "failed_since_clear"),
    (6, "not_completed_this_cycle"),
    (7, "warning_indicator"),
)

# SAE J2012-DA failure type byte (FTB) - the subset whose names are unambiguous.
# Anything else is shown as "FTB 0xNN".
FTB_NAMES: dict[int, str] = {
    0x00: "no sub-type information",
    0x01: "general electrical failure",
    0x02: "general signal failure",
    0x04: "system internal failure",
    0x11: "circuit short to ground",
    0x12: "circuit short to battery",
    0x13: "circuit open",
    0x14: "circuit short to ground or open",
    0x15: "circuit short to battery or open",
    0x16: "circuit voltage below threshold",
    0x17: "circuit voltage above threshold",
    0x1C: "circuit voltage out of range",
    0x1F: "circuit intermittent",
    0x21: "signal amplitude < minimum",
    0x22: "signal amplitude > maximum",
    0x23: "signal stuck low",
    0x24: "signal stuck high",
    0x29: "signal invalid",
    0x2F: "signal erratic",
    0x49: "internal electronic failure",
    0x4B: "over temperature",
    0x54: "missing calibration",
    0x55: "not configured",
    0x62: "signal compare failure",
    0x64: "signal plausibility failure",
    0x68: "event information",
    0x71: "actuator stuck",
    0x72: "actuator stuck open",
    0x73: "actuator stuck closed",
    0x81: "invalid serial data received",
    0x82: "alive / sequence counter incorrect",
    0x84: "signal below allowable range",
    0x85: "signal above allowable range",
    0x86: "signal invalid",
    0x87: "missing message",
    0x88: "bus off",
    0x92: "performance or incorrect operation",
    0x96: "component internal failure",
    0x98: "component or system over temperature",
}


def obd_code(a: int, b: int) -> str:
    """Two DTC bytes -> 'P0A7F' (SAE J2012 / ISO 15031-6 encoding)."""
    return f"{_LETTERS[a >> 6]}{(a >> 4) & 0x3}{a & 0xF:X}{b >> 4:X}{b & 0xF:X}"


def is_manufacturer_range(code: str) -> bool:
    """True for manufacturer-controlled ranges per SAE J2012."""
    letter, d1 = code[0], code[1]
    if letter == "P":
        return d1 == "1" or (d1 == "3" and code[2] in "0123")   # P1xxx, P30xx-P33xx
    return d1 in "12"                                          # B1/B2, C1/C2, U1/U2


@lru_cache(maxsize=1)
def _generic_table() -> dict[str, str]:
    text = resources.files("nirodash.data").joinpath("dtc_generic.csv").read_text(encoding="utf-8")
    rows = csv.reader(line for line in text.splitlines() if line and not line.startswith("#"))
    next(rows, None)
    return {r[0]: r[1] for r in rows if len(r) >= 2}


DESC_MANUFACTURER = "manufacturer"
DESC_GENERIC = "generic"
DESC_UNKNOWN = "generic_unknown"


def describe(code: str) -> tuple[str | None, str]:
    """Return (English title or None, kind). Never invents a description."""
    if is_manufacturer_range(code):
        return None, DESC_MANUFACTURER
    title = _generic_table().get(code)
    return (title, DESC_GENERIC) if title else (None, DESC_UNKNOWN)


@dataclass
class Dtc:
    code: str                    # e.g. P0A7F
    ftb: int | None = None       # UDS failure type byte
    status: int | None = None    # UDS status byte
    source: str = ""             # "uds" | "obd03" | "obd07" | "obd0A"
    ecu: str = ""                # response header, e.g. 7EC

    @property
    def full_code(self) -> str:
        return self.code if self.ftb is None else f"{self.code}-{self.ftb:02X}"

    @property
    def ftb_name(self) -> str:
        if self.ftb is None:
            return ""
        return FTB_NAMES.get(self.ftb, f"FTB 0x{self.ftb:02X}")

    def flags(self) -> list[str]:
        if self.status is None:
            return []
        return [name for bit, name in STATUS_BITS if self.status >> bit & 1]

    @property
    def failing_now(self) -> bool:
        """Status bit 0 (testFailed): the fault is present at the moment of reading."""
        return bool(self.status is not None and self.status & 0x01)

    @property
    def active(self) -> bool:
        """Confirmed or currently failing (what a user would call an active fault)."""
        if self.status is None:
            return self.source in ("obd03", "obd0A")
        return bool(self.status & 0b1001)


@dataclass
class DtcResult:
    ecu: str
    dtcs: list[Dtc] = field(default_factory=list)
    availability_mask: int | None = None
    error: str = ""              # NRC name / "no response" / malformed
    nrc: int | None = None
    mask: str = "FF"             # status mask that was accepted


def parse_obd_dtcs(data: bytes, mode: str, ecu: str) -> list[Dtc]:
    """Mode 03/07/0A positive data (after the SID): <count> then 2-byte DTCs."""
    if not data:
        return []
    count, body = data[0], data[1:]
    out = []
    for i in range(0, min(len(body), count * 2) - 1, 2):
        a, b = body[i], body[i + 1]
        if a == 0 and b == 0:
            continue
        out.append(Dtc(obd_code(a, b), source=f"obd{mode}", ecu=ecu))
    return out


def parse_uds_19_02(data: bytes, ecu: str) -> DtcResult:
    """0x19 02 positive data after '59 02': <availability mask> then (3-byte DTC, status) records."""
    res = DtcResult(ecu)
    if not data:
        res.error = "empty response"
        return res
    res.availability_mask = data[0]
    body = data[1:]
    if len(body) % 4:
        res.error = f"malformed record list ({len(body)} bytes)"
        body = body[: len(body) - len(body) % 4]
    for i in range(0, len(body), 4):
        hi, mid, ftb, status = body[i : i + 4]
        if status == 0 and hi == mid == ftb == 0:
            continue
        res.dtcs.append(Dtc(obd_code(hi, mid), ftb=ftb, status=status, source="uds", ecu=ecu))
    return res


def parse_uds_19_01(data: bytes) -> int | None:
    """0x19 01 positive data after '59 01': <avail mask> <format> <count hi> <count lo>."""
    if len(data) < 4:
        return None
    return int.from_bytes(data[2:4], "big")
