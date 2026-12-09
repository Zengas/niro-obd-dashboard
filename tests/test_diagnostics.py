"""DTC decoding, descriptions and the diagnostics flow (simulator + real captures)."""

from __future__ import annotations

from pathlib import Path

import pytest

from nirodash.elm.session import Elm327Session
from nirodash.obd.diagnostics import Diagnostics, full_scan_addresses, known_ecus
from nirodash.obd.dtc import (
    DESC_GENERIC, DESC_MANUFACTURER, DESC_UNKNOWN, Dtc, describe, is_manufacturer_range, obd_code,
    parse_obd_dtcs, parse_uds_19_01, parse_uds_19_02,
)
from nirodash.safety.guard import SafeCommandGuard
from nirodash.transport.mock import replay_transport, simulator_transport

FIX = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("a,b,code", [(0x0A, 0x7F, "P0A7F"), (0x01, 0x33, "P0133"), (0x41, 0x23, "C0123"),
                                      (0x82, 0x34, "B0234"), (0xC1, 0x00, "U0100"), (0x1A, 0xBC, "P1ABC"),
                                      (0xD2, 0x93, "U1293"), (0x3F, 0xFF, "P3FFF")])
def test_obd_code_encoding(a, b, code):
    assert obd_code(a, b) == code


def test_manufacturer_ranges():
    for c in ("P1234", "P3000", "P3399", "B1234", "B2000", "C1000", "C2FFF", "U1000", "U2100"):
        assert is_manufacturer_range(c), c
    for c in ("P0A7F", "P2000", "P3400", "B0001", "B3000", "C0035", "C3000", "U0100", "U3000"):
        assert not is_manufacturer_range(c), c


def test_describe_never_invents():
    assert describe("P0A7F") == ("Hybrid/EV Battery Pack Deterioration", DESC_GENERIC)
    assert describe("U0100")[1] == DESC_GENERIC
    assert describe("P1A23") == (None, DESC_MANUFACTURER)
    assert describe("B1F00") == (None, DESC_MANUFACTURER)
    title, kind = describe("P0FFF")
    assert kind in (DESC_GENERIC, DESC_UNKNOWN)
    if kind == DESC_UNKNOWN:
        assert title is None


def test_generic_table_size_and_license_header():
    from importlib import resources

    text = resources.files("nirodash.data").joinpath("dtc_generic.csv").read_text(encoding="utf-8")
    assert "CC0" in text.splitlines()[1] and "OBDex" in text.splitlines()[0]
    assert sum(1 for line in text.splitlines() if line[:1] in "PBCU") > 9000


def test_parse_obd_mode03():
    assert parse_obd_dtcs(bytes([0x00]), "03", "7EC") == []          # real car: "43 00"
    d = parse_obd_dtcs(bytes([0x02, 0x0A, 0x7F, 0xC1, 0x00]), "03", "7EC")
    assert [x.code for x in d] == ["P0A7F", "U0100"] and d[0].active


def test_parse_uds_19_02_and_status_bits():
    r = parse_uds_19_02(bytes([0xFF, 0x0A, 0xA6, 0x00, 0x09, 0xD2, 0x93, 0x87, 0x24]), "7EC")
    assert r.availability_mask == 0xFF and len(r.dtcs) == 2
    d0, d1 = r.dtcs
    assert d0.full_code == "P0AA6-00" and d0.flags() == ["test_failed", "confirmed"] and d0.active
    assert d1.full_code == "U1293-87" and d1.ftb_name == "missing message"
    assert d1.flags() == ["pending", "failed_since_clear"] and not d1.active
    assert parse_uds_19_02(bytes([0xFF]), "7EC").dtcs == []
    assert parse_uds_19_02(bytes([0xFF, 1, 2, 3]), "7EC").error
    assert parse_uds_19_01(bytes([0xFF, 0x01, 0x00, 0x03])) == 3
    assert Dtc("P0A7F", ftb=0x5A).ftb_name == "FTB 0x5A"


def test_every_diagnostic_request_passes_the_guard():
    """Discovery/identification/DTC requests must all be on the allow-list for every scanned address."""
    for tx in full_scan_addresses() + [e.tx for e in known_ecus()]:
        g = SafeCommandGuard()
        g.authorize(f"ATSH{tx}")
        for req in ("22F187", "22F189", "22F191", "22F197", "1902FF", "1901FF"):
            g.authorize(req)
    g = SafeCommandGuard()
    for req in ("03", "07", "0A", "020200", "020000", "020500"):
        g.authorize(req)


def test_full_scan_excludes_functional_and_response_ids():
    addrs = full_scan_addresses()
    assert "7DF" not in addrs and "7EC" not in addrs and "7A8" not in addrs
    assert "7E4" in addrs and "700" in addrs and "7F7" in addrs


