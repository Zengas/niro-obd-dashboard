"""Diagnostics tab: ECU discovery, fault codes per ECU (UDS) + OBD, freeze frame, report export."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QMarginsF, Qt
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QProgressBar,
    QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from nirodash.export.report import build_html, description, ecu_name, flags_text, result_text, write_csv, write_html
from nirodash.i18n import tr
from nirodash.obd.diagnostics import DiagReport
from nirodash.ui.widgets import Card, pill, set_status, styled, equalize_columns


def _table(cols: int) -> QTableWidget:
    t = QTableWidget(0, cols)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.verticalHeader().setVisible(False)
    t.setAlternatingRowColors(False)
    t.setWordWrap(True)
    t.horizontalHeader().setStretchLastSection(True)
    t.setShowGrid(False)
    return t


class DiagnosticsPage(QWidget):
    def __init__(self, backend, settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("page")
        self.backend, self.settings = backend, settings
        self.report: DiagReport | None = None
        self._connected = False
        self._running = False

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("page")
        scroll.setWidget(inner)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)
        g = QGridLayout(inner)
        g.setContentsMargins(32, 22, 32, 24)
        g.setSpacing(18)
        for c in range(6):
            g.setColumnStretch(c, 1)

        # --- scan card
        self.scan = Card()
        self.lbl_intro = styled(QLabel(), "muted")
        self.lbl_intro.setWordWrap(True)
        self.scan.body.addWidget(self.lbl_intro)
        row = QHBoxLayout()
        self.btn_quick = styled(QPushButton(), "primary")
        self.btn_full = QPushButton()
        self.btn_cancel = QPushButton()
        row.addWidget(self.btn_quick)
        row.addWidget(self.btn_full)
        row.addWidget(self.btn_cancel)
        row.addStretch(1)
        self.pill_summary = pill("")
        row.addWidget(self.pill_summary)
        self.scan.body.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.lbl_phase = styled(QLabel(""), "muted")
        self.scan.body.addWidget(self.progress)
        self.scan.body.addWidget(self.lbl_phase)
        g.addWidget(self.scan, 0, 0, 1, 6)

        # --- DTC card
        self.codes = Card()
        self.lbl_empty = styled(QLabel(""), "muted")
        self.lbl_empty.setWordWrap(True)
        self.codes.body.addWidget(self.lbl_empty)
        self.tbl_dtc = _table(5)
        self.tbl_dtc.setMinimumHeight(180)
        self.codes.body.addWidget(self.tbl_dtc)
        g.addWidget(self.codes, 1, 0, 1, 6)

        # --- ECU card
        self.ecus = Card()
        self.tbl_ecu = _table(6)
        self.tbl_ecu.setMinimumHeight(260)
        self.ecus.body.addWidget(self.tbl_ecu)
        g.addWidget(self.ecus, 2, 0, 1, 4)

        # --- OBD + export card
        side = QVBoxLayout()
        self.obd = Card()
        self.lbl_obd = QLabel("")
        self.lbl_obd.setWordWrap(True)
        self.obd.body.addWidget(self.lbl_obd)
        side.setSpacing(18)
        side.addWidget(self.obd)
        self.export = Card()
        self.chk_hide_vin = QCheckBox()
        self.chk_hide_vin.setChecked(True)
        self.export.body.addWidget(self.chk_hide_vin)
        er = QHBoxLayout()
        self.btn_pdf, self.btn_html, self.btn_csv = QPushButton("PDF"), QPushButton("HTML"), QPushButton("CSV")
        for b in (self.btn_pdf, self.btn_html, self.btn_csv):
            er.addWidget(b)
        self.export.body.addLayout(er)
        self.lbl_saved = styled(QLabel(""), "muted")
        self.lbl_saved.setWordWrap(True)
        self.lbl_saved.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.export.body.addWidget(self.lbl_saved)
        self.export.body.addStretch(1)
        side.addWidget(self.export, 1)          # last card stretches: column ends level with the modules table
        g.addLayout(side, 2, 4, 1, 2)
        equalize_columns(g)
        g.setRowStretch(3, 1)

        self.btn_quick.clicked.connect(lambda: backend.run_diagnostics(False))
        self.btn_full.clicked.connect(lambda: backend.run_diagnostics(True))
        self.btn_cancel.clicked.connect(backend.cancel_diagnostics)
        self.btn_pdf.clicked.connect(lambda: self._export("pdf"))
        self.btn_html.clicked.connect(lambda: self._export("html"))
        self.btn_csv.clicked.connect(lambda: self._export("csv"))
        backend.diag_progress.connect(self._on_progress)
        backend.diag_report.connect(self.show_report)
        backend.diag_running.connect(self._on_running)
        backend.state_changed.connect(self._on_conn)
        self.retranslate()

    # ------------------------------------------------------------ i18n
    def retranslate(self) -> None:
        self.scan.set_title(tr("diag.scan_title"))
        self.lbl_intro.setText(tr("diag.intro"))
        self.btn_quick.setText(tr("diag.quick"))
        self.btn_full.setText(tr("diag.full"))
        self.btn_full.setToolTip(tr("diag.full_tip"))
        self.btn_cancel.setText(tr("diag.cancel"))
        self.codes.set_title(tr("diag.codes"))
        self.tbl_dtc.setHorizontalHeaderLabels([tr(f"rep.col.{c}") for c in
                                                ("ecu_name", "code", "ftb", "description", "status")])
        self.ecus.set_title(tr("diag.ecus"))
        self.tbl_ecu.setHorizontalHeaderLabels([tr(f"rep.col.{c}") for c in ("ecu", "ecu_name", "part", "sw", "hw", "result")])
        self.obd.set_title(tr("diag.obd"))
        self.export.set_title(tr("diag.export"))
        self.chk_hide_vin.setText(tr("diag.hide_vin"))
        if self.report:
            self.show_report(self.report)
        else:
            self.lbl_empty.setText(tr("diag.not_run"))
            self.lbl_obd.setText("—")
        self._update_buttons()

    # ------------------------------------------------------------ state
    def _on_conn(self, state: str) -> None:
        self._connected = state == "connected"
        self._update_buttons()

    def _on_running(self, running: bool) -> None:
        self._running = running
        if running:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, 1)
            self.progress.setValue(1 if self.report else 0)
            self.lbl_phase.setText("")
        self._update_buttons()

    def _update_buttons(self) -> None:
        self.btn_quick.setEnabled(self._connected and not self._running)
        self.btn_full.setEnabled(self._connected and not self._running)
        self.btn_cancel.setVisible(self._running)
        for b in (self.btn_pdf, self.btn_html, self.btn_csv):
            b.setEnabled(self.report is not None)

    def _on_progress(self, done: int, total: int, msg: str) -> None:
        phase, _, addr = msg.partition("|")
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(done)
        self.lbl_phase.setText(tr(f"diag.phase.{phase}", addr=addr, done=done, total=total))

    # ------------------------------------------------------------ results
    def show_report(self, rep: DiagReport) -> None:
        self.report = rep
        dtcs = rep.all_dtcs()
        self.pill_summary.setText(tr("diag.summary", ecus=len(rep.ecus), n=len(dtcs)))
        set_status(self.pill_summary, "ok" if not dtcs else "warn")
        names = {e.rx: ecu_name(e) for e in rep.ecus}
        self.tbl_dtc.setRowCount(len(dtcs))
        for i, d in enumerate(dtcs):
            vals = [f"{names.get(d.ecu, d.ecu)} ({d.ecu})", d.full_code, d.ftb_name, description(d), flags_text(d)]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if c == 1:
                    item.setToolTip(tr("diag.status_byte", sb="—" if d.status is None else f"0x{d.status:02X}"))
                self.tbl_dtc.setItem(i, c, item)
        self.tbl_dtc.setVisible(bool(dtcs))
        self.lbl_empty.setText(tr("diag.no_codes", ecus=len(rep.ecus)) if not dtcs else "")
        self.lbl_empty.setVisible(not dtcs)
        hdr = self.tbl_dtc.horizontalHeader()
        for c in range(4):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_dtc.resizeRowsToContents()

        self.tbl_ecu.setRowCount(len(rep.ecus))
        for i, e in enumerate(rep.ecus):
            res = rep.uds.get(e.tx)
            result = result_text(res)
            for c, v in enumerate([e.tx, ecu_name(e), e.ident.get("part_number", ""), e.ident.get("software", ""),
                                   e.ident.get("hardware", ""), result]):
                self.tbl_ecu.setItem(i, c, QTableWidgetItem(v))
        eh = self.tbl_ecu.horizontalHeader()
        eh.setStretchLastSection(False)
        for c in range(6):
            eh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        eh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)   # module name absorbs the width; result stays visible
        for i, e in enumerate(rep.ecus):
            self.tbl_ecu.item(i, 1).setToolTip(ecu_name(e))

        o = rep.obd
        lines = [tr("rep.obd_line", s=len(o.stored), p=len(o.pending), m=len(o.permanent)),
                 tr("diag.obd_responders", r=", ".join(o.responders) or "—")]
        lines.append(tr("rep.freeze", code=o.freeze_frame_dtc) if o.freeze_frame_dtc else tr("diag.no_freeze"))
        self.lbl_obd.setText("\n".join(lines))
        self._update_buttons()

    # ------------------------------------------------------------ export
    def _export(self, kind: str) -> None:
        if not self.report:
            return
        folder = self.settings.documents_dir / "reports"
        folder.mkdir(parents=True, exist_ok=True)
        default = folder / f"nirodash-dtc-{datetime.now():%Y%m%d-%H%M}.{kind}"
        path, _ = QFileDialog.getSaveFileName(self, tr("diag.export"), str(default), f"{kind.upper()} (*.{kind})")
        if not path:
            return
        hide = self.chk_hide_vin.isChecked()
        if kind == "csv":
            write_csv(self.report, Path(path), hide)
        elif kind == "html":
            write_html(self.report, Path(path), hide)
        else:
            export_pdf(build_html(self.report, hide), Path(path))
        self.lbl_saved.setText(tr("diag.saved", path=path))
        try:
            os.startfile(path)  # noqa: S606 - open the exported file locally
        except OSError:
            pass


def export_pdf(html_text: str, path: Path) -> None:
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait,
                                     QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter))
    writer.setResolution(120)
    doc = QTextDocument()
    doc.setHtml(html_text)
    doc.setPageSize(writer.pageLayout().paintRectPixels(writer.resolution()).size().toSizeF())
    doc.print_(writer)
