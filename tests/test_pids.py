"""PID schema validation and decoding of real SG2 captures (tests/fixtures)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from nirodash.elm.isotp import reassemble
from nirodash.elm.parser import parse_response
from nirodash.obd.pids import Request, Signal, decode, load_all, load_ecu_file
from nirodash.safety.guard import SafeCommandGuard

FIX = Path(__file__).parent / "fixtures"
CAP_ON = FIX / "sg2_on_20261209.jsonl"
CAP_AC = FIX / "sg2_charging_ac_20261209.jsonl"


def payloads(path: Path) -> dict[tuple[str, str], list[bytes]]:
    """(tx header, request) -> list of full positive messages, from a capture file."""
    out: dict[tuple[str, str], list[bytes]] = {}
    hdr = "7DF"
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["type"] != "exchange":
            continue
        cmd = rec["cmd"]
        if cmd.startswith("ATSH"):
            hdr = cmd[4:]
        if cmd.startswith("AT"):
            continue
        for items in reassemble(parse_response(rec["resp"]).frames).values():
            for m in items:
                if isinstance(m, bytes) and m[0] != 0x7F:
                    out.setdefault((hdr, cmd), []).append(m)
    return out


@pytest.fixture(scope="module")
def files():
    return load_all()


def dec(files, ecu: str, req_id: str, path: Path, i: int = 0):
    f = files[ecu]
    req = next(r for r in f.requests if r.id == req_id)
    msg = payloads(path)[(f.request_header, req.request_hex)][i]
    return decode(req, msg[1 + len(bytes.fromhex(req.did)):])


# ------------------------------------------------------------------ schema
def test_all_files_load_and_every_signal_has_source(files):
    assert {"BMS", "BCM", "CLU", "CHG"} <= set(files)
    for f in files.values():
        for r in f.requests:
            for s in r.signals:
                assert s.source.strip(), s.key


def test_verified_signals_cite_their_evidence(files):
    """CLAUDE.md rule: verified: true only from the user's car, with the capture/confirmation noted."""
    for f in files.values():
        for r in f.requests:
            for s in r.signals:
                if s.verified:
                    assert ("CAP-" in s.notes or "confirmed" in s.notes or "matches" in s.notes
                            or "Increments" in s.notes or "Sensors" in s.notes), (f.ecu, s.key)


def test_user_confirmed_signals_are_verified(files):
    from nirodash.obd.pids import signal_index

    idx = signal_index(files)
    for key in ("soc_display", "soh", "odometer_km", "tp_fl", "tp_fr", "tp_rl", "tp_rr", "hv_voltage", "cell_v"):
        assert idx[key][2].verified, key
    assert idx["ambient_t"][2].verified                 # dashboard 10 °C vs 9.5 °C, 2026-12-10
    for key in ("inlet_t", "avail_charge_kw", "avail_discharge_kw", "tt_fl"):
        assert not idx[key][2].verified, key


def test_every_defined_request_passes_the_guard(files):
    for f in files.values():
        for r in f.requests:
            g = SafeCommandGuard()
            g.authorize(f"ATSH{f.request_header}")
            g.authorize(r.request_hex)


def test_schema_rejects_bad_files():
    with pytest.raises(Exception):
        load_ecu_file("ecu: X\nname: x\nrequest_header: '7E4'\nresponse_header: '7EC'\nrequests:\n"
                      "  - {id: a, service: '2E', did: '0101', signals: []}\n")   # write service: not a valid enum
    with pytest.raises(Exception):
        Signal(key="k", byte=0, length=2, bit=1, source="x")
    with pytest.raises(Exception):
        Signal(key="k", byte=0, source="x", formula="eval('1')")  # extra fields forbidden


def test_decoder_scale_sign_range_enum_bit():
    req = Request(id="t", service="22", did="0101", signals=[
        Signal(key="s16", byte=0, length=2, signed=True, scale=0.1, source="x"),
        Signal(key="le", byte=2, length=2, endian="little", source="x"),
        Signal(key="rng", byte=4, max=10, source="x"),
        Signal(key="en", byte=5, enum={1: "AC", 2: "DC"}, source="x"),
        Signal(key="b3", byte=6, bit=3, source="x"),
        Signal(key="nul", byte=7, zero_is_null=True, source="x"),
        Signal(key="short", byte=50, source="x"),
    ])
    d = decode(req, bytes.fromhex("FFB8" "3412" "FF" "02" "08" "00"))
    assert d.values["s16"] == -7.2
    assert d.values["le"] == 0x1234
    assert d.values["rng"] is None and "out of range" in d.rejected["rng"]
    assert d.values["en"] == "DC"
    assert d.values["b3"] == 1
    assert d.values["nul"] is None
    assert "short" in d.rejected


