"""PID definitions (YAML data files) and the declarative decoder.

Byte convention: ``byte`` is a 0-based index into the response data AFTER the
positive-response SID and the echoed DID/PID (for ``62 01 01 AA ..`` AA is byte 0).
No formulas are evaluated: value = raw * scale + offset, with optional bit
extraction, signedness, endianness, enum mapping and array repetition.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from importlib import resources
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Repeat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    count: int | Literal["auto"] = "auto"   # auto: as many as the response holds
    stride: int = 1
    base: int = 0                            # array index of the first element (e.g. cell 33 -> 32)


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    byte: int = Field(ge=0)
    length: int = Field(default=1, ge=1, le=4)
    signed: bool = False
    endian: Literal["big", "little"] = "big"
    bit: int | None = Field(default=None, ge=0, le=7)
    scale: float = 1.0
    offset: float = 0.0
    unit: str = ""
    min: float | None = None
    max: float | None = None
    zero_is_null: bool = False
    decimals: int = 1
    enum: dict[int, str] | None = None
    repeat: Repeat | None = None
    source: str
    verified: bool = False
    notes: str = ""

    @model_validator(mode="after")
    def _check(self) -> Signal:
        if self.bit is not None and self.length != 1:
            raise ValueError(f"{self.key}: bit extraction requires length 1")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError(f"{self.key}: min > max")
        return self


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    service: Literal["22", "01", "09"]
    did: str
    group: Literal["fast", "medium", "slow", "on_demand"] = "medium"
    min_length: int = 0                      # minimum data length after the echo
    atst: str | None = Field(default=None, pattern=r"^[0-9A-Fa-f]{2}$")  # ELM response timeout (x4 ms) for slow ECUs
    signals: list[Signal]

    @field_validator("did")
    @classmethod
    def _hex(cls, v: str) -> str:
        v = v.upper()
        bytes.fromhex(v)
        return v

    @property
    def request_hex(self) -> str:
        return self.service + self.did


class EcuFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ecu: str
    name: str
    request_header: str
    response_header: str
    requests: list[Request]

    @model_validator(mode="after")
    def _unique(self) -> EcuFile:
        keys = [s.key for r in self.requests for s in r.signals if s.repeat is None]
        dup = {k for k in keys if keys.count(k) > 1}
        if dup:
            raise ValueError(f"{self.ecu}: duplicate signal keys {sorted(dup)}")
        return self


@dataclass
class Decoded:
    values: dict[str, float | str | None] = field(default_factory=dict)
    arrays: dict[str, dict[int, float]] = field(default_factory=dict)
    rejected: dict[str, str] = field(default_factory=dict)   # key -> reason (out of range, short)


def _raw(sig: Signal, data: bytes, start: int) -> int | None:
    end = start + sig.length
    if end > len(data):
        return None
    raw = int.from_bytes(data[start:end], sig.endian, signed=sig.signed)
    if sig.bit is not None:
        raw = (data[start] >> sig.bit) & 1
    return raw


def _value(sig: Signal, raw: int) -> tuple[float | str | None, str | None]:
    if sig.zero_is_null and raw == 0:
        return None, "zero (no value)"
    if sig.enum is not None:
        return sig.enum.get(raw, f"0x{raw:X}"), None
    v = raw * sig.scale + sig.offset
    if (sig.min is not None and v < sig.min) or (sig.max is not None and v > sig.max):
        return None, f"out of range: {v:g}"
    return round(v, max(sig.decimals, 0) + 2), None


def decode(req: Request, data: bytes) -> Decoded:
    out = Decoded()
    if len(data) < req.min_length:
        for s in req.signals:
            out.rejected[s.key] = f"response too short ({len(data)} < {req.min_length})"
        return out
    for sig in req.signals:
        if sig.repeat is None:
            raw = _raw(sig, data, sig.byte)
            if raw is None:
                out.rejected[sig.key] = "response too short"
                continue
            v, why = _value(sig, raw)
            out.values[sig.key] = v
            if why:
                out.rejected[sig.key] = why
            continue
        arr = out.arrays.setdefault(sig.key, {})
        rep = sig.repeat
        n = rep.count if rep.count != "auto" else max(0, (len(data) - sig.byte) // rep.stride)
        for i in range(n):
            raw = _raw(sig, data, sig.byte + i * rep.stride)
            if raw is None:
                break
            v, why = _value(sig, raw)
            if v is None or isinstance(v, str):
                out.rejected[f"{sig.key}[{rep.base + i}]"] = why or "non-numeric"
                continue
            arr[rep.base + i] = float(v)
    return out


def load_ecu_file(text: str) -> EcuFile:
    return EcuFile.model_validate(yaml.safe_load(text))


def load_all() -> dict[str, EcuFile]:
    pkg = resources.files("nirodash.data").joinpath("pids")
    files = {}
    for entry in sorted(pkg.iterdir(), key=lambda p: p.name):
        if entry.name.endswith((".yaml", ".yml")):
            ecu = load_ecu_file(entry.read_text(encoding="utf-8"))
            files[ecu.ecu] = ecu
    return files


def signal_index(files: dict[str, EcuFile]) -> dict[str, tuple[EcuFile, Request, Signal]]:
    idx = {}
    for f in files.values():
        for r in f.requests:
            for s in r.signals:
                idx.setdefault(s.key, (f, r, s))
    return idx
