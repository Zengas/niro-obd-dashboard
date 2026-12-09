"""SafeCommandGuard: the single choke-point for every byte sent to the adapter.

SECURITY-CRITICAL (see CLAUDE.md section 1).

* Allow-list only: every command is classified and must match
  :mod:`nirodash.safety.allowlist` exactly; anything else raises
  :class:`ForbiddenCommandError` and is audit-logged.
* The guard tracks adapter state that affects meaning (current CAN header), so
  UDS services can be restricted to physical addressing.
* :class:`AuthorizedCommand` can only be created by the guard. Transports refuse
  every other object (see ``transport.base.Transport.write``).
* There is intentionally no bypass, debug flag, environment variable or
  configuration option that disables or widens the guard.
"""

from __future__ import annotations

import logging
import threading
from enum import Enum

from . import allowlist as AL

audit_log = logging.getLogger("nirodash.safety.audit")


class ForbiddenCommandError(ValueError):
    """Raised when a command is not on the allow-list."""

    def __init__(self, command: object, reason: str):
        self.command = command
        self.reason = reason
        super().__init__(f"Forbidden command {command!r}: {reason}")


class CommandKind(Enum):
    AT = "at"
    OBD = "obd"
    UDS = "uds"


# Private construction token. Only this module holds a reference to it.
_TOKEN = object()


class AuthorizedCommand:
    """A command that passed the guard. Do not construct directly.

    A plain slotted class (not a dataclass) so that ``dataclasses.replace`` or
    similar helpers cannot clone it with altered text.
    """

    __slots__ = ("_text", "_kind", "_service", "_header", "_token")

    def __init__(self, text: str, kind: CommandKind, service: int | None, header: str | None, token: object):
        if token is not _TOKEN:
            raise ForbiddenCommandError(text, "AuthorizedCommand may only be created by SafeCommandGuard")
        object.__setattr__(self, "_text", text)
        object.__setattr__(self, "_kind", kind)
        object.__setattr__(self, "_service", service)
        object.__setattr__(self, "_header", header)
        object.__setattr__(self, "_token", token)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("AuthorizedCommand is immutable")

    def __reduce__(self):  # prevent pickling/copy-based cloning
        raise TypeError("AuthorizedCommand cannot be pickled or copied")

    def __copy__(self):
        raise TypeError("AuthorizedCommand cannot be copied")

    def __deepcopy__(self, memo):
        raise TypeError("AuthorizedCommand cannot be copied")

    def __repr__(self) -> str:
        return f"AuthorizedCommand({self._text!r}, {self._kind.value}, header={self._header})"

    @property
    def text(self) -> str:
        """Normalised command, without trailing CR."""
        return self._text

    @property
    def kind(self) -> CommandKind:
        return self._kind

    @property
    def service(self) -> int | None:
        return self._service

    @property
    def header(self) -> str | None:
        return self._header

    def is_genuine(self) -> bool:
        return self._token is _TOKEN

    def wire_bytes(self) -> bytes:
        """Exact bytes to transmit (command + single carriage return)."""
        return (self._text + "\r").encode("ascii")


def verify_authorized(cmd: object) -> bytes:
    """Final check used by every Transport immediately before writing.

    Verifies the object was produced by the guard and that its text still
    passes a stateless allow-list re-validation (defence in depth). Returns the
    wire bytes.
    """
    if not isinstance(cmd, AuthorizedCommand) or not cmd.is_genuine():
        audit_log.warning("BLOCKED write of non-authorized object %r", cmd)
        raise ForbiddenCommandError(cmd, "transport only accepts AuthorizedCommand from SafeCommandGuard")
    shadow = SafeCommandGuard()
    if cmd.kind is CommandKind.UDS:
        # Re-establish the physical header the command was authorised under.
        shadow._header = cmd.header or AL.FUNCTIONAL_HEADER
    try:
        shadow._authorize_locked(cmd.text)
    except ForbiddenCommandError:
        audit_log.warning("BLOCKED write: re-validation failed for %r", cmd)
        raise
    return cmd.wire_bytes()


_ALLOWED_CHARS = frozenset("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ@")
_HEX_CHARS = frozenset("0123456789ABCDEF")


def normalise(raw: object) -> str:
    """Upper-case and remove spaces; reject anything ambiguous.

    Rejected: non-str, empty, over-long, control characters (CR/LF/TAB...),
    separators (';', ',', ':'), '0x' prefixes, non-ASCII look-alikes.
    """
    if not isinstance(raw, str):
        raise ForbiddenCommandError(raw, "command must be a str")
    if len(raw) > AL.MAX_RAW_COMMAND_CHARS:
        raise ForbiddenCommandError(raw, "command too long")
    text = raw.replace(" ", "").upper()
    if not text:
        raise ForbiddenCommandError(raw, "empty command (would repeat the last command)")
    if not text.isascii():
        raise ForbiddenCommandError(raw, "non-ASCII characters")
    bad = set(text) - _ALLOWED_CHARS
    if bad:
        raise ForbiddenCommandError(raw, f"illegal characters {sorted(bad)!r} (one command per call, no control chars)")
    return text


