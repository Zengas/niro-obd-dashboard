"""Mock transports: a simulated ELM327 + car, and capture-file replay.

These sit BELOW the safety guard (they subclass Transport, so every write is
verified by ``verify_authorized`` first). They never need the real car.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import time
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


def _load_templates() -> dict:
    from importlib import resources

    text = resources.files("nirodash.data").joinpath("sim_templates.json").read_text(encoding="utf-8")
    return json.loads(text)


class SimulatedCar:
    """ELM327 + Niro EV (SG2) emulator answering with REAL captured messages.

    Templates come from VIN-masked captures of the user's car
    (``data/sim_templates.json``). States:
      ready     car in READY, live current/voltage/cells vary over time
      charging  AC charging (~7 kW), live
      off       car switched off (BMS/VCU still answer; motor/charger/HVAC do not)
      asleep    nothing answers (NO DATA)
    Unknown physical requests get a negative response (7F 22 31), like the car.
    """

    VIN = "SIMVIN0NIRO000001"  # obviously fake, 17 chars; replaces the masked VIN in templates
    STATES = ("ready", "charging", "off", "asleep")
    _TEMPLATES: dict | None = None

    def __init__(self, state: str = "ready"):
        if SimulatedCar._TEMPLATES is None:
            SimulatedCar._TEMPLATES = _load_templates()
        self.state = state
        self.echo = True
        self.headers = False
        self.spaces = True
        self.linefeeds = True
        self.header = "7DF"
        self.protocol = "6"
        self.tick = 0
        self.t0 = time.monotonic()
        self.ecus: dict[str, EcuHandler] = {}   # optional overrides: response header -> handler
        # Demo fault codes (simulator only, off by default): tx -> [(hi, mid, ftb, status)], mode -> [(a, b)]
        self.uds_dtcs: dict[str, list[tuple[int, int, int, int]]] = {}
        self.obd_dtcs: dict[str, list[tuple[int, int]]] = {}
        self.reject_mask_ff: set[str] = set()     # tx headers that answer 19 02 FF with NRC 0x31 (like 706/796)

    # ----------------------------------------------------------- dynamics
    @property
    def voltage(self) -> float:
        return {"ready": 13.1, "charging": 13.1, "off": 11.9, "asleep": 12.3}.get(self.state, 12.5)

    def _live(self) -> tuple[float, float]:
        """(pack current A, pack voltage V) for the current moment."""
        t = time.monotonic() - self.t0
        if self.state == "ready":
            i = 14 + 32 * math.sin(t / 6.0) + 6 * math.sin(t / 1.7)          # -24..52 A incl. regen
        elif self.state == "charging":
            i = -18.0 + 0.3 * math.sin(t)                                     # ~7 kW AC
        else:
            i = 0.0
        v = 399.4 - 0.06 * i
        return round(i, 1), round(v, 1)

    def _dynamic(self, key: str, msg: bytes) -> bytes:
        if self.state not in ("ready", "charging"):
            return msg
        m = bytearray(msg)
        i, v = self._live()
        base = int(v / 96 * 50)                           # raw counts (0.02 V)
        if key == "7E4|220101" and len(m) >= 62:
            m[13:15] = int(i * 10).to_bytes(2, "big", signed=True)
            m[15:17] = int(v * 10).to_bytes(2, "big")
            bumps = [n for n in range(96) if self._bump(n)]
            m[26], m[27] = base + 1, bumps[0] + 1        # max cell value / number (1-based)
            m[28], m[29] = base, next(n for n in range(96) if not self._bump(n)) + 1
            op = int.from_bytes(m[49:53], "big") + int(time.monotonic() - self.t0)
            m[49:53] = op.to_bytes(4, "big")
            rpm = int(self._speed() * 66) if self.state == "ready" else 0     # d53-54 motor rpm
            m[56:58] = rpm.to_bytes(2, "big", signed=True)
        elif key == "7E2|22E004" and len(m) >= 17 and self.state == "ready":
            m[13:15] = int(self._speed() / 0.015625).to_bytes(2, "little", signed=True)   # d10-11 speed
        elif key in ("7E4|220102", "7E4|220103", "7E4|220104") and len(m) >= 39:
            first = {"2": 0, "3": 32, "4": 64}[key[-1]]
            for k in range(32):
                m[7 + k] = base + self._bump(first + k)
        return bytes(m)

    _PRESENT: set[str] | None = None

    @classmethod
    def _present(cls) -> set[str]:
        """Physical addresses that answer in the real captures (plus OBC, which answers NRCs)."""
        if cls._PRESENT is None:
            hdrs = {k.split("|")[0] for st in cls._TEMPLATES.values() if isinstance(st, dict) for k in st}
            cls._PRESENT = (hdrs - {"7DF"}) | {"7E5"}
        return cls._PRESENT

    def _speed(self) -> float:
        """Simulated urban drive cycle (km/h), consistent with the simulated current."""
        t = time.monotonic() - self.t0
        return max(0.0, 32 + 22 * math.sin(t / 6.0) + 6 * math.sin(t / 1.7))

    @staticmethod
    def _bump(n: int) -> bool:
        """Deterministic ~20 % of cells one count (20 mV) higher - like the real pack (delta 20 mV)."""
        return (n * 7 + 3) % 5 == 0

    def _answers(self, cmd: str) -> list[tuple[str, bytes]]:
        if self.state == "asleep":
            return []
        req = bytes.fromhex(cmd)
        if req[:2] == b"\x09\x02" or req[:3] == b"\x22\xf1\x90":
            head = bytes([0x49, 0x02, 0x01]) if req[0] == 0x09 else bytes([0x62, 0xF1, 0x90])
            rx = "7EA" if self.header == "7DF" else f"{int(self.header, 16) + 8:03X}"
            return [(rx, head + self.VIN.encode())]
        if self.header != "7DF":
            rx = f"{int(self.header, 16) + 8:03X}"
            if rx in self.ecus:
                out = self.ecus[rx](req, self)
                return [(rx, out)] if out is not None else []
        if self.header == "7DF" and cmd in self.obd_dtcs:
            pairs = self.obd_dtcs[cmd]
            return [("7EC", bytes([req[0] + 0x40, len(pairs)]) + b"".join(bytes(p) for p in pairs))]
        if req[:3] == b"\x19\x02\xff" and self.header in self.reject_mask_ff:
            return [(f"{int(self.header, 16) + 8:03X}", bytes([0x7F, 0x19, 0x31]))]
        if req[0] == 0x19 and self.header in self.uds_dtcs:
            rx = f"{int(self.header, 16) + 8:03X}"
            recs = self.uds_dtcs[self.header]
            if req[1] == 0x02:
                return [(rx, bytes([0x59, 0x02, 0xFF]) + b"".join(bytes(r) for r in recs))]
            if req[1] == 0x01:
                return [(rx, bytes([0x59, 0x01, 0xFF, 0x01]) + len(recs).to_bytes(2, "big"))]
        key = f"{self.header}|{cmd}"
        table = SimulatedCar._TEMPLATES.get("ready" if self.state == "acc" else self.state, {})
        entry = table.get(key)
        if entry == {} and self.state == "ready":
            # e.g. the cluster replied empty in the READY capture but answered while charging
            entry = SimulatedCar._TEMPLATES.get("charging", {}).get(key) or entry
        if entry is not None:
            return [(rx, self._dynamic(key, bytes.fromhex(h))) for rx, h in sorted(entry.items())]
        if self.header == "7DF":
            if req[0] in (0x03, 0x07, 0x0A):
                return [("7EC", bytes([req[0] + 0x40, 0x00]))]
            return []
        if self.header not in self._present():
            return []                                     # no ECU at this address
        if self.state == "off" and self.header in ("7E3", "744", "7B3", "7D4", "7C6"):
            return []                                     # these ECUs sleep when the car is off
        rx = f"{int(self.header, 16) + 8:03X}"
        if req[0] == 0x19:
            return [(rx, bytes([0x59, req[1], 0xFF]) + (b"\x01\x00\x00" if req[1] == 0x01 else b""))]
        return [(rx, bytes([0x7F, req[0], 0x31]))]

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
        responders = self._answers(cmd)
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
