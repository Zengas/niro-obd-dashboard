"""Raw session capture to JSONL (for sending back to fix SG2 PID decoding).

Each line is a JSON object. ``type`` is one of:

* ``meta``     - app version, transport, start time
* ``exchange`` - one command and the adapter's full raw reply (up to '>')
* ``event``    - free-form annotation (state changes, user notes)

With ``mask_vin`` (default on) the serial part (last 6 characters) of the VIN
in replies to ``0902`` / ``22F190`` is replaced with '0' in the hex text.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from nirodash import __version__

_VIN_CMDS = {"0902": 3, "22F190": 3}   # cmd -> payload index where VIN starts
_SERIAL_FROM = 11                      # VIN chars 12..17 are the serial number
_MAC = re.compile(r"\b([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b")


def mask_mac(text: str) -> str:
    """Hide the first four octets of a Bluetooth address (captures may be shared)."""
    return _MAC.sub(lambda m: "XX:XX:XX:XX:" + m.group(0)[-5:], text)


def mask_vin_in_reply(cmd: str, reply: str) -> str:
    start = _VIN_CMDS.get(cmd)
    if start is None:
        return reply
    lines = reply.replace("\n", "\r").split("\r")
    # Collect frame lines per header with positions.
    per_header: dict[str, list[int]] = {}
    compact = [ln.replace(" ", "").upper() for ln in lines]
    for idx, c in enumerate(compact):
        if len(c) >= 5 and all(ch in "0123456789ABCDEF" for ch in c) and (len(c) - 3) % 2 == 0:
            per_header.setdefault(c[:3], []).append(idx)
    changed = False
    for _hdr, idxs in per_header.items():
        payload_pos: list[tuple[int, int]] = []  # payload index -> (line idx, data byte idx)
        for li in idxs:
            data = compact[li][3:]
            pci = int(data[0], 16)
            nbytes = len(data) // 2
            if pci == 0:
                first = 1
            elif pci == 1:
                first = 2
            elif pci == 2:
                first = 1
            else:
                continue
            payload_pos.extend((li, b) for b in range(first, nbytes))
        for k in range(start + _SERIAL_FROM, start + 17):
            if k < len(payload_pos):
                li, b = payload_pos[k]
                s = compact[li]
                pos = 3 + 2 * b
                compact[li] = s[:pos] + "30" + s[pos + 2 :]
                changed = True
    if not changed:
        return reply
    out = []
    for orig, c in zip(lines, compact):
        is_frame = len(c) >= 5 and all(ch in "0123456789ABCDEF" for ch in c)
        out.append(c if is_frame else orig)
    return "\r".join(out)


class CaptureWriter:
    def __init__(self, path: Path, transport_desc: str, mask_vin: bool = True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.mask_vin = mask_vin
        self._lock = threading.Lock()
        self._fh = self.path.open("a", encoding="utf-8")
        self._t0 = time.monotonic()
        self.count = 0
        self._write({
            "type": "meta",
            "app": "NiroDash",
            "version": __version__,
            "transport": mask_mac(transport_desc),
            "started": datetime.now(timezone.utc).isoformat(),
            "vin_masked": mask_vin,
        })

    def _write(self, obj: dict) -> None:
        with self._lock:
            if self._fh.closed:
                return
            self._fh.write(json.dumps(obj, ensure_ascii=True) + "\n")
            self._fh.flush()

    def exchange(self, cmd: str, reply: str, t_start: float, t_end: float) -> None:
        if self.mask_vin:
            reply = mask_vin_in_reply(cmd, reply)
        self.count += 1
        self._write({
            "type": "exchange",
            "t": round(t_start - self._t0, 4),
            "ms": round((t_end - t_start) * 1000, 1),
            "cmd": cmd,
            "resp": reply,
        })

    def event(self, kind: str, **data) -> None:
        self._write({"type": "event", "t": round(time.monotonic() - self._t0, 4), "kind": kind, **data})

    def close(self) -> None:
        with self._lock:
            if not self._fh.closed:
                self._fh.close()
