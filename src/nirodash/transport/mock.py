"""Mock transports: a simulated ELM327 + car, and capture-file replay.

These sit BELOW the safety guard (they subclass Transport, so every write is
verified by ``verify_authorized`` first). They never need the real car.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict, deque
from collections.abc import Callable
from pathlib import Path

from .base import Transport

log = logging.getLogger(__name__)

EcuHandler = Callable[[bytes, "SimulatedCar"], bytes | None]


def segment_isotp(payload: bytes, pad: int = 0xAA) -> list[bytes]:
    """Split a diagnostic payload into 8-byte CAN frames (ISO 15765-2)."""
    if len(payload) <= 7:
        frame = bytes([len(payload)]) + payload
        return [frame + bytes([pad]) * (8 - len(frame))]
    frames = [bytes([0x10 | (len(payload) >> 8), len(payload) & 0xFF]) + payload[:6]]
    rest = payload[6:]
    seq = 1
    while rest:
        chunk, rest = rest[:7], rest[7:]
        frame = bytes([0x20 | seq]) + chunk
        frames.append(frame + bytes([pad]) * (8 - len(frame)))
        seq = (seq + 1) & 0x0F
    return frames


class SimulatedCar:
    """A tiny ELM327 emulator with pluggable per-ECU handlers.

    ``state`` is one of ``"ready"``, ``"charging"``, ``"acc"``, ``"off"``.
    """

    VIN = "SIMVIN0NIRO000001"  # obviously fake, 17 chars

    def __init__(self, state: str = "ready"):
        self.state = state
        self.echo = True
        self.headers = False
        self.spaces = True
        self.linefeeds = True
        self.header = "7DF"
        self.protocol = "6"
        self.tick = 0
        # response header -> handler(request, car) ; request header = response - 8
        self.ecus: dict[str, EcuHandler] = {}
        self.register_defaults()

    # ----------------------------------------------------------- defaults
    def register_defaults(self) -> None:
        def generic(req: bytes, car: SimulatedCar) -> bytes | None:
            sid = req[0]
            if sid == 0x01 and req[1:2] == b"\x00":
                return bytes([0x41, 0x00, 0x80, 0x18, 0x00, 0x01])
            if sid == 0x09 and req[1:2] == b"\x02":
                return bytes([0x49, 0x02, 0x01]) + car.VIN.encode()
            if sid == 0x22 and req[1:3] == b"\xf1\x90":
                return bytes([0x62, 0xF1, 0x90]) + car.VIN.encode()
            if sid == 0x22 and req[1:3] == b"\xf1\x87":
                return bytes([0x62, 0xF1, 0x87]) + b"37501-SIM00"
            if sid in (0x03, 0x07, 0x0A):
                return bytes([sid + 0x40, 0x00])
            if sid == 0x19 and req[1] == 0x02:
                return bytes([0x59, 0x02, 0xFF])
            if sid == 0x19 and req[1] == 0x01:
                return bytes([0x59, 0x01, 0xFF, 0x01, 0x00, 0x00])
            return bytes([0x7F, sid, 0x31])

        for resp_hdr in ("7EC", "7EA"):
            self.ecus[resp_hdr] = generic

    # ----------------------------------------------------------- protocol
    @property
    def voltage(self) -> float:
        return {"ready": 14.4, "charging": 14.2, "acc": 12.6, "off": 12.3}.get(self.state, 12.5)

    def handle(self, cmd: str) -> str:
        """Return the adapter's full textual reply (including echo and prompt)."""
        self.tick += 1
        body = self._dispatch(cmd)
        eol = "\r\n" if self.linefeeds else "\r"
        echo = (cmd + eol) if self.echo else ""
        return echo + eol.join(body) + eol + eol + ">"

    def _dispatch(self, cmd: str) -> list[str]:
        if cmd.startswith("AT"):
            return self._at(cmd)
        req = bytes.fromhex(cmd)
        if self.state == "off":
            return ["NO DATA"]
        responders: list[tuple[str, bytes]] = []
        if self.header == "7DF":
            for resp_hdr, h in sorted(self.ecus.items()):
                if req[0] in (0x01, 0x02, 0x03, 0x06, 0x07, 0x09, 0x0A):
                    out = h(req, self)
                    if out is not None and out[0] != 0x7F:
                        responders.append((resp_hdr, out))
        else:
            resp_hdr = f"{int(self.header, 16) + 8:03X}"
            h = self.ecus.get(resp_hdr)
            if h is not None:
                out = h(req, self)
                if out is not None:
                    responders.append((resp_hdr, out))
        if not responders:
            return ["NO DATA"]
        lines = []
        for resp_hdr, payload in responders:
            for frame in segment_isotp(payload):
                hexs = frame.hex().upper()
                if self.spaces:
                    hexs = " ".join(hexs[i : i + 2] for i in range(0, len(hexs), 2))
                if self.headers:
                    hexs = (resp_hdr + (" " if self.spaces else "")) + hexs
                lines.append(hexs)
        return lines

    def _at(self, cmd: str) -> list[str]:
        c = cmd[2:]
        if c == "Z":
            self.echo, self.headers, self.spaces, self.linefeeds, self.header = True, False, True, True, "7DF"
            return ["", "ELM327 v1.5"]
        if c == "I":
            return ["ELM327 v1.5"]
        if c == "@1":
            return ["SIMULATED OBDII to RS232 Interpreter"]
        if c == "RV":
            return [f"{self.voltage:.1f}V"]
        if c == "DPN":
            return [self.protocol]
        if c == "DP":
            return ["ISO 15765-4 (CAN 11/500)"]
        if c.startswith("E"):
            self.echo = c == "E1"
        elif c.startswith("L") and len(c) == 2:
            self.linefeeds = c == "L1"
        elif c.startswith("S") and c[1:] in ("0", "1"):
            self.spaces = c == "S1"
        elif c.startswith("H") and len(c) == 2:
            self.headers = c == "H1"
        elif c.startswith("SH"):
            self.header = c[2:]
        elif c.startswith("SP"):
            self.protocol = c[2:]
        elif c == "D":
            self.header = "7DF"
        return ["OK"]


