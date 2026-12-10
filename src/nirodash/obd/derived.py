"""Values derived from decoded signals (computed, never read from the car)."""

from __future__ import annotations


PACK_KWH_NOMINAL = 64.8   # Kia spec, 2nd-gen Niro EV


def derive(values: dict, arrays: dict) -> dict:
    out: dict[str, float | int | None] = {}
    v, i = values.get("hv_voltage"), values.get("hv_current")
    if isinstance(v, (int, float)) and isinstance(i, (int, float)):
        out["hv_power_kw"] = round(v * i / 1000.0, 2)       # + discharge, - charge
    cells = arrays.get("cell_v") or {}
    if cells:
        vals = list(cells.values())
        hi, lo = max(vals), min(vals)
        out["cell_count"] = len(vals)
        out["cell_avg"] = round(sum(vals) / len(vals), 3)
        out["cell_delta_mv"] = round((hi - lo) * 1000)
        out["cell_sum_v"] = round(sum(vals), 1)
        out["cell_max_idx"] = max(cells, key=cells.get) + 1
        out["cell_min_idx"] = min(cells, key=cells.get) + 1
    temps = arrays.get("module_t") or {}
    if temps:
        out["module_t_max"] = max(temps.values())
        out["module_t_min"] = min(temps.values())
        out["module_t_count"] = len(temps)
    chg, dchg = values.get("cum_charge_kwh"), values.get("cum_discharge_kwh")
    odo = values.get("odometer_km")
    if isinstance(dchg, (int, float)) and isinstance(odo, (int, float)) and odo > 100:
        out["lifetime_kwh_100km"] = round(dchg / odo * 100, 1)
    if isinstance(chg, (int, float)) and isinstance(dchg, (int, float)) and chg > 0:
        out["lifetime_efficiency_pct"] = round(dchg / chg * 100, 1)
    if isinstance(chg, (int, float)) and chg > 0:
        # Energy-based battery cycles: lifetime energy into the pack (plug + regen) / nominal 64.8 kWh.
        out["equivalent_full_cycles"] = round(chg / PACK_KWH_NOMINAL, 1)
    ac, dc = values.get("ac_charge_count"), values.get("dc_charge_count")
    if isinstance(ac, (int, float)) and isinstance(dc, (int, float)):
        out["charge_count_total"] = int(ac + dc)
    return out