async def test_quick_scan_simulator_with_demo_dtcs():
    t, car = simulator_transport("ready", latency=0.001)
    car.uds_dtcs = {"7E4": [(0x0A, 0xA6, 0x00, 0x09)], "7A0": [(0xB1, 0x60, 0x01, 0x08)]}
    car.obd_dtcs = {"03": [(0x0A, 0xA6)]}
    s = Elm327Session(t)
    await s.connect()
    progress = []
    rep = await Diagnostics(s, lambda d, n, m: progress.append(m)).full_report(False, "SIMVIN", 14188)
    present = {e.tx for e in rep.ecus}
    assert {"7E4", "7E2", "7E3", "744", "7C6", "7A0", "7B3", "7D1", "7D4", "770", "7E5"} <= present
    assert "7D2" not in present                       # not in captures -> silent in the simulator
    bms = next(e for e in rep.ecus if e.tx == "7E4")
    assert bms.ident["part_number"].startswith("375")
    assert rep.uds["7E4"].dtcs[0].full_code == "P0AA6-00"
    assert rep.uds["7A0"].dtcs[0].code == "B3160"
    assert [d.code for d in rep.obd.stored] == ["P0AA6"]
    assert len(rep.all_dtcs()) == 3 and progress
    await s.close()


async def test_real_car_obd_dtcs_empty_from_capture():
    s = Elm327Session(replay_transport(FIX / "sg2_on_20261209.jsonl"))
    await s.connect()
    obd = await Diagnostics(s).read_obd()
    assert obd.stored == [] and obd.pending == [] and obd.permanent == []
    assert {"7EC", "7EA"} <= set(obd.responders)
    await s.close()


async def test_report_exports(tmp_path, qapp_or_none=None):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from nirodash.export.report import build_html, mask_vin, write_csv, write_html
    from nirodash.i18n import tr

    app = QApplication.instance() or QApplication([])
    t, car = simulator_transport("ready", latency=0.001)
    car.uds_dtcs = {"7E4": [(0x0A, 0xA6, 0x00, 0x09)], "7A0": [(0xB1, 0x60, 0x01, 0x08)]}
    s = Elm327Session(t)
    await s.connect()
    rep = await Diagnostics(s).full_report(False, "KNATEST0000123456", 14188)
    await s.close()
    for lang in ("pt_PT", "en"):
        tr.set_language(lang)
        html_text = build_html(rep, hide_vin=True)
        assert "P0AA6-00" in html_text and "B3160-01" in html_text
        assert "123456" not in html_text and mask_vin(rep.vin) in html_text
        assert "Hybrid/EV Battery Voltage System Isolation Fault" in html_text
        assert tr("dtc.manufacturer") in html_text or "B3160" in html_text
    tr.set_language("pt_PT")
    write_html(rep, tmp_path / "r.html")
    write_csv(rep, tmp_path / "r.csv")
    csv_text = (tmp_path / "r.csv").read_text(encoding="utf-8-sig")
    assert "P0AA6-00" in csv_text and "123456" not in csv_text
    write_csv(rep, tmp_path / "full.csv", hide_vin=False)
    assert "KNATEST0000123456" in (tmp_path / "full.csv").read_text(encoding="utf-8-sig")
    from nirodash.ui.pages.diagnostics import export_pdf

    export_pdf(build_html(rep), tmp_path / "r.pdf")
    assert (tmp_path / "r.pdf").read_bytes()[:4] == b"%PDF"


def test_html_report_escapes_untrusted_text():
    from nirodash.export.report import build_html
    from nirodash.obd.diagnostics import DiagReport, EcuInfo

    rep = DiagReport(vin="<script>x</script>", ecus=[EcuInfo(tx="7E4", name="<b>x</b>", name_en="<b>x</b>",
                                                               present=True, ident={"part_number": "<img src=x>"})])
    out = build_html(rep, hide_vin=False)
    assert "<script>" not in out and "<img" not in out and "&lt;img" in out


async def test_dtc_mask_fallback_on_request_out_of_range():
    t, car = simulator_transport("ready", latency=0.001)
    car.reject_mask_ff = {"7D1"}
    car.uds_dtcs = {"7D1": [(0xC1, 0x00, 0x87, 0x08)]}
    s = Elm327Session(t)
    await s.connect()
    from nirodash.obd.diagnostics import EcuInfo

    res = await Diagnostics(s).read_uds_dtcs([EcuInfo(tx="7D1", name="x")])
    assert res["7D1"].mask == "09" and res["7D1"].dtcs[0].code == "U0100"
    await s.close()


async def test_real_full_scan_replay_finds_c183f():
    """Replays the user's real diagnostic session: the quick list now includes 733 and finds its code."""
    s = Elm327Session(replay_transport(FIX / "sg2_diag_fullscan_20261209.jsonl"))
    await s.connect()
    rep = await Diagnostics(s).full_report(False, None, None)
    await s.close()
    found = {e.tx for e in rep.ecus}
    assert len(found) >= 25 and {"733", "744", "7E4", "780"} <= found
    assert [d.full_code for d in rep.uds["733"].dtcs] == ["C183F-00"]
    d733 = rep.uds["733"].dtcs[0]
    assert d733.flags() == ["confirmed"] and not d733.failing_now and d733.active   # stored, not failing now
    assert describe("C183F") == (None, DESC_MANUFACTURER)
    names = {e.tx: e.name for e in rep.ecus}
    assert names["744"].startswith("VCMS")
    assert rep.odometer_km is None or rep.odometer_km > 14000
    assert rep.uds["7D2"].nrc == 0x11            # airbag ECU: 0x19 not supported in default session