# ------------------------------------------------------------- real SG2 data
def test_bms_0101_car_on(files):
    d = dec(files, "BMS", "bms_0101", CAP_ON)
    v = d.values
    assert v["soc_bms"] == 87.0
    assert v["hv_voltage"] == 399.2
    assert v["hv_current"] == 1.0
    assert (v["batt_t_max"], v["batt_t_min"]) == (14, 13)
    assert d.arrays["module_t"] == {i: 14.0 for i in range(5)}
    assert (v["cell_v_max"], v["cell_v_max_no"], v["cell_v_min"], v["cell_v_min_no"]) == (4.16, 85, 4.14, 37)
    assert v["aux_v_bms"] == 13.5
    assert v["cum_charge_ah"] == 7692.8 and v["cum_discharge_ah"] == 7423.3
    assert v["cum_charge_kwh"] == 2900.7 and v["cum_discharge_kwh"] == 2721.8
    assert v["op_time_h"] == pytest.approx(3196.45, abs=0.01)
    assert v["isolation_kohm"] == 2654


def test_bms_0101_charging_sign(files):
    d = dec(files, "BMS", "bms_0101", CAP_AC)
    assert d.values["hv_current"] == -7.2      # negative = charging
    assert d.values["hv_voltage"] == 399.9


def test_bms_op_time_increments(files):
    msgs = payloads(CAP_ON)[("7E4", "220101")]
    req = next(r for r in files["BMS"].requests if r.id == "bms_0101")
    times = [decode(req, m[3:]).values["op_time_h"] for m in msgs]
    assert times == sorted(times) and times[-1] > times[0]


@pytest.mark.parametrize("cap", [CAP_ON, CAP_AC])
def test_96_cells_and_pack_voltage_consistency(files, cap):
    cells: dict[int, float] = {}
    for rid in ("bms_0102", "bms_0103", "bms_0104"):
        cells.update(dec(files, "BMS", rid, cap).arrays["cell_v"])
    assert sorted(cells) == list(range(96))
    pack = dec(files, "BMS", "bms_0101", cap).values["hv_voltage"]
    assert abs(sum(cells.values()) - pack) < 2.5           # within 2.5 V of the measured pack voltage
    v = dec(files, "BMS", "bms_0101", cap).values
    assert max(cells.values()) == v["cell_v_max"] and min(cells.values()) == v["cell_v_min"]


def test_bms_0105(files):
    d = dec(files, "BMS", "bms_0105", CAP_ON)
    assert d.values["soh"] == 100.0
    assert d.values["soc_display"] == 91.5
    assert d.arrays["module_t"] == {5: 14.0, 6: 14.0, 7: 14.0, 8: 14.0, 9: 13.0, 10: 13.0, 11: 13.0,
                                    12: 13.0, 13: 14.0, 14: 14.0, 15: 14.0}


def test_tpms(files):
    v = dec(files, "BCM", "bcm_c00b", CAP_ON).values
    assert (v["tp_fl"], v["tp_fr"], v["tp_rl"], v["tp_rr"]) == pytest.approx((2.39, 2.32, 2.32, 2.39), abs=0.01)
    assert (v["tt_fl"], v["tt_fr"], v["tt_rl"], v["tt_rr"]) == (19, 18, 18, 21)


def test_odometer_and_charger(files):
    assert dec(files, "CLU", "clu_b002", CAP_AC).values["odometer_km"] == 14187
    assert ("7C6", "22B002") not in payloads(CAP_ON)            # cluster asleep in CAP-ON
    assert dec(files, "CHG", "chg_e003", CAP_AC).values["chg_dc_v"] == 399.9
    t = dec(files, "CHG", "chg_e004", CAP_ON).values
    assert (t["dc_inlet_t1"], t["dc_inlet_t2"], t["ac_inlet_t"]) == (20, 20, 19)


def test_fixtures_have_no_vin_serial():
    for p in FIX.glob("*.jsonl"):
        meta = json.loads(p.read_text(encoding="utf-8").splitlines()[0])
        assert meta["vin_masked"] is True


CAP_MOVE = FIX / "sg2_ready_moving_20261209.jsonl"


