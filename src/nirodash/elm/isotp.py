"""ISO 15765-2 (ISO-TP) reassembly of CAN frames printed by the ELM327 (ATH1, ATCAF1).

Each frame is ``(header, data)`` where ``data`` starts with the PCI byte.
Messages from different response headers (ECUs) are reassembled independently.
A message with missing, duplicate or out-of-order consecutive frames, or that
is shorter than announced, is reported as an :class:`IsoTpError` and never
returned partially decoded.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IsoTpError:
    header: str
    reason: str


@dataclass
class _Pending:
    length: int
    data: bytearray
    next_seq: int
    broken: str | None = None


def reassemble(frames: list[tuple[str, bytes]]) -> dict[str, list[bytes | IsoTpError]]:
    """Return, per response header, the list of complete messages (or errors)."""
    out: dict[str, list[bytes | IsoTpError]] = {}
    pending: dict[str, _Pending] = {}

    def emit(header: str, item: bytes | IsoTpError) -> None:
        out.setdefault(header, []).append(item)

    for header, data in frames:
        if not data:
            emit(header, IsoTpError(header, "empty frame"))
            continue
        pci = data[0] >> 4
        if pci == 0x0:  # Single frame
            length = data[0] & 0x0F
            if header in pending:
                emit(header, IsoTpError(header, "single frame interrupted multi-frame message"))
                del pending[header]
            if length == 0 or length > len(data) - 1:
                emit(header, IsoTpError(header, f"bad single-frame length {length}"))
                continue
            emit(header, bytes(data[1 : 1 + length]))
        elif pci == 0x1:  # First frame
            if len(data) < 2:
                emit(header, IsoTpError(header, "truncated first frame"))
                continue
            if header in pending:
                emit(header, IsoTpError(header, "new first frame before previous message completed"))
            length = ((data[0] & 0x0F) << 8) | data[1]
            if length == 0:
                emit(header, IsoTpError(header, "first frame length 0"))
                pending.pop(header, None)
                continue
            if length <= len(data) - 2:
                # Non-standard but seen on the real car (HVAC 7BB sends FF with length 7 for a
                # 7-byte answer): the whole message fits in the first frame.
                pending.pop(header, None)
                emit(header, bytes(data[2 : 2 + length]))
                continue
            pending[header] = _Pending(length=length, data=bytearray(data[2:]), next_seq=1)
        elif pci == 0x2:  # Consecutive frame
            p = pending.get(header)
            if p is None:
                emit(header, IsoTpError(header, "consecutive frame without first frame"))
                continue
            seq = data[0] & 0x0F
            if p.broken is None and seq != p.next_seq:
                p.broken = f"sequence error: expected {p.next_seq:X}, got {seq:X}"
            p.next_seq = (p.next_seq + 1) & 0x0F
            p.data.extend(data[1:])
            if len(p.data) >= p.length:
                del pending[header]
                if p.broken:
                    emit(header, IsoTpError(header, p.broken))
                else:
                    emit(header, bytes(p.data[: p.length]))
        elif pci == 0x3:  # Flow control - not expected from ECUs; ignore
            continue
        else:
            emit(header, IsoTpError(header, f"unknown PCI type {pci:X}"))

    for header, p in pending.items():
        emit(header, IsoTpError(header, f"incomplete message: {len(p.data)}/{p.length} bytes"))
    return out
