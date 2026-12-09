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
from nirodash.safety.guard import ForbiddenCommandError, SafeCommandGuard
from nirodash.transport.base import Transport, TransportError
from nirodash.transport.capture import CaptureWriter
from nirodash.transport.mock import replay_transport, simulator_transport

log = logging.getLogger(__name__)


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
            self.error.emit("err.forbidden", exc.reason)
        except (TransportError, SessionError) as exc:
            log.warning("%s: %s", exc.user_key, exc)
            self.error.emit(exc.user_key, str(exc))
        except Exception as exc:  # noqa: BLE001 - surface everything to the UI
            log.exception("Backend error")
            self.error.emit("err.unexpected", f"{type(exc).__name__}: {exc}")
        return None

    def shutdown(self) -> None:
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
        self.log_line.emit(f"{datetime.now():%H:%M:%S}  {msg}")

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

    # ------------------------------------------------------------ coroutines
    async def _scan(self, timeout: float) -> None:
        from nirodash.transport import ble  # lazy: keeps bleak off the import path in tests

        self.state_changed.emit("scanning")
        self._emit_log(f"A procurar dispositivos BLE ({timeout:.0f} s)…")
        try:
            results = await ble.scan(timeout)
        finally:
            self.state_changed.emit("connected" if self.connected else "disconnected")
        self._devices = {r.address: r.device for r in results}
        self.scan_results.emit([
            {"name": r.name, "address": r.address, "rssi": r.rssi, "likely": r.likely_adapter} for r in results
        ])
        self._emit_log(f"{len(results)} dispositivo(s) encontrado(s)")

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
        self._emit_log(f"A ligar a {transport.description}…")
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

    async def _disconnect(self, user: bool = True) -> None:
        if user:
            self._user_disconnect = True
        s, self._session = self._session, None
        if s is not None:
            await s.close()
            self._emit_log("Desligado")
        self.state_changed.emit("disconnected")

    async def _on_lost(self) -> None:
        if self._user_disconnect or self._last_target is None:
            return
        self._session = None
        self.error.emit("err.connection_lost", "")
        if not self.auto_reconnect:
            self.state_changed.emit("disconnected")
            return
        for attempt in range(1, 6):
            delay = min(30, 2 ** attempt)
            self.state_changed.emit("reconnecting")
            self._emit_log(f"Ligação perdida - nova tentativa {attempt}/5 em {delay} s")
            await asyncio.sleep(delay)
            if self._user_disconnect:
                return
            try:
                await self._connect(self._last_target)
                return
            except (TransportError, SessionError) as exc:
                self._emit_log(f"Falhou: {exc}")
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
            self._emit_log(f"VIN lido via {src}")
            self.vin_read.emit(vin, src)
        else:
            self.error.emit("err.vin_unavailable", "")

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
        self._emit_log(f"Captura iniciada: {path}")
        self.capture_changed.emit(True, str(path))

    async def _stop_capture(self) -> None:
        cap, self._capture = self._capture, None
        if cap is None:
            return
        if self._session:
            self._session.capture = None
        cap.close()
        self._emit_log(f"Captura terminada ({cap.count} trocas): {cap.path}")
        self.capture_changed.emit(False, str(cap.path))

    async def _console(self, cmd: str, header: str | None) -> None:
        s = self._require()
        try:
            if header:
                r = await s.request(header, cmd, retries=0)
                self.console_result.emit(cmd, r.raw, "")
            else:
                ex = await s.send(cmd)
                self.console_result.emit(cmd, ex.raw, "")
        except ForbiddenCommandError as exc:
            self.console_result.emit(cmd, "", exc.reason)
        self.latency.emit(s.last_latency_ms)
