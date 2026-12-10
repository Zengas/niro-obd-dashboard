"""ELM327 session over any Transport: framing, init, header switching, retries.

Every command goes through ``SafeCommandGuard.authorize`` before the transport
sees it, and the transport re-verifies (``verify_authorized``).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from nirodash.obd.uds import Malformed, Negative, Positive, pick_final
from nirodash.safety.guard import SafeCommandGuard
from nirodash.transport.base import Transport, TransportError
from nirodash.transport.capture import CaptureWriter

from nirodash.i18n import tr

from .isotp import IsoTpError, reassemble
from .parser import ElmError, ParsedResponse, parse_response, parse_voltage

log = logging.getLogger(__name__)

PROMPT = ">"
DEFAULT_ATST = "4B"   # 300 ms response timeout
_HEADER_AFFECTING = ("ATSH", "ATZ", "ATD", "ATWS", "ATSP", "ATTP", "ATCRA", "ATAR", "ATMA")
RETRYABLE = {ElmError.BUFFER_FULL, ElmError.CAN_ERROR, ElmError.STOPPED, ElmError.TIMEOUT,
             ElmError.RX_ERROR, ElmError.DATA_ERROR, ElmError.BUS_BUSY}

# ECUs commonly holding the VIN (UDS 22 F190) on HKMC EVs; tried in order.
VIN_FALLBACK_HEADERS = ("7E4", "7E2", "7E3", "7A0", "7C6", "7D1")


class SessionError(RuntimeError):
    def __init__(self, message: str, user_key: str = "err.session"):
        super().__init__(message)
        self.user_key = user_key


@dataclass
class Exchange:
    cmd: str
    raw: str
    parsed: ParsedResponse
    latency_ms: float
    timed_out: bool


@dataclass
class RequestResult:
    header: str
    request: str
    responses: dict[str, Positive | Negative | Malformed] = field(default_factory=dict)
    isotp_errors: list[IsoTpError] = field(default_factory=list)
    errors: list[ElmError] = field(default_factory=list)
    raw: str = ""
    latency_ms: float = 0.0
    attempts: int = 1

    def positive(self, resp_header: str | None = None) -> Positive | None:
        if resp_header is not None:
            r = self.responses.get(resp_header)
            return r if isinstance(r, Positive) else None
        for r in self.responses.values():
            if isinstance(r, Positive):
                return r
        return None

    @property
    def no_data(self) -> bool:
        return not self.responses and (ElmError.NO_DATA in self.errors or not self.errors)


@dataclass
class AdapterInfo:
    version: str = ""
    description: str = ""
    protocol: str = ""
    protocol_desc: str = ""
    voltage: float | None = None
    gatt: str = ""


def _resp_header_for(tx: str) -> str:
    return f"{int(tx, 16) + 8:03X}"


class Elm327Session:
    def __init__(self, transport: Transport, guard: SafeCommandGuard | None = None,
                 capture: CaptureWriter | None = None, on_log: Callable[[str], None] | None = None):
        self.transport = transport
        self.guard = guard or SafeCommandGuard()
        self.capture = capture
        self.on_log = on_log or (lambda _m: None)
        self.info = AdapterInfo()
        self._buf: list[str] = []
        self._prompt = asyncio.Event()
        self._lock = asyncio.Lock()        # one command at a time
        self._txn = asyncio.Lock()         # header switch + request as one unit
        self._dirty = False                # True after a timeout/cancel: resync before next command
        self._header: str | None = None
        self.transport.on_data = self._on_data
        self.last_latency_ms: float = 0.0

    # ------------------------------------------------------------ plumbing
    def _on_data(self, data: bytes) -> None:
        text = data.replace(b"\x00", b"").decode("ascii", errors="replace")
        self._buf.append(text)
        if PROMPT in text:
            self._prompt.set()

    def _log(self, msg: str) -> None:
        log.info(msg)
        self.on_log(msg)

    async def send(self, cmd: str, timeout: float = 2.0) -> Exchange:
        """Authorise, send one command and wait for the '>' prompt."""
        authorized = self.guard.authorize(cmd)   # raises ForbiddenCommandError
        if authorized.text.startswith(_HEADER_AFFECTING):
            self._header = None                  # cache invalid; set_header() re-establishes it
        async with self._lock:
            if self._dirty:
                await self._resync()
            self._buf.clear()
            self._prompt.clear()
            t0 = time.monotonic()
            try:
                await self.transport.write(authorized)
                timed_out = False
                if authorized.text == "ATMA":
                    # Monitor mode streams until any character is received. Listen for
                    # `timeout` seconds, then stop it with an allow-listed command.
                    await asyncio.sleep(timeout)
                    await self.transport.write(self.guard.authorize("ATI"))
                    timeout = 2.0
                try:
                    await asyncio.wait_for(self._prompt.wait(), timeout)
                except asyncio.TimeoutError:
                    timed_out = True
                    self._dirty = True        # a late reply may still arrive
            except asyncio.CancelledError:
                self._dirty = True            # the reply to this command will arrive later
                raise
            t1 = time.monotonic()
            raw = "".join(self._buf)
            if PROMPT in raw:
                raw = raw[: raw.index(PROMPT) + 1]
            self._buf.clear()
        latency = (t1 - t0) * 1000
        self.last_latency_ms = latency
        if self.capture:
            self.capture.exchange(authorized.text, raw, t0, t1)
        parsed = parse_response(raw, echo=authorized.text)
        if timed_out:
            parsed.errors.append(ElmError.TIMEOUT)
        return Exchange(authorized.text, raw, parsed, latency, timed_out)

    async def _resync(self, max_wait: float = 1.5) -> None:
        """Discard a late reply from a timed-out/cancelled command before sending a new one.

        Waits for the adapter's '>' prompt (or a quiet period), then clears the buffer.
        """
        deadline = time.monotonic() + max_wait
        while time.monotonic() < deadline:
            if PROMPT in "".join(self._buf):
                break
            before = len("".join(self._buf))
            await asyncio.sleep(0.15)
            if before and len("".join(self._buf)) == before:
                break                         # data stopped arriving
            if not before and time.monotonic() > deadline - max_wait + 0.3:
                break                         # nothing pending at all
        if self._buf:
            log.info("Discarded stale adapter data: %r", "".join(self._buf)[:120])
        self._buf.clear()
        self._prompt.clear()
        self._dirty = False

    async def at(self, cmd: str, timeout: float = 2.0, expect_ok: bool = True) -> Exchange:
        ex = await self.send(cmd, timeout)
        if expect_ok and "OK" not in [ln.upper() for ln in ex.parsed.text_lines]:
            raise SessionError(f"{cmd} failed: {ex.raw!r}", "err.adapter_cmd")
        return ex

    # ------------------------------------------------------------ connect
    async def connect(self) -> AdapterInfo:
        await self.transport.open()
        candidates = getattr(self.transport, "candidates", None)
        if candidates:
            for cand in candidates:
                self._log(tr("log.gatt_try", c=cand.label()))
                try:
                    await self.transport.use_candidate(cand)  # type: ignore[attr-defined]
                    ex = await self.send("ATI", timeout=2.5)
                except (TransportError, Exception) as exc:  # noqa: BLE001 - try next candidate
                    log.debug("candidate %s failed: %s", cand, exc)
                    continue
                if not ex.timed_out:
                    self.info.gatt = cand.label()
                    self._log(tr("log.gatt_ok", c=cand.label()))
                    break
            else:
                await self.transport.close()
                raise SessionError("no GATT candidate answered ATI", "err.no_gatt_answer")
        return await self.initialize()

    async def initialize(self) -> AdapterInfo:
        ex = await self.send("ATZ", timeout=4.0)
        version = next((ln for ln in ex.parsed.text_lines if "ELM" in ln.upper() or "V" in ln.upper()), "")
        self.info.version = version.strip()
        for cmd in ("ATE0", "ATL0", "ATS0", "ATH1", "ATCAF1", "ATCFC1", "ATAT1", f"ATST{DEFAULT_ATST}", "ATSP6"):
            await self.at(cmd)
        self.info.protocol = " ".join((await self.send("ATDPN")).parsed.text_lines)
        self.info.protocol_desc = " ".join((await self.send("ATDP")).parsed.text_lines)
        self.info.description = " ".join((await self.send("AT@1")).parsed.text_lines)
        self.info.voltage = await self.read_voltage()
        self._header = "7DF"   # after ATZ/ATSP the adapter uses the functional header
        self._log(tr("log.adapter", v=self.info.version, d=self.info.description, p=self.info.protocol_desc))
        return self.info

    async def close(self) -> None:
        await self.transport.close()

    # ------------------------------------------------------------ reads
    async def read_voltage(self) -> float | None:
        ex = await self.send("ATRV")
        return parse_voltage(" ".join(ex.parsed.text_lines))

    async def set_header(self, tx: str) -> None:
        tx = tx.upper()
        if self._header == tx:
            return
        await self.at(f"ATSH{tx}")
        if tx == "7DF":
            await self.at("ATAR")
        else:
            await self.at(f"ATCRA{_resp_header_for(tx)}")
        self._header = tx   # set only after both commands succeeded

    async def command(self, cmd: str, timeout: float = 2.0) -> Exchange:
        """Raw single command (console) as one transaction, so it can't split a request."""
        async with self._txn:
            return await self.send(cmd, timeout)

    async def request(self, tx: str, req_hex: str, timeout: float = 2.0, retries: int = 2,
                      atst: str | None = None) -> RequestResult:
        """Send one diagnostic request to ``tx`` and interpret per-ECU responses.

        Header switch, optional response-timeout change and the request run as
        one transaction (no other command can interleave).
        """
        async with self._txn:
            if atst:
                await self.at(f"ATST{atst}")
            try:
                return await self._request(tx, req_hex, timeout, retries)
            finally:
                if atst:
                    await self.at(f"ATST{DEFAULT_ATST}")

    async def _request(self, tx: str, req_hex: str, timeout: float, retries: int) -> RequestResult:
        req_hex = req_hex.replace(" ", "").upper()
        await self.set_header(tx)
        req = bytes.fromhex(req_hex)
        result = RequestResult(header=tx, request=req_hex)
        for attempt in range(1, retries + 2):
            ex = await self.send(req_hex, timeout)
            result.attempts = attempt
            result.raw = ex.raw
            result.latency_ms = ex.latency_ms
            result.errors = list(ex.parsed.errors)
            messages = reassemble(ex.parsed.frames)
            result.responses.clear()
            result.isotp_errors.clear()
            for hdr, items in messages.items():
                good = [m for m in items if isinstance(m, bytes)]
                result.isotp_errors.extend(m for m in items if isinstance(m, IsoTpError))
                final = pick_final(hdr, req, good) if good else None
                if final is not None:
                    result.responses[hdr] = final
            retry = (set(result.errors) & RETRYABLE) or (result.isotp_errors and not result.responses)
            if not retry:
                break
            self._log(tr("log.retry", tx=tx, req=req_hex, err=[e.value for e in result.errors] + result.isotp_errors[:1], n=attempt))
            await asyncio.sleep(0.15 * attempt)
        return result

    async def probe_car(self) -> bool:
        """True if any ECU answers a functional 01 00 (car awake)."""
        r = await self.request("7DF", "0100", timeout=1.5, retries=0)
        return any(isinstance(v, Positive) for v in r.responses.values())

    async def read_vin(self) -> tuple[str | None, str]:
        """Return (VIN, source description)."""
        r = await self.request("7DF", "0902", timeout=2.0)
        for hdr, resp in r.responses.items():
            if isinstance(resp, Positive):
                vin = _clean_vin(resp.data[1:] if resp.data[:1] == b"\x01" else resp.data)
                if vin:
                    return vin, f"OBD 09 02 ({hdr})"
        for tx in VIN_FALLBACK_HEADERS:
            r = await self.request(tx, "22F190", timeout=1.5, retries=0)
            p = r.positive()
            if p:
                vin = _clean_vin(p.data)
                if vin:
                    return vin, f"UDS 22 F190 ({tx})"
        return None, ""


def _clean_vin(data: bytes) -> str | None:
    s = "".join(chr(b) for b in data if 0x30 <= b <= 0x5A)
    return s[-17:] if len(s) >= 17 else None
