"""DTC report export: HTML (also used for PDF) and CSV. Everything is escaped."""

from __future__ import annotations

import csv
import html
from pathlib import Path

from nirodash import __version__
from nirodash.i18n import tr
from nirodash.obd.diagnostics import DiagReport, EcuInfo
from nirodash.obd.dtc import DESC_GENERIC, DESC_MANUFACTURER, Dtc, describe
from nirodash.ui import fmt


def mask_vin(vin: str | None) -> str:
    if not vin:
        return "—"
    return vin[:11] + "•" * max(0, len(vin) - 11)


def description(d: Dtc) -> str:
    title, kind = describe(d.code)
    if kind == DESC_GENERIC:
        return title or ""
    if kind == DESC_MANUFACTURER:
        return tr("dtc.manufacturer")
    return tr("dtc.generic_unknown")


def flags_text(d: Dtc) -> str:
    if d.status is None:
        return tr(f"dtc.src.{d.source}")
    return ", ".join(tr(f"dtc.flag.{f}") for f in d.flags()) or tr("dtc.flag.none")


def ecu_name(e: EcuInfo) -> str:
    return e.name if tr.lang == "pt_PT" else e.name_en


def result_text(res) -> str:
    """Per-ECU DTC read outcome in plain words."""
    if res is None:
        return "—"
    if res.error:
        if res.nrc == 0x11:
            return tr("diag.not_readable")
        if res.error == "no response":
            return tr("diag.no_response")
        return res.error
    return tr("rep.n_codes", n=len(res.dtcs))


def rows(rep: DiagReport) -> list[dict[str, str]]:
    names = {e.rx: ecu_name(e) for e in rep.ecus}
    out = []
    for d in rep.all_dtcs():
        out.append({
            "ecu": d.ecu, "ecu_name": names.get(d.ecu, d.ecu), "code": d.full_code, "ftb": d.ftb_name,
            "description": description(d), "status": flags_text(d),
            "status_byte": "" if d.status is None else f"0x{d.status:02X}", "source": d.source,
        })
    return out


def write_csv(rep: DiagReport, path: Path, hide_vin: bool = True) -> None:
    with Path(path).open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow([tr("rep.date"), rep.created.strftime("%Y-%m-%d %H:%M")])
        w.writerow(["VIN", mask_vin(rep.vin) if hide_vin else (rep.vin or "")])
        w.writerow([tr("rep.odometer"), fmt.num(rep.odometer_km, 0)])
        w.writerow([])
        cols = ["ecu", "ecu_name", "code", "ftb", "description", "status", "status_byte", "source"]
        w.writerow([tr(f"rep.col.{c}") for c in cols])
        for r in rows(rep):
            w.writerow([r[c] for c in cols])
        w.writerow([])
        w.writerow([tr("rep.ecus")])
        w.writerow([tr("rep.col.ecu"), tr("rep.col.ecu_name"), tr("rep.col.part"), tr("rep.col.sw"),
                    tr("rep.col.hw"), tr("rep.col.result")])
        for e in rep.ecus:
            res = rep.uds.get(e.tx)
            w.writerow([e.tx, ecu_name(e), e.ident.get("part_number", ""), e.ident.get("software", ""),
                        e.ident.get("hardware", ""), result_text(res)])