class SafeCommandGuard:
    """Stateful allow-list guard. One instance per adapter session."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._header: str = AL.FUNCTIONAL_HEADER

    # ------------------------------------------------------------------ state
    @property
    def header(self) -> str:
        return self._header

    # ------------------------------------------------------------------ API
    def authorize(self, raw: object) -> AuthorizedCommand:
        """Validate ``raw`` against the allow-list; return an AuthorizedCommand.

        Raises :class:`ForbiddenCommandError` (and audit-logs) otherwise.
        """
        with self._lock:
            try:
                return self._authorize_locked(raw)
            except ForbiddenCommandError as exc:
                audit_log.warning("BLOCKED command %r: %s", raw, exc.reason)
                raise

    def check(self, raw: object) -> str | None:
        """Dry-run validation for UI hints: returns None if allowed else the reason.

        Does not change guard state.
        """
        with self._lock:
            saved = self._header
            try:
                self._authorize_locked(raw)
                return None
            except ForbiddenCommandError as exc:
                return exc.reason
            finally:
                self._header = saved

    # ------------------------------------------------------------------ impl
    def _authorize_locked(self, raw: object) -> AuthorizedCommand:
        text = normalise(raw)
        if text.startswith("AT"):
            return self._authorize_at(text)
        return self._authorize_request(text)

    def _authorize_at(self, text: str) -> AuthorizedCommand:
        if not any(p.fullmatch(text) for p in AL.AT_ALLOWED_PATTERNS):
            raise ForbiddenCommandError(text, "AT command not on allow-list")
        # Track state that changes the meaning of later requests.
        if text.startswith("ATSH"):
            self._header = text[4:]
        elif text in ("ATZ", "ATWS", "ATD") or text.startswith("ATSP") or text.startswith("ATTP"):
            # Reset/defaults restore the functional header.
            self._header = AL.FUNCTIONAL_HEADER
        return AuthorizedCommand(text, CommandKind.AT, None, self._header, _TOKEN)

    def _authorize_request(self, text: str) -> AuthorizedCommand:
        if set(text) - _HEX_CHARS:
            raise ForbiddenCommandError(text, "request is not pure hex")
        if len(text) % 2:
            raise ForbiddenCommandError(text, "odd number of hex digits (no frame-count suffix allowed)")
        data = bytes.fromhex(text)
        if not 1 <= len(data) <= AL.MAX_REQUEST_BYTES:
            raise ForbiddenCommandError(text, "request length out of range")
        sid = data[0]
        n = len(data)

        if sid in AL.OBD_MODES_ALLOWED:
            self._check_obd_shape(text, sid, n)
            return AuthorizedCommand(text, CommandKind.OBD, sid, self._header, _TOKEN)

        if sid == AL.UDS_READ_DATA_BY_ID:
            self._require_physical(text)
            if n not in (3, 5, 7):
                raise ForbiddenCommandError(text, "0x22 needs 1-3 two-byte DIDs")
            return AuthorizedCommand(text, CommandKind.UDS, sid, self._header, _TOKEN)

        if sid == AL.UDS_READ_DTC_INFO:
            self._require_physical(text)
            if n < 2:
                raise ForbiddenCommandError(text, "0x19 needs a sub-function")
            sub = data[1]
            expected = AL.UDS_19_SUBFUNCTIONS.get(sub)
            if expected is None:
                raise ForbiddenCommandError(text, f"0x19 sub-function {sub:02X} not allowed")
            if n != expected:
                raise ForbiddenCommandError(text, f"0x19 {sub:02X} must be {expected} bytes")
            return AuthorizedCommand(text, CommandKind.UDS, sid, self._header, _TOKEN)

        if sid == AL.UDS_TESTER_PRESENT and AL.TESTER_PRESENT_ENABLED:  # pragma: no cover - disabled by design
            self._require_physical(text)
            if data != AL.TESTER_PRESENT_ALLOWED_REQUEST:
                raise ForbiddenCommandError(text, "only 3E 80 is allowed")
            return AuthorizedCommand(text, CommandKind.UDS, sid, self._header, _TOKEN)

        raise ForbiddenCommandError(text, f"service 0x{sid:02X} is not on the read-only allow-list")

    def _require_physical(self, text: str) -> None:
        if self._header == AL.FUNCTIONAL_HEADER:
            raise ForbiddenCommandError(text, "UDS services require a physical header (ATSH 7xx), not 7DF")

    @staticmethod
    def _check_obd_shape(text: str, sid: int, n: int) -> None:
        ok = {
            0x01: 2 <= n <= 7,                         # 01 + 1..6 PIDs
            0x02: n >= 3 and (n - 1) % 2 == 0,         # 02 + (PID, frame) pairs
            0x03: n == 1,
            0x07: n == 1,
            0x0A: n == 1,
            0x06: n == 2,                              # 06 + MID
            0x09: n == 2,                              # 09 + InfoType
        }[sid]
        if not ok:
            raise ForbiddenCommandError(text, f"malformed OBD mode {sid:02X} request")