def test_vcu_speed_and_12v(files):
    idle = dec(files, "VCU", "vcu_e004", CAP_ON).values
    assert idle["vehicle_speed_kmh"] == 0 and idle["aux_v_vcu"] == pytest.approx(13.84, abs=0.01)
    assert dec(files, "VCU", "vcu_e004", CAP_MOVE).values["vehicle_speed_kmh"] == pytest.approx(15.4, abs=0.1)


def test_hvac_temperatures(files):
    v = dec(files, "HVAC", "hvac_0100", CAP_ON).values
    assert (v["cabin_t"], v["ambient_t"], v["hvac_speed_kmh"]) == (22.0, 14.0, 0)
    assert dec(files, "HVAC", "hvac_0100", CAP_AC).values["ambient_t"] == 14.5
    assert dec(files, "HVAC", "hvac_0101", CAP_ON).values["vent_t"] == 21.5


def test_charging_signals_ac_vs_idle(files):
    ac = dec(files, "CHG", "chg_e001", CAP_AC).values
    idle = dec(files, "CHG", "chg_e001", CAP_ON).values
    assert (ac["ac_charging"], idle["ac_charging"]) == ("on", "off")
    assert ac["dc_charging"] == "off" and ac["ac_input_current"] == 16.0 and ac["est_charge_power_w"] == 3150
    assert idle["est_charge_power_w"] is None                                    # raw 0 -> -50 W -> discarded
    e3 = dec(files, "CHG", "chg_e003", CAP_AC).values
    assert (e3["cp_voltage"], e3["cp_duty_pct"], e3["soc_vcms"]) == (5.7, 26.7, 91.5)
    assert round(e3["cp_duty_pct"] * 0.6, 1) == ac["ac_input_current"]            # J1772: 0.6 A per % duty
    assert (e3["ac_charge_count"], e3["dc_charge_count"], e3["ac_charge_hours"], e3["dc_charge_hours"]) == (83, 53, 604, 38)
    e4ac, e4on = dec(files, "CHG", "chg_e004", CAP_AC).values, dec(files, "CHG", "chg_e004", CAP_ON).values
    assert (e4ac["plug_connected"], e4on["plug_connected"]) == ("yes", "no")
    assert e4ac["main_relay"] == e4on["main_relay"] == "on"


CAP_DRIVE2 = FIX / "sg2_drive_7km_ac_20261210.jsonl"
CAP_AC24 = FIX / "sg2_charging_ac24a_wakeup_20261210.jsonl"


def test_second_ac_charger_24a(files):
    e1 = dec(files, "CHG", "chg_e001", CAP_AC24).values
    e3 = dec(files, "CHG", "chg_e003", CAP_AC24).values
    assert e1["ac_charging"] == "on" and e1["ac_input_current"] == 24.1 and e1["est_charge_power_w"] == 4750
    assert e3["cp_duty_pct"] == 40.1 and round(e3["cp_duty_pct"] * 0.6, 1) == 24.1   # J1772
    assert e3["ac_charge_count"] == 84                                            # 83 the day before
    assert dec(files, "CHG", "chg_e004", CAP_AC24).values["plug_connected"] == "yes"


def test_speed_integral_matches_odometer():
    import json as _json

    from nirodash.elm.isotp import reassemble as _re
    from nirodash.elm.parser import parse_response as _pr

    files_ = load_all()
    vreq = next(r for r in files_["VCU"].requests if r.id == "vcu_e004")
    creq = next(r for r in files_["CLU"].requests if r.id == "clu_b002")
    hdr, sp, odo = "7DF", [], []
    for line in CAP_DRIVE2.read_text(encoding="utf-8").splitlines():
        rec = _json.loads(line)
        if rec["type"] != "exchange":
            continue
        if rec["cmd"].startswith("ATSH"):
            hdr = rec["cmd"][4:]
        for items in _re(_pr(rec["resp"]).frames).values():
            for m in items:
                if isinstance(m, bytes) and m[0] == 0x62:
                    if (hdr, rec["cmd"]) == ("7E2", "22E004"):
                        sp.append((rec["t"], decode(vreq, m[3:]).values["vehicle_speed_kmh"]))
                    elif (hdr, rec["cmd"]) == ("7C6", "22B002"):
                        odo.append(decode(creq, m[3:]).values["odometer_km"])
    km = sum(abs(a[1] + b[1]) / 2 * (b[0] - a[0]) / 3600 for a, b in zip(sp, sp[1:]) if b[0] - a[0] <= 5)
    assert odo[-1] - odo[0] == 7 and 6.0 <= km <= 8.0            # 7.26 km integrated, integer odometer
