"""Backend worker: owns an asyncio loop on a dedicated (MTA) thread.

bleak/WinRT must not run on the Qt GUI (STA) thread. All adapter I/O happens
here; the UI calls the public methods (thread-safe, non-blocking) and receives
results through Qt signals (queued across threads automatically).
"""

from __future__ import annotations

import asyncio
import logging
import threading
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from nirodash.elm.session import Elm327Session, SessionError
from nirodash.i18n import tr
from nirodash.obd.pids import load_all
from nirodash.poller import DTC_REQUEST_ID, PollConfig, Poller, Snapshot
from nirodash.obd.uds import Negative, Positive
from nirodash.safety.guard import ForbiddenCommandError, SafeCommandGuard
from nirodash.transport.base import Transport, TransportError
from nirodash.transport.capture import CaptureWriter
from nirodash.transport.mock import replay_transport, simulator_transport

log = logging.getLogger(__name__)

# What each tab needs polled (request ids from data/pids/*.yaml). Overview
# essentials are always included so the top bar and state stay current.
ESSENTIALS = {"bms_0101", "bms_0105", "clu_b002", DTC_REQUEST_ID}   # clu_b002 is slow (60 s)
TAB_REQUESTS: dict[str, set[str]] = {
    "overview": {"bcm_c00b", "vcu_e004"},          # vcu_e004: speed for the trip tile
    "battery": {"bms_0102", "bms_0103", "bms_0104", "chg_e003"},   # chg_e003: lifetime charge counters
    "charging": {"chg_e001", "chg_e003", "chg_e004"},
    "drive": {"vcu_e004"},
    "tyres": {"bcm_c00b", "hvac_0100"},            # hvac_0100: outside temperature
    "climate": {"hvac_0100", "hvac_0101", "hvac_0102"},
}


