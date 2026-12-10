"""Local SQLite session log (Documents\\NiroDash\\nirodash.db). Nothing leaves the computer.

Schema
  sessions(id, started, ended, transport, vin_masked, odo_start, odo_end, note)
  samples(session_id, t, key, value)      -- long format, numeric values only
Writes happen on the worker thread (one connection); the UI reads with its own
connection (WAL mode allows concurrent readers).
"""

from __future__ import annotations

import csv
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started REAL NOT NULL, ended REAL, transport TEXT, vin_masked TEXT,
  odo_start REAL, odo_end REAL, note TEXT);
CREATE TABLE IF NOT EXISTS samples(
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  t REAL NOT NULL, key TEXT NOT NULL, value REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_samples ON samples(session_id, key, t);
"""

# Keys worth logging (numeric). Arrays (96 cells) are summarised by derived keys.
LOG_KEYS = (
    "soc_bms", "soc_display", "soh", "hv_voltage", "hv_current", "batt_t_max", "batt_t_min", "cell_v_max",
    "cell_v_min", "aux_v_bms", "adapter_v", "odometer_km", "motor_rpm", "vehicle_speed_kmh", "accel_pedal_pct",
    "cabin_t", "ambient_t", "est_charge_power_w", "ac_input_current", "tp_fl", "tp_fr", "tp_rl", "tp_rr",
    "cum_charge_kwh", "cum_discharge_kwh", "isolation_kohm",
    # derived
    "hv_power_kw", "cell_delta_mv", "trip_kwh_net", "trip_km", "charge_session_kwh",
)


@dataclass
class SessionInfo:
    id: int
    started: float
    ended: float | None
    transport: str
    odo_start: float | None
    odo_end: float | None
    samples: int

    @property
    def duration_s(self) -> float:
        return (self.ended or time.time()) - self.started

    @property
    def km(self) -> float | None:
        if self.odo_start is None or self.odo_end is None:
            return None
        return self.odo_end - self.odo_start


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), check_same_thread=False)
    con.executescript(SCHEMA)
    con.execute("PRAGMA foreign_keys=ON")
    return con


class SessionLogger:
    """Writer used by the worker thread. Buffers rows and commits every ``flush_s``."""

    def __init__(self, path: Path, flush_s: float = 2.0, min_interval_s: float = 1.0):
        self.con = connect(path)
        self.flush_s, self.min_interval_s = flush_s, min_interval_s
        self.session_id: int | None = None
        self._buf: list[tuple] = []
        self._last_flush = time.monotonic()
        self._last_key_t: dict[str, float] = {}

    def start(self, transport: str, vin_masked: str | None = None) -> int:
        self.end()
        cur = self.con.execute("INSERT INTO sessions(started, transport, vin_masked) VALUES (?,?,?)",
                               (time.time(), transport, vin_masked))
        self.con.commit()
        self.session_id = cur.lastrowid
        self._last_key_t.clear()
        return self.session_id

    def log(self, values: dict, derived: dict, updated: set) -> None:
        if self.session_id is None:
            return
        now = time.time()
        merged = {**values, **derived}
        for key in LOG_KEYS:
            if key not in updated and not key.startswith(("hv_power", "cell_delta", "trip_", "charge_session")):
                continue
            v = merged.get(key)
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                continue
            if now - self._last_key_t.get(key, 0) < self.min_interval_s:
                continue
            self._last_key_t[key] = now
            self._buf.append((self.session_id, now, key, float(v)))
        odo = values.get("odometer_km")
        if isinstance(odo, (int, float)) and "odometer_km" in updated:
            self.con.execute("UPDATE sessions SET odo_start=COALESCE(odo_start, ?), odo_end=? WHERE id=?",
                             (odo, odo, self.session_id))
        if time.monotonic() - self._last_flush >= self.flush_s:
            self.flush()

    def flush(self) -> None:
        if self._buf:
            self.con.executemany("INSERT INTO samples(session_id, t, key, value) VALUES (?,?,?,?)", self._buf)
            self._buf.clear()
        self.con.commit()
        self._last_flush = time.monotonic()

    def end(self) -> None:
        if self.session_id is None:
            return
        self.flush()
        self.con.execute("UPDATE sessions SET ended=? WHERE id=?", (time.time(), self.session_id))
        self.con.commit()
        self.session_id = None

    def close(self) -> None:
        self.end()
        self.con.close()


class HistoryStore:
    """Reader used by the UI."""

    def __init__(self, path: Path):
        self.path = path
        self.con = connect(path)

    def sessions(self) -> list[SessionInfo]:
        rows = self.con.execute(
            "SELECT s.id, s.started, s.ended, COALESCE(s.transport,''), s.odo_start, s.odo_end, "
            "(SELECT COUNT(*) FROM samples x WHERE x.session_id = s.id) FROM sessions s ORDER BY s.started DESC"
        ).fetchall()
        return [SessionInfo(*r) for r in rows]

    def keys(self, session_id: int) -> list[str]:
        rows = self.con.execute("SELECT DISTINCT key FROM samples WHERE session_id=? ORDER BY key", (session_id,))
        return [r[0] for r in rows]

    def series(self, session_id: int, key: str) -> list[tuple[float, float]]:
        return self.con.execute("SELECT t, value FROM samples WHERE session_id=? AND key=? ORDER BY t",
                                (session_id, key)).fetchall()

    def delete(self, session_id: int) -> None:
        self.con.execute("DELETE FROM samples WHERE session_id=?", (session_id,))
        self.con.execute("DELETE FROM sessions WHERE id=?", (session_id,))
        self.con.commit()

    def wide_rows(self, session_id: int) -> tuple[list[str], list[list]]:
        """Pivot to one row per second: header + rows (missing cells blank)."""
        keys = self.keys(session_id)
        table: dict[int, dict[str, float]] = {}
        for t, key, v in self.con.execute("SELECT t, key, value FROM samples WHERE session_id=? ORDER BY t",
                                          (session_id,)):
            table.setdefault(int(t), {})[key] = v
        header = ["time"] + keys
        rows = []
        for sec in sorted(table):
            stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(sec))
            rows.append([stamp] + [table[sec].get(k, "") for k in keys])
        return header, rows

    def export_csv(self, session_id: int, path: Path) -> None:
        header, rows = self.wide_rows(session_id)
        with Path(path).open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(header)
            w.writerows(rows)

    def export_xlsx(self, session_id: int, path: Path) -> None:
        from openpyxl import Workbook

        header, rows = self.wide_rows(session_id)
        wb = Workbook()
        ws = wb.active
        ws.title = f"Sessao {session_id}"
        ws.append(header)
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "B2"
        wb.save(str(path))

    def close(self) -> None:
        self.con.close()