def build_html(rep: DiagReport, hide_vin: bool = True) -> str:
    e = html.escape
    total = len(rep.all_dtcs())
    vin = mask_vin(rep.vin) if hide_vin else (rep.vin or "—")
    css = """
body{font-family:'Segoe UI',Arial,sans-serif;color:#151922;margin:24px;font-size:10pt}
h1{font-size:18pt;margin:0 0 4px} h2{font-size:12pt;margin:18px 0 6px;border-bottom:1px solid #ccc;padding-bottom:3px}
table{border-collapse:collapse;width:100%} th,td{text-align:left;padding:4px 6px;border-bottom:1px solid #e3e7ed;vertical-align:top}
th{background:#eef1f5;font-size:9pt} .meta td{border:none;padding:1px 8px 1px 0} .ok{color:#1f9d5c;font-weight:600}
.warn{color:#b97800;font-weight:600} .muted{color:#5d6677;font-size:8.5pt} code{font-family:Consolas,monospace}
"""
    out = [f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{e(tr('rep.title'))}</title>"
           f"<style>{css}</style></head><body>",
           f"<h1>{e(tr('rep.title'))}</h1>",
           f"<p class='muted'>{e(tr('rep.readonly_note'))}</p>",
           "<table class='meta'>",
           f"<tr><td>{e(tr('rep.date'))}</td><td><b>{e(rep.created.strftime('%Y-%m-%d %H:%M'))}</b></td></tr>",
           f"<tr><td>VIN</td><td><b>{e(vin)}</b></td></tr>",
           f"<tr><td>{e(tr('rep.odometer'))}</td><td><b>{e(fmt.num(rep.odometer_km, 0))} km</b></td></tr>",
           f"<tr><td>{e(tr('rep.scan'))}</td><td>{e(tr('rep.scan.' + (rep.scan_mode or 'quick')))} · "
           f"{len(rep.ecus)} {e(tr('rep.ecus_found'))}</td></tr></table>"]
    cls = "ok" if total == 0 else "warn"
    out.append(f"<h2>{e(tr('rep.summary'))}</h2><p class='{cls}'>"
               f"{e(tr('rep.none') if total == 0 else tr('rep.count', n=total))}</p>")
    if total:
        out.append(f"<h2>{e(tr('rep.codes'))}</h2><table><tr>" + "".join(
            f"<th>{e(tr('rep.col.' + c))}</th>" for c in ("ecu_name", "code", "ftb", "description", "status"))
            + "</tr>")
        for r in rows(rep):
            out.append(f"<tr><td>{e(r['ecu_name'])} <span class='muted'>({e(r['ecu'])})</span></td>"
                       f"<td><code>{e(r['code'])}</code></td><td>{e(r['ftb'])}</td>"
                       f"<td>{e(r['description'])}</td><td>{e(r['status'])}</td></tr>")
        out.append("</table>")
    out.append(f"<h2>{e(tr('rep.obd'))}</h2><p>"
               f"{e(tr('rep.obd_line', s=len(rep.obd.stored), p=len(rep.obd.pending), m=len(rep.obd.permanent)))}"
               f" <span class='muted'>({e(', '.join(rep.obd.responders) or '—')})</span></p>")
    if rep.obd.freeze_frame_dtc:
        out.append(f"<p>{e(tr('rep.freeze', code=rep.obd.freeze_frame_dtc))}</p><table>" + "".join(
            f"<tr><td>{e(k)}</td><td><code>{e(v)}</code></td></tr>" for k, v in rep.obd.freeze_frame.items())
            + "</table>")
    out.append(f"<h2>{e(tr('rep.ecus'))}</h2><table><tr>" + "".join(
        f"<th>{e(tr('rep.col.' + c))}</th>" for c in ("ecu", "ecu_name", "part", "sw", "hw", "result")) + "</tr>")
    for ecu in rep.ecus:
        res = rep.uds.get(ecu.tx)
        result = result_text(res)
        out.append(f"<tr><td><code>{e(ecu.tx)}</code></td><td>{e(ecu_name(ecu))}</td>"
                   f"<td>{e(ecu.ident.get('part_number', ''))}</td><td>{e(ecu.ident.get('software', ''))}</td>"
                   f"<td>{e(ecu.ident.get('hardware', ''))}</td>"
                   f"<td>{e(result)}</td></tr>")
    out.append("</table>")
    out.append(f"<p class='muted'>{e(tr('rep.footer', version=__version__))}</p></body></html>")
    return "".join(out)


def write_html(rep: DiagReport, path: Path, hide_vin: bool = True) -> None:
    Path(path).write_text(build_html(rep, hide_vin), encoding="utf-8")
