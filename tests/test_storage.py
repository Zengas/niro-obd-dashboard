"""SQLite session logging and history export."""

from __future__ import annotations

import time

from nirodash.storage.db import HistoryStore, SessionLogger


def test_logger_store_export_delete(tmp_path):
    db = tmp_path / "n.db"
    lg = SessionLogger(db, flush_s=0, min_interval_s=0)
    sid = lg.start("sim")
    for k in range(5):
        lg.log({"hv_voltage": 399.0 + k, "hv_current": -1.0 * k, "odometer_km": 14188 + k, "ac_charging": "on"},
               {"hv_power_kw": -0.4 * k, "cell_delta_mv": 20}, {"hv_voltage", "hv_current", "odometer_km"})
        time.sleep(0.01)
    lg.end()
    st = HistoryStore(db)
    s = st.sessions()[0]
    assert s.id == sid and s.ended and s.km == 4 and s.samples >= 15
    assert "hv_voltage" in st.keys(sid) and "ac_charging" not in st.keys(sid)       # strings are not logged
    assert [v for _, v in st.series(sid, "hv_voltage")] == [399.0, 400.0, 401.0, 402.0, 403.0]
    st.export_csv(sid, tmp_path / "s.csv")
    assert "hv_voltage" in (tmp_path / "s.csv").read_text(encoding="utf-8-sig").splitlines()[0]
    st.export_xlsx(sid, tmp_path / "s.xlsx")
    from openpyxl import load_workbook

    ws = load_workbook(tmp_path / "s.xlsx").active
    assert ws["A1"].value == "time" and ws.max_row >= 2
    st.delete(sid)
    assert st.sessions() == [] and st.keys(sid) == []
    st.close()
    lg.close()


def test_logger_rate_limit(tmp_path):
    lg = SessionLogger(tmp_path / "n.db", flush_s=0, min_interval_s=10)
    sid = lg.start("sim")
    for _ in range(20):
        lg.log({"hv_voltage": 399.0}, {}, {"hv_voltage"})
    lg.end()
    assert len(HistoryStore(tmp_path / "n.db").series(sid, "hv_voltage")) == 1