class MockTransport(Transport):
    """Transport whose far end is a responder function (simulator or replay)."""

    def __init__(self, responder: Callable[[str], str], latency: float = 0.02, chunk: int = 20,
                 name: str = "Simulador"):
        super().__init__()
        self._responder = responder
        self._latency = latency
        self._chunk = chunk
        self._open = False
        self._name = name
        self._tasks: set[asyncio.Task] = set()

    @property
    def is_open(self) -> bool:
        return self._open

    @property
    def description(self) -> str:
        return self._name

    async def open(self) -> None:
        self._open = True

    async def close(self) -> None:
        self._open = False
        for t in self._tasks:
            t.cancel()

    async def _write_raw(self, data: bytes) -> None:
        cmd = data.decode("ascii").rstrip("\r")
        reply = self._responder(cmd)
        task = asyncio.get_running_loop().create_task(self._send_back(reply))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _send_back(self, reply: str) -> None:
        await asyncio.sleep(self._latency)
        raw = reply.encode("ascii")
        for i in range(0, len(raw), self._chunk):
            if not self._open:
                return
            self._deliver(raw[i : i + self._chunk])
            await asyncio.sleep(0.001)


def simulator_transport(state: str = "ready", latency: float = 0.02) -> tuple[MockTransport, SimulatedCar]:
    car = SimulatedCar(state)
    return MockTransport(car.handle, latency=latency, name=f"Simulador ({state})"), car


class CaptureReplay:
    """Responder that replays responses from a capture JSONL file.

    Matches on (current header, command). Repeated requests cycle through the
    recorded answers in order, so a READY-mode capture replays as a live feed.
    """

    def __init__(self, path: Path):
        self.header = "7DF"
        self.table: dict[tuple[str, str], deque[str]] = defaultdict(deque)
        hdr = "7DF"
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("type") != "exchange":
                continue
            cmd = rec["cmd"]
            if cmd.startswith("ATSH"):
                hdr = cmd[4:]
            elif cmd in ("ATZ", "ATD"):
                hdr = "7DF"
            self.table[(hdr, cmd)].append(rec["resp"])
        log.info("Loaded %d distinct exchanges from %s", len(self.table), path)

    def __call__(self, cmd: str) -> str:
        if cmd.startswith("ATSH"):
            self.header = cmd[4:]
        elif cmd in ("ATZ", "ATD"):
            self.header = "7DF"
        q = self.table.get((self.header, cmd))
        if not q:
            return "OK\r\r>" if cmd.startswith("AT") else "NO DATA\r\r>"
        resp = q[0]
        q.rotate(-1)
        return resp if resp.endswith(">") else resp + ">"


def replay_transport(path: Path) -> MockTransport:
    return MockTransport(CaptureReplay(path), name=f"Replay {Path(path).name}")
