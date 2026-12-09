"""BLE GATT transport for ELM327 clones such as the Vgate iCar Pro BLE 4.0.

The adapter does not expose SPP/COM. We connect with bleak (WinRT backend) and
look for a (notify, write) characteristic pair. Candidate layouts reported by
the community (no official Vgate documentation):

* service 0x18F0: notify 0x2AF0, write 0x2AF1
  https://abrp.featurebase.app/p/add-odb-support-for-vgate-icar-pro-bluetooth-40-ble-2
* service E7810A71-73AE-499D-8C15-FAA9AEF0C3F2: char BEF8D6C9-9C21-4C9E-B632-BD58C1009F9F
  (notify + write on one characteristic), reported on Stack Overflow q/61427535
* service 0xFFF0: notify 0xFFF1, write 0xFFF2 (generic ELM BLE clones)

The session decides which candidate works by sending ``ATI`` (through the
guard) and waiting for the ``>`` prompt, see ``Elm327Session.connect``.

Do NOT pair the adapter in Windows Settings; GATT access works unpaired.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from bleak import BleakClient, BleakScanner
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.device import BLEDevice
from bleak.exc import BleakBluetoothNotAvailableError, BleakDeviceNotFoundError, BleakError

from .base import Transport, TransportError

log = logging.getLogger(__name__)


def _uuid16(short: str) -> str:
    return f"0000{short.lower()}-0000-1000-8000-00805f9b34fb"


KNOWN_LAYOUTS: list[tuple[str, str, str]] = [
    # (service, notify char, write char)
    (_uuid16("18f0"), _uuid16("2af0"), _uuid16("2af1")),
    ("e7810a71-73ae-499d-8c15-faa9aef0c3f2", "bef8d6c9-9c21-4c9e-b632-bd58c1009f9f",
     "bef8d6c9-9c21-4c9e-b632-bd58c1009f9f"),
    (_uuid16("fff0"), _uuid16("fff1"), _uuid16("fff2")),
    (_uuid16("ffe0"), _uuid16("ffe1"), _uuid16("ffe1")),
]

LIKELY_NAME_HINTS = ("vlink", "ios-vlink", "android-vlink", "icar", "vgate", "obd", "elm", "v-link", "obdii")


@dataclass
class ScanResult:
    name: str
    address: str
    rssi: int | None
    likely_adapter: bool
    device: BLEDevice


@dataclass(frozen=True)
class GattCandidate:
    service: str
    notify: str
    write: str
    known: bool

    def label(self) -> str:
        return f"svc {self.service[:8]} notify {self.notify[:8]} write {self.write[:8]}"


def _map_bt_error(exc: BaseException) -> TransportError:
    if isinstance(exc, BleakBluetoothNotAvailableError):
        return TransportError(str(exc), "err.bt_unavailable")
    if isinstance(exc, BleakDeviceNotFoundError):
        return TransportError(str(exc), "err.adapter_not_found")
    return TransportError(str(exc), "err.ble_generic")


async def scan(timeout: float = 6.0) -> list[ScanResult]:
    try:
        found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    except BleakError as exc:
        raise _map_bt_error(exc) from exc
    out = []
    for device, adv in found.values():
        name = adv.local_name or device.name or ""
        likely = any(h in name.lower() for h in LIKELY_NAME_HINTS) or any(
            u.lower() in (lay[0] for lay in KNOWN_LAYOUTS) for u in adv.service_uuids
        )
        out.append(ScanResult(name or "(sem nome)", device.address, adv.rssi, likely, device))
    out.sort(key=lambda r: (not r.likely_adapter, -(r.rssi or -999)))
    return out


class BleTransport(Transport):
    def __init__(self, target: BLEDevice | str, connect_timeout: float = 20.0):
        super().__init__()
        self._target = target
        self._timeout = connect_timeout
        self._client: BleakClient | None = None
        self._notify: BleakGATTCharacteristic | None = None
        self._write: BleakGATTCharacteristic | None = None
        self._write_with_response = False
        self.candidates: list[GattCandidate] = []
        self.services_dump: list[str] = []
        self.selected: GattCandidate | None = None
        self._closing = False

    @property
    def is_open(self) -> bool:
        return bool(self._client and self._client.is_connected and self._write and self._notify)

    @property
    def description(self) -> str:
        addr = self._target if isinstance(self._target, str) else self._target.address
        sel = self.selected.label() if self.selected else "?"
        return f"BLE {addr} ({sel})"

    async def open(self) -> None:
        """Connect and enumerate GATT candidates. Call ``use_candidate`` next."""
        try:
            self._client = BleakClient(self._target, disconnected_callback=self._on_disc, timeout=self._timeout)
            await self._client.connect()
        except BleakError as exc:
            raise _map_bt_error(exc) from exc
        except asyncio.TimeoutError as exc:
            raise TransportError("connect timeout", "err.connect_timeout") from exc
        self.candidates = self._find_candidates()
        if not self.candidates:
            await self.close()
            raise TransportError("no notify/write characteristic pair found", "err.no_gatt_pair")

    def _find_candidates(self) -> list[GattCandidate]:
        assert self._client is not None
        services = self._client.services
        self.services_dump = []
        by_uuid: dict[str, BleakGATTCharacteristic] = {}
        generic: list[GattCandidate] = []
        for svc in services:
            chars = list(svc.characteristics)
            self.services_dump.append(
                f"{svc.uuid}: " + ", ".join(f"{c.uuid}[{'/'.join(c.properties)}]" for c in chars)
            )
            notifies = [c for c in chars if {"notify", "indicate"} & set(c.properties)]
            writes = [c for c in chars if {"write", "write-without-response"} & set(c.properties)]
            for c in chars:
                by_uuid[f"{svc.uuid.lower()}|{c.uuid.lower()}"] = c
            for n in notifies:
                for w in writes:
                    generic.append(GattCandidate(svc.uuid.lower(), n.uuid.lower(), w.uuid.lower(), False))
        known = []
        for svc_u, n_u, w_u in KNOWN_LAYOUTS:
            if f"{svc_u}|{n_u}" in by_uuid and f"{svc_u}|{w_u}" in by_uuid:
                known.append(GattCandidate(svc_u, n_u, w_u, True))
        rest = [c for c in generic if (c.service, c.notify, c.write) not in {(k.service, k.notify, k.write) for k in known}]
        log.info("GATT services: %s", " | ".join(self.services_dump))
        return known + rest

    def _char(self, svc_uuid: str, char_uuid: str) -> BleakGATTCharacteristic:
        assert self._client is not None
        for svc in self._client.services:
            if svc.uuid.lower() == svc_uuid:
                for c in svc.characteristics:
                    if c.uuid.lower() == char_uuid:
                        return c
        raise TransportError(f"characteristic {char_uuid} missing", "err.no_gatt_pair")

    async def use_candidate(self, cand: GattCandidate) -> None:
        assert self._client is not None
        if self._notify is not None:
            try:
                await self._client.stop_notify(self._notify)
            except BleakError:
                pass
        self._notify = self._char(cand.service, cand.notify)
        self._write = self._char(cand.service, cand.write)
        self._write_with_response = "write-without-response" not in self._write.properties
        try:
            await self._client.start_notify(self._notify, self._on_notify)
        except BleakError as exc:
            raise _map_bt_error(exc) from exc
        self.selected = cand

    def _on_notify(self, _char: BleakGATTCharacteristic, data: bytearray) -> None:
        self._deliver(bytes(data))

    def _on_disc(self, _client: BleakClient) -> None:
        if self._closing:
            return
        log.warning("BLE adapter disconnected unexpectedly")
        if self.on_disconnect:
            self.on_disconnect()

    async def _write_raw(self, data: bytes) -> None:
        assert self._client is not None and self._write is not None
        chunk = 20 if self._write_with_response else max(20, self._write.max_write_without_response_size)
        try:
            for i in range(0, len(data), chunk):
                await self._client.write_gatt_char(self._write, data[i : i + chunk], response=self._write_with_response)
        except BleakError as exc:
            raise _map_bt_error(exc) from exc

    async def close(self) -> None:
        self._closing = True
        client, self._client = self._client, None
        self._notify = self._write = None
        if client is not None:
            try:
                await client.disconnect()
            except BleakError:
                pass
