"""Explorer (advanced, read-only): send any allow-listed request to an ECU, see raw + decoded,
and scan a DID range with UDS 22 to discover data. Everything passes the safety guard."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from nirodash.i18n import tr
from nirodash.obd.diagnostics import known_ecus
from nirodash.obd.pids import decode
from nirodash.safety.guard import SafeCommandGuard
from nirodash.ui.widgets import Card, styled


def hex_dump(data_hex: str) -> str:
    """Byte-indexed dump (index = PID-file 'byte' convention: 0 = first byte after the echo)."""
    b = data_hex.split()
    lines = []
    for i in range(0, len(b), 16):
        lines.append(f"{i:3d}: " + " ".join(b[i:i + 16]))
    return "\n".join(lines)


class ExplorerPage(QWidget):
    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.backend = backend
        self.preview = SafeCommandGuard()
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

        # request card
        self.req_card = Card()
        self.lbl_intro = styled(QLabel(""), "muted")
        self.lbl_intro.setWordWrap(True)
        self.req_card.body.addWidget(self.lbl_intro)
        row = QHBoxLayout()
        self.cmb_ecu = QComboBox()
        self.cmb_ecu.addItem("7DF — OBD (funcional)", "7DF")
        for e in known_ecus():
            self.cmb_ecu.addItem(f"{e.tx} — {e.name}", e.tx)
        self.cmb_ecu.setCurrentIndex(max(0, self.cmb_ecu.findData("7E4")))
        self.txt_req = QLineEdit("220101")
        self.btn_send = styled(QPushButton(), "primary")
        row.addWidget(self.cmb_ecu, 2)
        row.addWidget(self.txt_req, 1)
        row.addWidget(self.btn_send)
        self.req_card.body.addLayout(row)
        self.lbl_guard = styled(QLabel(""), "muted")
        self.req_card.body.addWidget(self.lbl_guard)
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMinimumHeight(260)
        self.req_card.body.addWidget(self.out)
        g.addWidget(self.req_card, 0, 0)

        # scan card
        self.scan_card = Card()
        srow = QHBoxLayout()
        self.lbl_from, self.lbl_to = styled(QLabel(""), "key"), styled(QLabel(""), "key")
        self.txt_from, self.txt_to = QLineEdit("0100"), QLineEdit("011F")
        for w in (self.txt_from, self.txt_to):
            w.setMaxLength(4)
            w.setFixedWidth(90)
        self.btn_scan, self.btn_stop = QPushButton(), QPushButton()
        for w in (self.lbl_from, self.txt_from, self.lbl_to, self.txt_to, self.btn_scan, self.btn_stop):
            srow.addWidget(w)
        srow.addStretch(1)
        self.scan_card.body.addLayout(srow)
        self.lbl_scan_hint = styled(QLabel(""), "muted")
        self.lbl_scan_hint.setWordWrap(True)
        self.scan_card.body.addWidget(self.lbl_scan_hint)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.scan_card.body.addWidget(self.bar)
        self.tbl = QTableWidget(0, 3)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setShowGrid(False)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.setMinimumHeight(260)
        self.scan_card.body.addWidget(self.tbl)
        g.addWidget(self.scan_card, 0, 1)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        g.setRowStretch(1, 1)

        self.btn_send.clicked.connect(self._send)
        self.txt_req.returnPressed.connect(self._send)
        self.txt_req.textChanged.connect(self._preview)
        self.cmb_ecu.currentIndexChanged.connect(self._preview)
        self.btn_scan.clicked.connect(self._scan)
        self.btn_stop.clicked.connect(backend.cancel_explorer_scan)
        self.tbl.cellDoubleClicked.connect(self._pick_row)
        backend.explorer_result.connect(self.on_result)
        backend.explorer_scan_row.connect(self.on_scan_row)
        backend.explorer_scan_running.connect(self._scan_running)
        self._scan_running(False)
        self.retranslate()

    def retranslate(self) -> None:
        self.req_card.set_title(tr("exp.title"))
        self.lbl_intro.setText(tr("exp.intro"))
        self.btn_send.setText(tr("conn.console_send"))
        self.scan_card.set_title(tr("exp.scan"))
        self.lbl_from.setText(tr("exp.from"))
        self.lbl_to.setText(tr("exp.to"))
        self.btn_scan.setText(tr("exp.scan_btn"))
        self.btn_stop.setText(tr("diag.cancel"))
        self.lbl_scan_hint.setText(tr("exp.scan_hint"))
        self.tbl.setHorizontalHeaderLabels([tr("exp.col.did"), tr("exp.col.result"), tr("exp.col.data")])
        self._preview()

    def _preview(self, *_a) -> None:
        tx = self.cmb_ecu.currentData()
        text = self.txt_req.text().strip()
        if not text:
            self.lbl_guard.setText("")
            return
        if tx:
            self.preview.authorize(f"ATSH{tx}")
        reason = self.preview.check(text)
        self.lbl_guard.setText("✓ " + tr("exp.allowed") if reason is None else tr("conn.console_blocked", reason=reason))
        self.btn_send.setEnabled(reason is None)

    def _send(self) -> None:
        self.backend.explorer_request(self.cmb_ecu.currentData(), self.txt_req.text().strip())

    def _decoded(self, tx: str, req: str, data_hex: str) -> list[str]:
        lines = []
        for f in self.backend.pid_files.values():
            if f.request_header != tx:
                continue
            for r in f.requests:
                if r.request_hex == req:
                    d = decode(r, bytes.fromhex(data_hex.replace(" ", "")))
                    for s in r.signals:
                        if s.repeat:
                            arr = d.arrays.get(s.key, {})
                            if arr:
                                lines.append(f"  {s.key}[{min(arr)}..{max(arr)}] = {len(arr)} valores")
                            continue
                        mark = "" if s.verified else "  ○"
                        lines.append(f"  {s.key} = {d.values.get(s.key, '—')} {s.unit}{mark}")
        return lines

    def on_result(self, res: dict) -> None:
        out = [f"> {res['tx']}  {res['req']}"]
        if res.get("error"):
            out.append(f"  {res['error']}")
        for item in res.get("responses", []):
            if item["kind"] == "Positive":
                out.append(f"  {item['rx']}  +  {item['raw']}")
                out.append(tr("exp.payload"))
                out.append(hex_dump(item["data"]))
                dec = self._decoded(res["tx"], res["req"], item["data"])
                if dec:
                    out.append(tr("exp.decoded"))
                    out.extend(dec)
            elif item["kind"] == "Negative":
                out.append(f"  {item['rx']}  −  {item['nrc']}")
            else:
                out.append(f"  {item['rx']}  ?  {item.get('reason', '')}")
        raw = res.get("raw", "").replace("\r", " | ").strip(" |>")
        if raw:
            out.append(f"  raw: {raw}")
        self.out.appendPlainText("\n".join(out) + "\n")

    def _scan(self) -> None:
        try:
            a, b = int(self.txt_from.text(), 16), int(self.txt_to.text(), 16)
        except ValueError:
            return
        if b < a:
            a, b = b, a
        self.tbl.setRowCount(0)
        self.backend.explorer_scan(self.cmb_ecu.currentData(), a, min(b, a + 255))

    def on_scan_row(self, done: int, total: int, row: dict) -> None:
        self.bar.setRange(0, total)
        self.bar.setValue(done)
        if row["result"] in ("-",):
            return
        r = self.tbl.rowCount()
        self.tbl.insertRow(r)
        res = f"{row['length']} bytes" if row["result"] == "ok" else row["result"]
        for c, v in enumerate((row["did"], res, row.get("data", "")[:120])):
            self.tbl.setItem(r, c, QTableWidgetItem(v))
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)

    def _scan_running(self, running: bool) -> None:
        self.btn_scan.setEnabled(not running)
        self.btn_stop.setVisible(running)

    def _pick_row(self, row: int, _col: int) -> None:
        did = self.tbl.item(row, 0).text()
        self.txt_req.setText("22" + did)
        self._send()