class Backend(QObject):
    log_line = Signal(str)
    state_changed = Signal(str)                 # disconnected|scanning|connecting|connected|reconnecting
    scan_results = Signal(list)                 # list[dict]
    adapter_info = Signal(dict)
    vin_read = Signal(str, str)                 # vin, source
    voltage_read = Signal(float)
    latency = Signal(float)
    error = Signal(str, str)                    # i18n key, detail
    capture_changed = Signal(bool, str)         # recording, path
    console_result = Signal(str, str, str)      # cmd, raw reply, error reason
    sweep_progress = Signal(int, int)           # done, total
    snapshot = Signal(object)                   # poller.Snapshot
    car_state = Signal(str)                     # unknown|asleep|off|ready|charging
    polling_stopped = Signal(str)               # reason key
    diag_progress = Signal(int, int, str)       # done, total, "phase|address"
    diag_report = Signal(object)                # obd.diagnostics.DiagReport
    diag_running = Signal(bool)
    history_changed = Signal()
    explorer_result = Signal(dict)              # one request: tx, req, raw, responses, error
    explorer_scan_row = Signal(int, int, dict)  # done, total, row
    explorer_scan_running = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, name="nirodash-io", daemon=True)
        self._thread.start()
        self._session: Elm327Session | None = None
        self._devices: dict[str, object] = {}
        self._capture: CaptureWriter | None = None
        self._last_target: tuple[str, object] | None = None
        self._user_disconnect = False
        self.guard_preview = SafeCommandGuard()   # UI dry-run hints only (check())
        self.auto_reconnect = True
        self.captures_dir = Path.home()
        self.mask_vin = True
        self.pid_files = load_all()
        self.poll_config = PollConfig()
        self._poller: Poller | None = None
        self._poll_task: asyncio.Task | None = None
        self._tab = "overview"
        self._diag = None
        self.last_snapshot: Snapshot | None = None
        self.db_path: Path | None = None          # set by the app; None = no logging
        self.logging_enabled = True
        self._logger = None
        self._scan_cancel = False

    # ------------------------------------------------------------ infra
    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _submit(self, coro) -> Future:
        fut = asyncio.run_coroutine_threadsafe(self._guarded(coro), self._loop)
        return fut

    async def _guarded(self, coro):
        try:
            return await coro
        except ForbiddenCommandError as exc:
            self._emit_error("err.forbidden", exc.reason)
        except (TransportError, SessionError) as exc:
            log.warning("%s: %s", exc.user_key, exc)
            self._emit_error(exc.user_key, str(exc))
        except Exception as exc:  # noqa: BLE001 - surface everything to the UI
            log.exception("Backend error")
            self._emit_error("err.unexpected", f"{type(exc).__name__}: {exc}")
        return None

    def shutdown(self) -> None:
        if not self._loop.is_running():
            return
        fut = self._submit(self._disconnect())
        try:
            fut.result(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)

    @property
    def connected(self) -> bool:
        return self._session is not None and self._session.transport.is_open

    def _emit_log(self, msg: str) -> None:
        log.info(msg)
        self.log_line.emit(f"{datetime.now():%H:%M:%S}  {msg}")

    def _emit_error(self, key: str, detail: str = "") -> None:
        log.warning("UI error %s %s", key, detail)
        self.error.emit(key, detail)

    # ------------------------------------------------------------ public API (any thread)
    def scan(self, timeout: float = 6.0) -> None:
        self._submit(self._scan(timeout))

    def connect_ble(self, address: str) -> None:
        self._submit(self._connect(("ble", address)))

    def connect_simulator(self, state: str = "ready") -> None:
        self._submit(self._connect(("sim", state)))

    def connect_replay(self, path: str) -> None:
        self._submit(self._connect(("replay", path)))

    def disconnect(self) -> None:
        self._submit(self._disconnect())

    def read_vin(self) -> None:
        self._submit(self._read_vin())

    def read_voltage(self) -> None:
        self._submit(self._read_voltage())

    def start_capture(self) -> None:
        self._submit(self._start_capture())

    def stop_capture(self) -> None:
        self._submit(self._stop_capture())

    def console(self, cmd: str, header: str | None = None) -> None:
        self._submit(self._console(cmd, header))

    def set_tab(self, tab: str) -> None:
        self._tab = tab
        self._loop.call_soon_threadsafe(self._apply_wanted)

    def restart_polling(self) -> None:
        self._submit(self._start_polling())

    def explorer_request(self, tx: str, req: str) -> None:
        self._submit(self._explorer_request(tx, req))

    def explorer_scan(self, tx: str, start: int, end: int) -> None:
        self._submit(self._explorer_scan(tx, start, end))

    def cancel_explorer_scan(self) -> None:
        self._scan_cancel = True

    def reset_trip(self) -> None:
        def _reset():
            if self._poller is not None:
                self._poller.trip.reset()
        self._loop.call_soon_threadsafe(_reset)

    def run_diagnostics(self, full: bool = False) -> None:
        self._submit(self._run_diagnostics(full))

    def cancel_diagnostics(self) -> None:
        if self._diag is not None:
            self._loop.call_soon_threadsafe(self._diag.cancel)

    def sample_sweep(self) -> None:
        self._submit(self._sample_sweep())

    # ------------------------------------------------------------ polling
    def _wanted(self) -> set[str]:
        return ESSENTIALS | TAB_REQUESTS.get(self._tab, set())

    def _apply_wanted(self) -> None:
        if self._poller is not None:
            self._poller.set_wanted(self._wanted())

    async def _start_polling(self) -> None:
        await self._stop_polling()
        s = self._require()
        p = Poller(s, self.pid_files, self.poll_config, publish=self._publish_snapshot,
                   on_state=self.car_state.emit, on_log=self._emit_log)
        p.set_wanted(self._wanted())
        self._poller = p
        self._poll_task = self._loop.create_task(self._poll_runner(p))

    async def _poll_runner(self, p: Poller) -> None:
        try:
            await p.run()
            if p.stopped_for_sleep:
                self.polling_stopped.emit("sleep")
        except (TransportError, SessionError) as exc:
            self._emit_error(exc.user_key, str(exc))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("Poller crashed")
            self._emit_error("err.unexpected", f"poller: {exc}")

    def _publish_snapshot(self, snap: Snapshot) -> None:
        self.last_snapshot = snap
        if self._logger is not None:
            try:
                self._logger.log(snap.values, snap.derived, snap.updated)
            except Exception:  # noqa: BLE001 - logging must never break polling
                log.exception("Session logging failed")
        self.snapshot.emit(snap)

    def _start_logging(self, transport_desc: str) -> None:
        if not (self.logging_enabled and self.db_path):
            return
        from nirodash.storage.db import SessionLogger

        if self._logger is None:
            self._logger = SessionLogger(self.db_path)
        self._logger.start(transport_desc)
        self.history_changed.emit()

    def _end_logging(self) -> None:
        if self._logger is not None:
            self._logger.end()
            self.history_changed.emit()

    async def _run_diagnostics(self, full: bool) -> None:
        from nirodash.obd.diagnostics import Diagnostics

        s = self._require()
        await self._stop_polling()
        self.diag_running.emit(True)
        self._emit_log(tr("log.diag_start", mode=tr("rep.scan." + ("full" if full else "quick"))))
        try:
            vin, _src = await s.read_vin()
            odo = self.last_snapshot.values.get("odometer_km") if self.last_snapshot else None
            self._diag = Diagnostics(s, progress=self.diag_progress.emit)
            rep = await self._diag.full_report(full, vin, odo)
            n = len(rep.all_dtcs())
            self._emit_log(tr("log.diag_done", ecus=len(rep.ecus), n=n))
            if self._capture:
                self._capture.event("diagnostics", ecus=[e.tx for e in rep.ecus], dtcs=n)
            self.diag_report.emit(rep)
        finally:
            self._diag = None
            self.diag_running.emit(False)
            if self._session is not None:
                await self._start_polling()

    async def _explorer_request(self, tx: str, req: str) -> None:
        s = self._require()
        out = {"tx": tx.upper(), "req": req.replace(" ", "").upper(), "raw": "", "responses": [], "error": ""}
        try:
            r = await s.request(tx, req, timeout=2.5, retries=0, atst="C8")
        except ForbiddenCommandError as exc:
            out["error"] = f"BLOQUEADO: {exc.reason}"
            self.explorer_result.emit(out)
            return
        out["raw"] = r.raw
        for hdr, resp in sorted(r.responses.items()):
            item = {"rx": hdr, "kind": type(resp).__name__}
            if isinstance(resp, Positive):
                item.update(raw=resp.raw.hex(" ").upper(), data=resp.data.hex(" ").upper())
            elif isinstance(resp, Negative):
                item.update(nrc=f"0x{resp.nrc:02X} {resp.name}")
            else:
                item.update(reason=getattr(resp, "reason", ""))
            out["responses"].append(item)
        if not r.responses:
            out["error"] = ", ".join(e.value for e in r.errors) or "sem resposta"
        if self._capture:
            self._capture.event("explorer", tx=out["tx"], req=out["req"])
        self.explorer_result.emit(out)

    async def _explorer_scan(self, tx: str, start: int, end: int) -> None:
        """Read-only DID range scan with UDS 22 (max 256 DIDs). Polling pauses meanwhile."""
        s = self._require()
        end = min(end, start + 255, 0xFFFF)
        self._scan_cancel = False
        await self._stop_polling()
        self.explorer_scan_running.emit(True)
        rx = f"{int(tx, 16) + 8:03X}"
        try:
            total = end - start + 1
            for n, did in enumerate(range(start, end + 1), 1):
                if self._scan_cancel:
                    break
                r = await s.request(tx, f"22{did:04X}", timeout=1.0, retries=0, atst="19")
                resp = r.responses.get(rx)
                row = {"did": f"{did:04X}", "result": "", "length": None}
                if isinstance(resp, Positive):
                    row.update(result="ok", length=len(resp.data), data=resp.data.hex(" ").upper())
                elif isinstance(resp, Negative):
                    row.update(result=f"NRC 0x{resp.nrc:02X}")
                else:
                    row.update(result="-")
                self.explorer_scan_row.emit(n, total, row)
        finally:
            self.explorer_scan_running.emit(False)
            if self._session is not None:
                await self._start_polling()

    async def _stop_polling(self) -> None:
        p, task = self._poller, self._poll_task
        self._poller, self._poll_task = None, None
        if p is not None:
            p.stop()                         # graceful: the poller finishes its current request
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=6.0)
            except asyncio.TimeoutError:
                task.cancel()                # last resort; the session resyncs afterwards
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
            except Exception:  # noqa: BLE001 - poller errors are already reported
                pass

    # ------------------------------------------------------------ coroutines
    async def _sample_sweep(self) -> None:
        """Record a capture of a fixed set of read-only requests (for PID verification)."""
        from nirodash.obd.sweep import LIVE_REPEAT, SWEEP

        s = self._require()
        started_here = self._capture is None
        if started_here:
            await self._start_capture()
        total = len(SWEEP) + 5 * len(LIVE_REPEAT)
        self.sweep_progress.emit(0, total)
        self._capture.event("sweep_start", count=total)
        volt = await s.read_voltage()
        self._capture.event("atrv", volts=volt)
        if volt is not None:
            self.voltage_read.emit(volt)
        answered = 0
        done = 0
        for tx, req, label in SWEEP:
            r = await s.request(tx, req, timeout=1.5, retries=1)
            done += 1
            ok = bool(r.responses)
            answered += ok
            kinds = ",".join(f"{h}:{type(v).__name__}" for h, v in r.responses.items()) or \
                ",".join(e.value for e in r.errors) or "-"
            self._capture.event("sweep_item", tx=tx, req=req, label=label, result=kinds,
                                ms=round(r.latency_ms))
            self._emit_log(f"{tx} {req:<8} {label:<40} {kinds}")
            self.sweep_progress.emit(done, total)
        for tx, req in LIVE_REPEAT:
            for _ in range(5):
                await asyncio.sleep(1.0)
                await s.request(tx, req, timeout=1.5, retries=0)
                done += 1
                self.sweep_progress.emit(done, total)
        self._capture.event("sweep_end", answered=answered, total=len(SWEEP))
        self._emit_log(tr("log.sweep_done", a=answered, t=len(SWEEP)))
        self.latency.emit(s.last_latency_ms)
        if started_here:
            await self._stop_capture()
    async def _scan(self, timeout: float) -> None:
        from nirodash.transport import ble  # lazy: keeps bleak off the import path in tests

        self.state_changed.emit("scanning")
        self._emit_log(tr("log.scan", s=f"{timeout:.0f}"))
        try:
            results = await ble.scan(timeout)
        finally:
            self.state_changed.emit("connected" if self.connected else "disconnected")
        self._devices = {r.address: r.device for r in results}
        self.scan_results.emit([
            {"name": r.name, "address": r.address, "rssi": r.rssi, "likely": r.likely_adapter} for r in results
        ])
        self._emit_log(tr("log.scan_done", n=len(results)))

    def _make_transport(self, target: tuple[str, object]) -> Transport:
        kind, arg = target
        if kind == "sim":
            t, _car = simulator_transport(str(arg))
            return t
        if kind == "replay":
            return replay_transport(Path(str(arg)))
        from nirodash.transport.ble import BleTransport

        return BleTransport(self._devices.get(str(arg), str(arg)))

    async def _connect(self, target: tuple[str, object]) -> None:
        await self._disconnect(user=False)
        self._user_disconnect = False
        self.state_changed.emit("connecting")
        transport = self._make_transport(target)
        transport.on_disconnect = lambda: self._loop.call_soon_threadsafe(
            lambda: asyncio.ensure_future(self._on_lost())
        )
        session = Elm327Session(transport, capture=self._capture, on_log=self._emit_log)
        self._emit_log(tr("log.connecting", t=transport.description))
        try:
            info = await session.connect()
        except BaseException:
            self.state_changed.emit("disconnected")
            await transport.close()
            raise
        self._session = session
        self._last_target = target
        self.adapter_info.emit({
            "version": info.version, "description": info.description, "protocol": info.protocol,
            "protocol_desc": info.protocol_desc, "gatt": info.gatt, "transport": transport.description,
            "voltage": info.voltage,
        })
        if info.voltage is not None:
            self.voltage_read.emit(info.voltage)
        self.latency.emit(session.last_latency_ms)
        self.state_changed.emit("connected")
        if self._capture:
            self._capture.event("connected", transport=transport.description, adapter=info.version)
        self._start_logging(transport.description)
        await self._start_polling()

    async def _disconnect(self, user: bool = True) -> None:
        if user:
            self._user_disconnect = True
        await self._stop_polling()
        self._end_logging()
        s, self._session = self._session, None
        if s is not None:
            await s.close()
            self._emit_log(tr("state.disconnected"))
        self.state_changed.emit("disconnected")

    async def _on_lost(self) -> None:
        if self._user_disconnect or self._last_target is None:
            return
        self._session = None
        await self._stop_polling()
        self._emit_error("err.connection_lost", "")
        if not self.auto_reconnect:
            self.state_changed.emit("disconnected")
            return
        for attempt in range(1, 6):
            delay = min(30, 2 ** attempt)
            self.state_changed.emit("reconnecting")
            self._emit_log(tr("log.lost", n=attempt, d=delay))
            await asyncio.sleep(delay)
            if self._user_disconnect:
                return
            try:
                await self._connect(self._last_target)
                return
            except (TransportError, SessionError) as exc:
                self._emit_log(tr("log.failed", e=exc))
        self.state_changed.emit("disconnected")

    def _require(self) -> Elm327Session:
        if self._session is None:
            raise SessionError("not connected", "err.not_connected")
        return self._session

    async def _read_vin(self) -> None:
        s = self._require()
        vin, src = await s.read_vin()
        self.latency.emit(s.last_latency_ms)
        if vin:
            self._emit_log(tr("log.vin", src=src))
            self.vin_read.emit(vin, src)
        else:
            self._emit_error("err.vin_unavailable", "")

    async def _read_voltage(self) -> None:
        s = self._require()
        v = await s.read_voltage()
        self.latency.emit(s.last_latency_ms)
        if v is not None:
            self.voltage_read.emit(v)

    async def _start_capture(self) -> None:
        await self._stop_capture()
        path = self.captures_dir / f"capture-{datetime.now():%Y%m%d-%H%M%S}.jsonl"
        desc = self._session.transport.description if self._session else "not connected"
        self._capture = CaptureWriter(path, desc, mask_vin=self.mask_vin)
        if self._session:
            self._session.capture = self._capture
        self._emit_log(tr("log.cap_start", p=path))
        self.capture_changed.emit(True, str(path))

    async def _stop_capture(self) -> None:
        cap, self._capture = self._capture, None
        if cap is None:
            return
        if self._session:
            self._session.capture = None
        cap.close()
        self._emit_log(tr("log.cap_end", n=cap.count, p=cap.path))
        self.capture_changed.emit(False, str(cap.path))

    async def _console(self, cmd: str, header: str | None) -> None:
        s = self._require()
        try:
            if header:
                r = await s.request(header, cmd, retries=0)
                self.console_result.emit(cmd, r.raw, "")
            else:
                ex = await s.command(cmd)
                self.console_result.emit(cmd, ex.raw, "")
        except ForbiddenCommandError as exc:
            self.console_result.emit(cmd, "", exc.reason)
        self.latency.emit(s.last_latency_ms)
