"""UI smoke tests (offscreen) + i18n key parity."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from nirodash.i18n import Translator, load_catalog


def test_i18n_key_parity():
    pt, en = load_catalog("pt_PT"), load_catalog("en")
    assert set(pt) == set(en), set(pt) ^ set(en)
    assert all(v.strip() for v in pt.values()) and all(v.strip() for v in en.values())


def test_every_literal_key_used_in_code_exists():
    import re
    from pathlib import Path

    pt, en = load_catalog("pt_PT"), load_catalog("en")
    src = Path(__file__).resolve().parents[1] / "src" / "nirodash"
    used = set()
    for p in src.rglob("*.py"):
        used |= set(re.findall(r"""\btr\(\s*["']([a-z0-9_.]+)["']""", p.read_text(encoding="utf-8")))
    # keys built dynamically from known lists
    from nirodash.ui.main_window import NAV
    from nirodash.ui.pages.connection import SIM_STATES

    used |= {f"nav.{k}" for k, _ in NAV} | {f"conn.sim.{s}" for s in SIM_STATES}
    used |= {f"carstate.{s}" for s in ("unknown", "asleep", "off", "ready", "charging")}
    used |= {f"carstate.{s}.hint" for s in ("unknown", "asleep", "off", "ready", "charging")}
    from nirodash.obd.dtc import STATUS_BITS

    used |= {f"dtc.flag.{n}" for _b, n in STATUS_BITS} | {f"dtc.src.{s}" for s in ("uds", "obd03", "obd07", "obd0A")}
    used |= {f"diag.phase.{p}" for p in ("discover", "identify", "dtc", "obd")}
    used |= {f"rep.scan.{m}" for m in ("quick", "full")}
    used |= {f"rep.col.{c}" for c in ("ecu", "ecu_name", "code", "ftb", "description", "status", "status_byte", "source", "part", "sw", "result")}
    used = {k for k in used if not k.endswith(".")}   # prefixes such as tr("rep.col." + c)
    missing = sorted(k for k in used if k not in pt or k not in en)
    assert not missing, missing


def test_number_formatting_pt_and_en():
    from nirodash.i18n import tr
    from nirodash.ui import fmt

    tr.set_language("pt_PT")
    assert fmt.num(399.2, 1) == "399,2"
    assert fmt.num(14188, 0) == "14 188"
    assert fmt.num(-7.2, 1, signed=True) == "−7,2"
    assert fmt.num(0.0, 1, signed=True) == "0,0" and fmt.num(-0.04, 1, signed=True) == "0,0"
    assert fmt.num(None) == "—"
    tr.set_language("en")
    assert fmt.num(14188, 0) == "14,188" and fmt.num(2.5, 1, signed=True) == "+2.5"
    tr.set_language("pt_PT")


def test_translator_fallback_and_format():
    t = Translator("pt_PT")
    assert t("nav.battery") == "Bateria"
    t.set_language("en")
    assert t("placeholder.body", milestone="M3").endswith("(M3).")
    assert t("does.not.exist") == "does.not.exist"


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("nirodash.config.app_data_dir", lambda: tmp_path)
    from nirodash.config import Settings
    from nirodash.ui.main_window import MainWindow
    from nirodash.worker import Backend

    settings = Settings(data_dir=str(tmp_path / "docs"))
    backend = Backend()
    win = MainWindow(backend, settings)
    qtbot.addWidget(win)
    win.resize(1600, 1000)
    win.show()
    yield win, backend
    backend.shutdown()


def test_connect_simulator_read_vin_and_capture(qtbot, window, tmp_path):
    win, backend = window
    page = win.pages["connection"]
    with qtbot.waitSignal(backend.state_changed, timeout=5000, check_params_cb=lambda s: s == "connected"):
        backend.connect_simulator("ready")
    with qtbot.waitSignal(backend.vin_read, timeout=5000):
        backend.read_vin()
    assert "SIMVIN" in page.kv.values["vin"].text()
    backend.captures_dir = tmp_path
    with qtbot.waitSignal(backend.capture_changed, timeout=3000):
        backend.start_capture()
    with qtbot.waitSignal(backend.voltage_read, timeout=3000):
        backend.read_voltage()
    with qtbot.waitSignal(backend.capture_changed, timeout=3000) as blocker:
        backend.stop_capture()
    path = blocker.args[1]
    assert "ATRV" in open(path, encoding="utf-8").read()
    # Console: forbidden command is blocked and reported, never sent
    with qtbot.waitSignal(backend.console_result, timeout=3000) as blocker:
        backend.console("04")
    assert blocker.args[2]
    win.grab().save(str(tmp_path.parent / "nirodash_connection.png"))


def test_sample_sweep_records_capture(qtbot, window, tmp_path):
    win, backend = window
    with qtbot.waitSignal(backend.state_changed, timeout=5000, check_params_cb=lambda s: s == "connected"):
        backend.connect_simulator("ready")
    backend.captures_dir = tmp_path
    with qtbot.waitSignal(backend.capture_changed, timeout=30000,
                          check_params_cb=lambda rec, _p: not rec) as blocker:
        backend.sample_sweep()
    text = open(blocker.args[1], encoding="utf-8").read()
    assert '"sweep_end"' in text and '"cmd": "220101"' in text and "BLOCKED" not in text


def test_sweep_entries_all_pass_guard():
    from nirodash.obd.sweep import LIVE_REPEAT, SWEEP
    from nirodash.safety.guard import SafeCommandGuard

    for tx, req, *_ in SWEEP + LIVE_REPEAT:
        g = SafeCommandGuard()
        g.authorize(f"ATSH{tx}")
        g.authorize(req)


def test_diagnostics_page_quick_scan(qtbot, window):
    win, backend = window
    with qtbot.waitSignal(backend.state_changed, timeout=5000, check_params_cb=lambda s: s == "connected"):
        backend.connect_simulator("ready")
    page = win.pages["diagnostics"]
    with qtbot.waitSignal(backend.diag_report, timeout=30000) as blocker:
        page.btn_quick.click()
    rep = blocker.args[0]
    assert len(rep.ecus) >= 10 and rep.all_dtcs() == []
    assert page.lbl_empty.isVisible() or page.lbl_empty.text()
    assert page.tbl_ecu.rowCount() == len(rep.ecus)
    qtbot.waitUntil(lambda: page.btn_quick.isEnabled(), timeout=5000)


def test_language_and_theme_switch(qtbot, window):
    win, _ = window
    win.set_language("en")
    assert win.nav.item(2).text() == "Battery"
    win.set_language("pt_PT")
    assert win.nav.item(2).text() == "Bateria"
    win.set_theme("light")
    win.set_theme("dark")
