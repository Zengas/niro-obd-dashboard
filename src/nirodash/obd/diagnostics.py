"""Read-only diagnostics: ECU discovery, identification, DTCs (UDS 0x19 + OBD 03/07/0A), freeze frame.

Every request goes through Elm327Session -> SafeCommandGuard. Only reads are
used: UDS 0x22 (identification DIDs), UDS 0x19 01/02 (DTC information) and
OBD modes 02/03/07/0A. Nothing here can clear or change anything.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from importlib import resources

import yaml

from nirodash.elm.session import Elm327Session
from nirodash.obd.dtc import Dtc, DtcResult, obd_code, parse_obd_dtcs, parse_uds_19_01, parse_uds_19_02
from nirodash.obd.uds import Negative, Positive

log = logging.getLogger(__name__)

PROBE_DID = "22F187"                     # spare part number - any reply (even NRC) proves the ECU exists
ID_DIDS = {"F187": "part_number", "F189": "software", "F191": "hardware", "F197": "system_name"}
DISCOVERY_ATST = "19"                    # 100 ms per probe in a full scan
DTC_ATST = "C8"                          # 800 ms: slow modules (cluster) answer late
DTC_STATUS_MASKS = ("FF", "09", "08")    # all / testFailed+confirmed / confirmed


@dataclass
class EcuInfo:
    tx: str
    name: str = ""
    name_en: str = ""
    confirmed_list: bool = False
    present: bool = False
    probe: str = ""                      # "positive" | "NRC 0x31 requestOutOfRange" | "no response"
    ident: dict[str, str] = field(default_factory=dict)

    @property
    def rx(self) -> str:
        return f"{int(self.tx, 16) + 8:03X}"


@dataclass
class ObdResult:
    stored: list[Dtc] = field(default_factory=list)
    pending: list[Dtc] = field(default_factory=list)
    permanent: list[Dtc] = field(default_factory=list)
    responders: list[str] = field(default_factory=list)
    freeze_frame_dtc: str | None = None
    freeze_frame: dict[str, str] = field(default_factory=dict)   # "PID 0x05" -> raw hex
    error: str = ""


@dataclass
class DiagReport:
    created: datetime = field(default_factory=datetime.now)
    vin: str | None = None
    odometer_km: float | None = None
    ecus: list[EcuInfo] = field(default_factory=list)
    uds: dict[str, DtcResult] = field(default_factory=dict)       # tx -> result
    obd: ObdResult = field(default_factory=ObdResult)
    scan_mode: str = ""

    def all_dtcs(self) -> list[Dtc]:
        out = [d for r in self.uds.values() for d in r.dtcs]
        return out + self.obd.stored + self.obd.pending + self.obd.permanent


def known_ecus() -> list[EcuInfo]:
    text = resources.files("nirodash.data").joinpath("ecus.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    return [EcuInfo(tx=e["tx"].upper(), name=e["name"], name_en=e.get("name_en", e["name"]),
                    confirmed_list=True) for e in data["ecus"]]


def full_scan_addresses() -> list[str]:
    """Every 11-bit physical request address 700-7F7, except 7DF and known response IDs."""
    known = known_ecus()
    response_ids = {e.rx for e in known}
    return [f"{a:03X}" for a in range(0x700, 0x7F8)
            if f"{a:03X}" != "7DF" and f"{a:03X}" not in response_ids]


def _ascii(data: bytes) -> str:
    return "".join(chr(b) for b in data if 0x20 <= b < 0x7F).strip()


Progress = Callable[[int, int, str], None]


class Diagnostics:
    def __init__(self, session: Elm327Session, progress: Progress | None = None):
        self.s = session
        self.progress = progress or (lambda _d, _t, _m: None)
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    # ------------------------------------------------------------ discovery
    async def discover(self, full: bool = False) -> list[EcuInfo]:
        known = {e.tx: e for e in known_ecus()}
        addrs = full_scan_addresses() if full else list(known)
        found: list[EcuInfo] = []
        for n, tx in enumerate(addrs, 1):
            if self.cancelled:
                break
            self.progress(n, len(addrs), f"discover|{tx}")
            info = known.get(tx) or EcuInfo(tx=tx, name=f"ECU {tx}", name_en=f"ECU {tx}")
            r = await self.s.request(tx, PROBE_DID, timeout=1.0, retries=0 if full else 1,
                                     atst=DISCOVERY_ATST if full else None)
            resp = r.responses.get(info.rx)
            if isinstance(resp, Positive):
                info.present, info.probe = True, "positive"
                info.ident["part_number"] = _ascii(resp.data)
            elif isinstance(resp, Negative):
                info.present, info.probe = True, f"NRC 0x{resp.nrc:02X} {resp.name}"
            else:
                info.probe = "no response"
            if info.present:
                found.append(info)
        return found

    async def identify(self, ecus: list[EcuInfo]) -> None:
        for n, e in enumerate(ecus, 1):
            if self.cancelled:
                return
            self.progress(n, len(ecus), f"identify|{e.tx}")
            for did, key in ID_DIDS.items():
                if key in e.ident:
                    continue
                r = await self.s.request(e.tx, "22" + did, timeout=1.0, retries=0)
                p = r.positive(e.rx)
                if p is not None and _ascii(p.data):
                    e.ident[key] = _ascii(p.data)
            if e.ident.get("system_name") and e.name.startswith(("ECU ", "Módulo ")):
                e.name = e.name_en = e.ident["system_name"]   # the module's own name (F197)

    # ------------------------------------------------------------ DTCs
    async def read_uds_dtcs(self, ecus: list[EcuInfo]) -> dict[str, DtcResult]:
        out: dict[str, DtcResult] = {}
        for n, e in enumerate(ecus, 1):
            if self.cancelled:
                break
            self.progress(n, len(ecus), f"dtc|{e.tx}")
            out[e.tx] = await self._read_ecu_dtcs(e)
        return out

    async def _read_ecu_dtcs(self, e: EcuInfo) -> DtcResult:
        """19 02 with status mask FF; on requestOutOfRange retry narrower masks (seen on 706/796)."""
        last: DtcResult | None = None
        for mask in DTC_STATUS_MASKS:
            r = await self.s.request(e.tx, f"1902{mask}", timeout=2.5, retries=1, atst=DTC_ATST)
            resp = r.responses.get(e.rx)
            if isinstance(resp, Positive):
                res = parse_uds_19_02(resp.data, e.rx)
                res.mask = mask
                return res
            if isinstance(resp, Negative):
                last = DtcResult(e.rx, error=f"NRC 0x{resp.nrc:02X} {resp.name}", nrc=resp.nrc)
                if resp.nrc != 0x31:          # only "out of range" is worth retrying with another mask
                    return last
            else:
                return DtcResult(e.rx, error="no response")
        return last or DtcResult(e.rx, error="no response")

    async def read_obd(self) -> ObdResult:
        res = ObdResult()
        self.progress(0, 1, "obd|7DF")
        for mode, target in (("03", res.stored), ("07", res.pending), ("0A", res.permanent)):
            r = await self.s.request("7DF", mode, timeout=2.0, retries=1)
            for hdr, resp in sorted(r.responses.items()):
                if isinstance(resp, Positive):
                    if hdr not in res.responders:
                        res.responders.append(hdr)
                    target.extend(parse_obd_dtcs(resp.data, mode, hdr))
        # Freeze frame: DTC that stored frame 0, then supported PIDs in that frame.
        r = await self.s.request("7DF", "020200", timeout=2.0, retries=0)
        for resp in r.responses.values():
            if isinstance(resp, Positive) and len(resp.data) >= 3 and resp.data[1:3] != b"\x00\x00":
                res.freeze_frame_dtc = obd_code(resp.data[1], resp.data[2])
        if res.freeze_frame_dtc:
            r = await self.s.request("7DF", "020000", timeout=2.0, retries=0)
            pids: list[int] = []
            for resp in r.responses.values():
                if isinstance(resp, Positive) and len(resp.data) >= 5:
                    bits = int.from_bytes(resp.data[1:5], "big")
                    pids = [i + 1 for i in range(32) if bits >> (31 - i) & 1 and i + 1 not in (0x02, 0x20)]
            for pid in pids[:16]:
                r = await self.s.request("7DF", f"02{pid:02X}00", timeout=1.5, retries=0)
                for resp in r.responses.values():
                    if isinstance(resp, Positive):
                        res.freeze_frame[f"PID 0x{pid:02X}"] = resp.data[1:].hex(" ").upper()
        return res

    # ------------------------------------------------------------ full run
    async def full_report(self, full_scan: bool, vin: str | None, odometer_km: float | None) -> DiagReport:
        if odometer_km is None:
            odometer_km = await self.read_odometer()
        rep = DiagReport(vin=vin, odometer_km=odometer_km, scan_mode="full" if full_scan else "quick")
        rep.ecus = await self.discover(full_scan)
        await self.identify(rep.ecus)
        rep.uds = await self.read_uds_dtcs(rep.ecus)
        rep.obd = await self.read_obd()
        return rep

    async def read_odometer(self) -> float | None:
        """Cluster odometer (7C6 22 B002, verified layout) - used when the poller has no value yet."""
        r = await self.s.request("7C6", "22B002", timeout=2.5, retries=1, atst=DTC_ATST)
        p = r.positive("7CE")
        if p is not None and len(p.data) >= 9:
            km = int.from_bytes(p.data[6:9], "big")
            return float(km) if km else None
        return None

    async def count_uds(self, tx: str) -> int | None:
        r = await self.s.request(tx, "1901FF", timeout=1.5, retries=0)
        p = r.positive(f"{int(tx, 16) + 8:03X}")
        return parse_uds_19_01(p.data) if p else None
