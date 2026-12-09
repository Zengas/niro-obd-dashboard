"""Parsing of raw ELM327 text responses.

Assumes the session configured ``ATE0 ATL0 ATS0 ATH1`` (echo off, no
linefeeds, no spaces, headers on), but is tolerant of clones that ignore some
of these (spaces, LF, echo of the command, ``0:`` style multi-frame output).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum


class ElmError(Enum):
    NO_DATA = "NO DATA"
    CAN_ERROR = "CAN ERROR"
    BUFFER_FULL = "BUFFER FULL"
    STOPPED = "STOPPED"
    UNKNOWN_COMMAND = "?"
    UNABLE_TO_CONNECT = "UNABLE TO CONNECT"
    BUS_INIT = "BUS INIT ERROR"
    BUS_BUSY = "BUS BUSY"
    BUS_ERROR = "BUS ERROR"
    DATA_ERROR = "DATA ERROR"
    RX_ERROR = "RX ERROR"
    FB_ERROR = "FB ERROR"
    LV_RESET = "LV RESET"
    ACT_ALERT = "ACT ALERT"
    ERR = "ERR"
    TIMEOUT = "TIMEOUT"  # produced by the session, not the adapter


# Order matters: longer / more specific tokens first.
_ERROR_TOKENS: tuple[tuple[str, ElmError], ...] = (
    ("NODATA", ElmError.NO_DATA),
    ("CANERROR", ElmError.CAN_ERROR),
    ("BUFFERFULL", ElmError.BUFFER_FULL),
    ("STOPPED", ElmError.STOPPED),
    ("UNABLETOCONNECT", ElmError.UNABLE_TO_CONNECT),
    ("BUSINIT", ElmError.BUS_INIT),
    ("BUSBUSY", ElmError.BUS_BUSY),
    ("BUSERROR", ElmError.BUS_ERROR),
    ("DATAERROR", ElmError.DATA_ERROR),
    ("<DATAERROR", ElmError.DATA_ERROR),
    ("RXERROR", ElmError.RX_ERROR),
    ("<RXERROR", ElmError.RX_ERROR),
    ("FBERROR", ElmError.FB_ERROR),
    ("LVRESET", ElmError.LV_RESET),
    ("ACTALERT", ElmError.ACT_ALERT),
)

_ERR_NN = re.compile(r"^ERR\d{2}$")
_HEX_RE = re.compile(r"^[0-9A-F]+$")
_HEADER11 = 3


@dataclass
class ParsedResponse:
    """Result of splitting one ELM response (text up to the '>' prompt)."""

    raw: str
    lines: list[str] = field(default_factory=list)          # cleaned non-empty lines
    errors: list[ElmError] = field(default_factory=list)
    frames: list[tuple[str, bytes]] = field(default_factory=list)  # (header, CAN data incl. PCI)
    text_lines: list[str] = field(default_factory=list)     # non-hex informational lines (e.g. "OK", "12.4V")
    searching: bool = False

    @property
    def ok(self) -> bool:
        return not self.errors


def split_lines(raw: str, echo: str | None = None) -> list[str]:
    text = raw.replace(">", "").replace("\n", "\r")
    out = []
    for line in text.split("\r"):
        line = line.strip()
        if not line:
            continue
        if echo is not None and line.replace(" ", "").upper() == echo.replace(" ", "").upper():
            continue  # adapter echoed our command despite ATE0
        out.append(line)
    return out


def classify_error(line_compact: str) -> ElmError | None:
    for token, err in _ERROR_TOKENS:
        if line_compact.startswith(token) or line_compact == token:
            return err
    if line_compact == "?":
        return ElmError.UNKNOWN_COMMAND
    if _ERR_NN.match(line_compact):
        return ElmError.ERR
    return None


def parse_response(raw: str, *, echo: str | None = None, headers: bool = True) -> ParsedResponse:
    """Split a raw response into frames / errors / informational text.

    With ``headers=True`` each hex line is ``<3-hex header><data bytes>``.
    Lines that cannot be decoded as frames are kept in ``text_lines``.
    """
    res = ParsedResponse(raw=raw)
    res.lines = split_lines(raw, echo)
    for line in res.lines:
        compact = line.replace(" ", "").upper()
        if compact.startswith("SEARCHING"):
            res.searching = True
            continue
        err = classify_error(compact)
        if err is not None:
            res.errors.append(err)
            continue
        if _HEX_RE.match(compact):
            if headers and len(compact) > _HEADER11 and (len(compact) - _HEADER11) % 2 == 0:
                res.frames.append((compact[:_HEADER11], bytes.fromhex(compact[_HEADER11:])))
                continue
            if not headers and len(compact) % 2 == 0:
                res.frames.append(("", bytes.fromhex(compact)))
                continue
        res.text_lines.append(line)
    return res


def parse_voltage(text: str) -> float | None:
    """Parse ``ATRV`` output such as ``12.6V`` or ``12.6 V``."""
    m = re.search(r"(\d{1,2}(?:\.\d{1,2})?)\s*V", text.upper())
    return float(m.group(1)) if m else None
