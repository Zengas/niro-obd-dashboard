"""Frozen allow-list for everything NiroDash may send to the ELM327 adapter.

SECURITY-CRITICAL. See CLAUDE.md section 1. This module is the single source of
truth for what may be transmitted. It is deliberately *code*, not a user-editable
configuration file, and there is no switch, flag or environment variable that
widens it.

Extending this list requires explicit user approval and an explanation of the
ISO 14229 (UDS) / SAE J1979 (OBD) semantics of the addition.
"""

from __future__ import annotations

import re
from types import MappingProxyType

# --------------------------------------------------------------------------
# Adapter (ELM327) AT commands: full-match regexes on the normalised command
# (upper-case, spaces removed). Anything else starting with "AT" is rejected.
# None of these write to the adapter's non-volatile memory.
# --------------------------------------------------------------------------
_HEX = "[0-9A-F]"
_PHYS_OR_FUNC_11BIT = "(?:7[0-9A-E][0-9A-F]|7F[0-7])"  # 0x700..0x7F7 (includes 7DF)

AT_ALLOWED_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p)
    for p in (
        r"ATZ",            # reset (volatile)
        r"ATWS",           # warm start
        r"ATD",            # set all to defaults (volatile)
        r"ATE[01]",        # echo off/on
        r"ATL[01]",        # linefeeds off/on
        r"ATS[01]",        # spaces off/on
        r"ATH[01]",        # headers off/on
        r"ATSP[0-9A-C]",   # set protocol (volatile; no 'A' auto-save prefix variant)
        r"ATTP[0-9A-C]",   # try protocol
        r"ATDPN?",         # describe protocol (by number)
        r"ATRV",           # read adapter input voltage (12 V)
        r"ATI",            # identify
        r"AT@1",           # device description (read-only)
        r"ATAT[0-2]",      # adaptive timing
        rf"ATST{_HEX}{{2}}",  # response timeout
        rf"ATSH{_PHYS_OR_FUNC_11BIT}",  # set 11-bit header (7DF or 700-7F7 only)
        rf"ATCRA(?:{_PHYS_OR_FUNC_11BIT}|7F[89A-F])?",  # CAN receive filter (or reset filter)
        r"ATAR",           # automatic receive filter
        r"ATMA",           # monitor all (passive listening)
        r"ATCAF1",         # CAN auto formatting ON (OFF is forbidden)
        r"ATD[01]",        # display DLC off/on
        r"ATCFC1",         # automatic CAN flow control ON
        r"ATPC",           # protocol close
    )
)

# --------------------------------------------------------------------------
# Diagnostic request services (first data byte).
# --------------------------------------------------------------------------
OBD_MODES_ALLOWED = frozenset({0x01, 0x02, 0x03, 0x06, 0x07, 0x09, 0x0A})

UDS_READ_DATA_BY_ID = 0x22
UDS_READ_DTC_INFO = 0x19
UDS_TESTER_PRESENT = 0x3E

# ReadDTCInformation sub-function -> exact total request length in bytes
# (service byte included). ISO 14229-1:2020 section 11.3.
UDS_19_SUBFUNCTIONS = MappingProxyType(
    {
        0x01: 3,  # reportNumberOfDTCByStatusMask      19 01 <mask>
        0x02: 3,  # reportDTCByStatusMask              19 02 <mask>
        0x04: 6,  # reportDTCSnapshotRecordByDTCNumber 19 04 <dtc 3B> <record>
        0x06: 6,  # reportDTCExtDataRecordByDTCNumber  19 06 <dtc 3B> <record>
        0x0A: 2,  # reportSupportedDTC                 19 0A
    }
)

# TesterPresent is present but DISABLED. Only enable after a real-car test
# proves it necessary, with explicit user approval. Never combined with
# session control (0x10 is impossible to send regardless).
TESTER_PRESENT_ENABLED = False
TESTER_PRESENT_ALLOWED_REQUEST = bytes([0x3E, 0x80])  # suppressPosRspMsgIndication

UDS_SERVICES_ALLOWED = frozenset({UDS_READ_DATA_BY_ID, UDS_READ_DTC_INFO})

ALL_SERVICES_ALLOWED = OBD_MODES_ALLOWED | UDS_SERVICES_ALLOWED

# Functional (broadcast) OBD address. UDS services require a physical header.
FUNCTIONAL_HEADER = "7DF"

# Maximum single-frame payload the ELM327 sends with CAN auto-formatting on.
MAX_REQUEST_BYTES = 7
MAX_RAW_COMMAND_CHARS = 64

# --------------------------------------------------------------------------
# Documentation-only: services that must be impossible to send. The guard does
# NOT use this list (it is allow-list based); tests use it to prove rejection.
# --------------------------------------------------------------------------
FORBIDDEN_SERVICES_DOC = MappingProxyType(
    {
        0x04: "OBD mode 04 - clear DTCs / reset emission info",
        0x10: "UDS DiagnosticSessionControl",
        0x11: "UDS ECUReset",
        0x14: "UDS ClearDiagnosticInformation",
        0x27: "UDS SecurityAccess",
        0x28: "UDS CommunicationControl",
        0x2E: "UDS WriteDataByIdentifier",
        0x2F: "UDS InputOutputControlByIdentifier",
        0x31: "UDS RoutineControl",
        0x34: "UDS RequestDownload",
        0x35: "UDS RequestUpload",
        0x36: "UDS TransferData",
        0x37: "UDS RequestTransferExit",
        0x3D: "UDS WriteMemoryByAddress",
        0x85: "UDS ControlDTCSetting",
        0x08: "OBD mode 08 - control of on-board system (actuation)",
        0x23: "UDS ReadMemoryByAddress (not needed; not allowed)",
        0x2C: "UDS DynamicallyDefineDataIdentifier",
        0x38: "UDS RequestFileTransfer",
        0x87: "UDS LinkControl",
    }
)

FORBIDDEN_AT_EXAMPLES_DOC = (
    "ATPP0CSV0A", "ATPP0CON", "ATPPFFOFF", "AT@3HELLO", "ATBRD23", "ATBRT1A",
    "ATCAF0", "ATFCSH7E0", "ATFCSD300000", "ATFCSM1", "ATCEA", "ATCEA12",
    "ATCP18", "ATSH18DA10F1", "ATSH7E", "ATSH7F8", "ATSH6F1", "ATLP", "ATPBC001",
    "ATMA1", "ATSPA6", "ATCSM0", "ATR0", "ATBD", "ATBI", "ATCF7E8", "ATCM7FF",
    "ATWM8110F101", "ATIGN", "ATKW", "ATSI", "ATSW00", "ATCFC0",
    "STSBR115200", "STPX H:7E4, D:2E0101", "VTVERS", "ATAT", "ATSP", "ATST",
)
