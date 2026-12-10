"""Polling scheduler: reads the PIDs the UI needs, at group-dependent rates.

* Groups: fast (~1 s), medium (~8 s), slow (~60 s); rates from Settings.
* Only the requests "wanted" by the visible tab (plus Overview essentials and
  logging) are polled.
* Due requests are ordered by ECU header to minimise ATSH switches.
* Car state is re-evaluated from ATRV + BMS 0101. When the car is OFF or
  ASLEEP, polling drops to one BMS probe every ``idle_probe_s``; after
  ``sleep_stop_s`` without the car waking, polling stops (12 V protection).
All requests go through Elm327Session -> SafeCommandGuard.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from nirodash.elm.session import Elm327Session
from nirodash.i18n import tr
from nirodash.obd.carstate import CarState, classify
from nirodash.obd.derived import derive
from nirodash.obd.pids import EcuFile, Request, decode
from nirodash.obd.trip import TripComputer
from nirodash.obd.uds import Positive

log = logging.getLogger(__name__)

BMS_PRIMARY = "bms_0101"
DTC_REQUEST_ID = "obd_dtc_count"
CHARGE_CONFIRM_SAMPLES = 3     # consecutive "charging" evaluations before switching state
ASLEEP_AFTER_MISSES = 2        # consecutive silent BMS polls before the state becomes ASLEEP


@dataclass
class PollConfig:
    fast_s: float = 1.0
    medium_s: float = 8.0
    slow_s: float = 60.0
    state_s: float = 10.0
    idle_probe_s: float = 30.0
    sleep_stop_s: float = 600.0

    def interval(self, group: str) -> float:
        return {"fast": self.fast_s, "medium": self.medium_s, "slow": self.slow_s}.get(group, self.slow_s)


@dataclass
class Snapshot:
    values: dict = field(default_factory=dict)            # key -> value (latest good)
    arrays: dict = field(default_factory=dict)            # key -> {index: value}
    derived: dict = field(default_factory=dict)
    stamps: dict = field(default_factory=dict)            # key -> monotonic time of last update
    rejected: dict = field(default_factory=dict)          # key -> reason (last attempt)
    state: str = CarState.UNKNOWN.value
    adapter_v: float | None = None
    updated: set = field(default_factory=set)             # keys updated in this publish


@dataclass
class _Job:
    ecu: EcuFile
    req: Request


class Poller:
    def __init__(self, session: Elm327Session, files: dict[str, EcuFile], config: PollConfig | None = None,
                 publish: Callable[[Snapshot], None] | None = None,
                 on_state: Callable[[str], None] | None = None,
                 on_log: Callable[[str], None] | None = None):
        self.session = session
        self.config = config or PollConfig()
        self.publish = publish or (lambda _s: None)
        self.on_state = on_state or (lambda _s: None)
        self.on_log = on_log or (lambda _m: None)
        self.jobs: dict[str, _Job] = {r.id: _Job(f, r) for f in files.values() for r in f.requests}
        self.wanted: set[str] = {BMS_PRIMARY}
        self.snapshot = Snapshot()
        self._next_due: dict[str, float] = {}
        self._running = False
        self._state = CarState.UNKNOWN
        self._idle_since: float | None = None
        self._bms_answered = True
        self._bms_miss = 0
        self.stopped_for_sleep = False
        self._charge_votes = 0
        self.trip = TripComputer()

    # ------------------------------------------------------------ control
    def set_wanted(self, ids: set[str]) -> None:
        unknown = ids - set(self.jobs) - {DTC_REQUEST_ID}
        if unknown:
            log.warning("Unknown request ids ignored: %s", sorted(unknown))
        self.wanted = (ids & (set(self.jobs) | {DTC_REQUEST_ID})) | {BMS_PRIMARY}
        for rid in self.wanted:
            self._next_due.setdefault(rid, 0.0)

    def stop(self) -> None:
        self._running = False

    @property
    def state(self) -> CarState:
        return self._state

    # ------------------------------------------------------------ main loop
    async def run(self) -> None:
        self._running = True
        self.stopped_for_sleep = False
        next_state = 0.0
        for rid in self.wanted:
            self._next_due.setdefault(rid, 0.0)
        while self._running:
            now = time.monotonic()
            if now >= next_state:
                await self._update_state(read_voltage=True)
                next_state = now + self.config.state_s
            idle = self._state in (CarState.OFF, CarState.ASLEEP)
            wall = time.time()        # wall clock: survives laptop sleep, unlike monotonic on Windows
            if idle:
                if self._idle_since is None:
                    self._idle_since = wall
                    self.on_log(tr("log.idle", state=tr(f"carstate.{self._state.value}"), s=f"{self.config.idle_probe_s:.0f}"))
                elif wall - self._idle_since >= self.config.sleep_stop_s:
                    self.on_log(tr("polling.stopped_sleep"))
                    self.stopped_for_sleep = True
                    self._running = False
                    break
                due = [BMS_PRIMARY] if self._next_due.get(BMS_PRIMARY, 0) <= now else []
            else:
                self._idle_since = None
                due = [rid for rid in self.wanted if self._next_due.get(rid, 0) <= now]
            if not due:
                wake = min([self._next_due.get(r, now + 0.2) for r in (self.wanted if not idle else {BMS_PRIMARY})]
                           + [next_state])
                await asyncio.sleep(max(0.02, min(0.5, wake - time.monotonic())))
                continue
            due.sort(key=self._sort_key)
            for rid in due:
                if not self._running:
                    break
                await self._execute(rid)
                interval = self.config.idle_probe_s if idle else self._interval(rid)
                self._next_due[rid] = time.monotonic() + interval

    def _interval(self, rid: str) -> float:
        if rid == DTC_REQUEST_ID:
            return self.config.slow_s
        return self.config.interval(self.jobs[rid].req.group)

    def _sort_key(self, rid: str):
        if rid == DTC_REQUEST_ID:
            return ("7DF", 9, rid)
        job = self.jobs[rid]
        order = {"fast": 0, "medium": 1, "slow": 2, "on_demand": 3}[job.req.group]
        return (job.ecu.request_header, order, rid)

    # ------------------------------------------------------------ execution
    async def _execute(self, rid: str) -> None:
        if rid == DTC_REQUEST_ID:
            await self._dtc_count()
            return
        job = self.jobs[rid]
        req = job.req
        result = await self.session.request(job.ecu.request_header, req.request_hex, timeout=2.5, retries=1,
                                            atst=req.atst.upper() if req.atst else None)
        pos = result.positive(job.ecu.response_header)
        if rid == BMS_PRIMARY:
            # The BMS counts as awake if it sent anything at all - an incomplete multi-frame reply
            # (only the first frame, seen while the car wakes up, capture 2026-12-10 14:58) or a
            # negative response. Only two silent polls in a row mean ASLEEP.
            hdr = job.ecu.response_header
            heard = (pos is not None or hdr in result.responses
                     or any(e.header == hdr for e in result.isotp_errors))
            self._bms_miss = 0 if heard else self._bms_miss + 1
            self._bms_answered = self._bms_miss < ASLEEP_AFTER_MISSES
        if pos is None:
            for s in req.signals:
                self.snapshot.rejected[s.key] = "no response" if not result.responses else "negative response"
            if rid == BMS_PRIMARY:
                await self._update_state(read_voltage=False)
            return
        dec = decode(req, pos.data)   # Positive.data already excludes SID + echoed DID/PID
        now = time.monotonic()
        updated = set()
        for k, v in dec.values.items():
            if v is not None:
                self.snapshot.values[k] = v
                self.snapshot.stamps[k] = now
                updated.add(k)
                self.snapshot.rejected.pop(k, None)
        for k, arr in dec.arrays.items():
            if arr:
                self.snapshot.arrays.setdefault(k, {}).update(arr)
                self.snapshot.stamps[k] = now
                updated.add(k)
        self.snapshot.rejected.update(dec.rejected)
        if rid == BMS_PRIMARY:
            await self._update_state(read_voltage=False)
            v, i = self.snapshot.values.get("hv_voltage"), self.snapshot.values.get("hv_current")
            if "hv_current" in updated and isinstance(v, (int, float)) and isinstance(i, (int, float)):
                self.trip.add_power(now, v * i / 1000.0, self._state is CarState.CHARGING)
        if "vehicle_speed_kmh" in updated:
            self.trip.add_speed(now, float(self.snapshot.values["vehicle_speed_kmh"]))
        self._publish(updated)

    async def _dtc_count(self) -> None:
        total = 0
        answered = False
        for mode, key in (("03", "dtc_stored_count"), ("07", "dtc_pending_count")):
            r = await self.session.request("7DF", mode, timeout=2.0, retries=0)
            count = 0
            for resp in r.responses.values():
                if isinstance(resp, Positive) and resp.data:
                    answered = True
                    count += resp.data[0]
            if answered:
                self.snapshot.values[key] = count
                self.snapshot.stamps[key] = time.monotonic()
            total += count
        if answered:
            self._publish({"dtc_stored_count", "dtc_pending_count"})

    async def _update_state(self, read_voltage: bool) -> None:
        if read_voltage:
            v = await self.session.read_voltage()
            if v is not None:
                self.snapshot.adapter_v = v
                self.snapshot.values["adapter_v"] = v
                self.snapshot.stamps["adapter_v"] = time.monotonic()
        v = self.snapshot.values
        new = classify(self.snapshot.adapter_v, self._bms_answered,
                       v.get("hv_current") if self._bms_answered else None,
                       v.get("motor_rpm") if self._bms_answered else None)
        if new is CarState.CHARGING and self._state is not CarState.CHARGING:
            self._charge_votes += 1
            if self._charge_votes < CHARGE_CONFIRM_SAMPLES:
                return                    # debounce: a single negative sample (end of regen) is not charging
        else:
            self._charge_votes = 0
        if new != self._state:
            self._state = new
            self.snapshot.state = new.value
            self.on_log(tr("log.state", state=tr(f"carstate.{new.value}")))
            self.on_state(new.value)
            self._publish({"state"})

    def _publish(self, updated: set) -> None:
        s = self.snapshot
        s.derived = derive(s.values, s.arrays)
        s.derived.update(self.trip.as_values())
        s.updated = set(updated)
        self.publish(Snapshot(dict(s.values), {k: dict(v) for k, v in s.arrays.items()}, dict(s.derived),
                              dict(s.stamps), dict(s.rejected), s.state, s.adapter_v, set(updated)))
