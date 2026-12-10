"""Connection tab: scan/connect, adapter info, VIN/12 V, capture, read-only console, log."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from nirodash.i18n import tr
from nirodash.ui.widgets import Card, KeyValueGrid, equalize_columns, styled
from nirodash.worker import Backend

CONSOLE_HEADERS = ["", "7DF", "7E4", "7E2", "7E3", "7E5", "7A0", "7B3", "7C6", "7D1", "7D4", "770", "744"]
SIM_STATES = ["ready", "charging", "off", "asleep"]


class ConnectionPage(QWidget):
    def __init__(self, backend: Backend, settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("page")
        self.backend = backend
        self.settings = settings
        self._state = "disconnected"
        self._capture_path = ""
        self._capturing = False

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("page")
        scroll.setWidget(inner)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

        grid = QGridLayout(inner)
        grid.setContentsMargins(32, 22, 32, 24)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(18)
        for _c in range(6):
            grid.setColumnStretch(_c, 1)

        # ---------------------------------------------------------- adapter card
        self.adapter = Card()
        src_row = QHBoxLayout()
        self.lbl_source = styled(QLabel(), "key")
        self.cmb_source = QComboBox()
        self.cmb_sim = QComboBox()
        src_row.addWidget(self.lbl_source)
        src_row.addWidget(self.cmb_source, 1)
        src_row.addWidget(self.cmb_sim)
        self.adapter.body.addLayout(src_row)

        self.lbl_tip = styled(QLabel(), "muted")
        self.lbl_tip.setWordWrap(True)
        self.adapter.body.addWidget(self.lbl_tip)

        self.lst_devices = QListWidget()
        self.lst_devices.setMinimumHeight(170)
        self.adapter.body.addWidget(self.lst_devices, 1)

        btns = QHBoxLayout()
        self.btn_scan = QPushButton()
        self.btn_connect = styled(QPushButton(), "primary")
        self.btn_disconnect = QPushButton()
        btns.addWidget(self.btn_scan)
        btns.addStretch(1)
        btns.addWidget(self.btn_disconnect)
        btns.addWidget(self.btn_connect)
        self.adapter.body.addLayout(btns)
        grid.addWidget(self.adapter, 0, 0, 1, 2)

        # ---------------------------------------------------------- info card
        self.info = Card()
        self.kv = KeyValueGrid()
        for ident in ("state", "transport", "version", "description", "protocol", "gatt", "latency",
                      "voltage", "vin", "last_error"):
            self.kv.add(ident, "")
        self.info.body.addWidget(self.kv)
        self.info.body.addStretch(1)
        ib = QHBoxLayout()
        self.btn_vin = QPushButton()
        self.btn_volt = QPushButton()
        ib.addWidget(self.btn_vin)
        ib.addWidget(self.btn_volt)
        ib.addStretch(1)
        self.info.body.addLayout(ib)
        grid.addWidget(self.info, 0, 2, 1, 2)

        # ---------------------------------------------------------- capture card
        self.capture = Card()
        self.lbl_cap_desc = styled(QLabel(), "muted")
        self.lbl_cap_desc.setWordWrap(True)
        self.capture.body.addWidget(self.lbl_cap_desc)
        self.chk_mask = QCheckBox()
        self.chk_mask.setChecked(settings.mask_vin_in_captures)
        self.capture.body.addWidget(self.chk_mask)
        self.lbl_cap_status = styled(QLabel(), "muted")
        self.lbl_cap_status.setWordWrap(True)
        self.lbl_cap_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.capture.body.addWidget(self.lbl_cap_status)
        cb = QHBoxLayout()
        self.btn_sweep = styled(QPushButton(), "primary")
        self.btn_capture = QPushButton()
        self.btn_folder = QPushButton()
        cb.addWidget(self.btn_capture, 1)
        cb.addWidget(self.btn_folder, 1)
        self.capture.body.addWidget(self.btn_sweep)          # own row: the card is one third wide
        self.capture.body.addLayout(cb)
        self.capture.body.addStretch(1)
        grid.addWidget(self.capture, 0, 4, 1, 2)

        # ---------------------------------------------------------- console card
        self.console = Card()
        self.lbl_con_desc = styled(QLabel(), "muted")
        self.lbl_con_desc.setWordWrap(True)
        self.console.body.addWidget(self.lbl_con_desc)
        crow = QHBoxLayout()
        self.lbl_con_hdr = styled(QLabel(), "key")
        self.cmb_header = QComboBox()
        self.txt_cmd = QLineEdit()
        self.txt_cmd.setPlaceholderText("ATRV  ·  0902  ·  220101")
        self.btn_send = QPushButton()
        crow.addWidget(self.lbl_con_hdr)
        crow.addWidget(self.cmb_header)
        crow.addWidget(self.txt_cmd, 1)
        crow.addWidget(self.btn_send)
        self.console.body.addLayout(crow)
        self.lbl_guard = styled(QLabel(""), "muted")
        self.console.body.addWidget(self.lbl_guard)
        self.out_console = QPlainTextEdit()
        self.out_console.setReadOnly(True)
        self.out_console.setMinimumHeight(120)
        self.console.body.addWidget(self.out_console)
        grid.addWidget(self.console, 1, 0, 1, 2)

        # ---------------------------------------------------------- log card
        self.logcard = Card()
        self.out_log = QPlainTextEdit()
        self.out_log.setReadOnly(True)
        self.out_log.setMaximumBlockCount(2000)
        self.out_log.setMinimumHeight(160)
        self.logcard.body.addWidget(self.out_log)
        grid.addWidget(self.logcard, 1, 2, 1, 4)
        equalize_columns(grid)

        # ---------------------------------------------------------- wiring
        self.cmb_source.currentIndexChanged.connect(self._source_changed)
        self.btn_scan.clicked.connect(self._scan)
        self.btn_connect.clicked.connect(self._connect)
        self.btn_disconnect.clicked.connect(backend.disconnect)
        self.lst_devices.itemDoubleClicked.connect(lambda _i: self._connect())
        self.btn_vin.clicked.connect(backend.read_vin)
        self.btn_volt.clicked.connect(backend.read_voltage)
        self.btn_capture.clicked.connect(self._toggle_capture)
        self.btn_sweep.clicked.connect(self._sweep)
        backend.sweep_progress.connect(self._on_sweep_progress)
        self.btn_folder.clicked.connect(lambda: os.startfile(str(settings.captures_dir)))  # noqa: S606
        self.chk_mask.toggled.connect(self._mask_changed)
        self.btn_send.clicked.connect(self._send_console)
        self.txt_cmd.returnPressed.connect(self._send_console)
        self.txt_cmd.textChanged.connect(self._preview_guard)
        self.cmb_header.currentIndexChanged.connect(lambda _i: self._preview_guard(self.txt_cmd.text()))

        backend.state_changed.connect(self.on_state)
        backend.scan_results.connect(self.on_scan_results)
        backend.adapter_info.connect(self.on_adapter_info)
        backend.vin_read.connect(lambda vin, src: self.kv.set("vin", f"{vin}   ({src})"))
        backend.voltage_read.connect(lambda v: self.kv.set("voltage", f"{v:.1f} V"))
        backend.latency.connect(lambda ms: self.kv.set("latency", f"{ms:.0f} ms"))
        backend.error.connect(self.on_error)
        backend.log_line.connect(self.out_log.appendPlainText)
        backend.capture_changed.connect(self.on_capture)
        backend.console_result.connect(self.on_console)

        self.retranslate()
        if settings.last_adapter_address:
            self._add_device({"name": settings.last_adapter_name or "?", "address": settings.last_adapter_address,
                              "rssi": None, "likely": True})
            self.lst_devices.setCurrentRow(0)
        self._update_buttons()

    # ------------------------------------------------------------ i18n
    def retranslate(self) -> None:
        self.adapter.set_title(tr("conn.adapter_card"))
        self.lbl_source.setText(tr("conn.source"))
        idx = max(0, self.cmb_source.currentIndex())
        self.cmb_source.blockSignals(True)
        self.cmb_source.clear()
        self.cmb_source.addItems([tr("conn.source.ble"), tr("conn.source.sim"), tr("conn.source.replay")])
        self.cmb_source.setCurrentIndex(idx)
        self.cmb_source.blockSignals(False)
        sidx = max(0, self.cmb_sim.currentIndex())
        self.cmb_sim.clear()
        self.cmb_sim.addItems([tr(f"conn.sim.{s}") for s in SIM_STATES])
        self.cmb_sim.setCurrentIndex(sidx)
        self.lbl_tip.setText(tr("conn.tip"))
        self.btn_scan.setText(tr("conn.scan"))
        self.btn_connect.setText(tr("conn.connect"))
        self.btn_disconnect.setText(tr("conn.disconnect"))
        self.info.set_title(tr("conn.info_card"))
        for ident in self.kv.keys:
            self.kv.set_key(ident, tr(f"conn.k.{ident}"))
        self.kv.set("state", tr(f"state.{self._state}"))
        self.btn_vin.setText(tr("conn.read_vin"))
        self.btn_volt.setText(tr("conn.read_voltage"))
        self.capture.set_title(tr("conn.capture_card"))
        self.lbl_cap_desc.setText(tr("conn.capture_desc"))
        self.chk_mask.setText(tr("conn.mask_vin"))
        self.btn_folder.setText(tr("conn.open_folder"))
        self.btn_sweep.setText(tr("conn.sweep"))
        self.btn_sweep.setToolTip(tr("conn.sweep_tip"))
        self._update_capture_labels()
        self.console.set_title(tr("conn.console_card"))
        self.lbl_con_desc.setText(tr("conn.console_desc"))
        self.lbl_con_hdr.setText(tr("conn.console_header"))
        hidx = max(0, self.cmb_header.currentIndex())
        self.cmb_header.clear()
        self.cmb_header.addItems([tr("conn.console_header_none")] + CONSOLE_HEADERS[1:])
        self.cmb_header.setCurrentIndex(hidx)
        self.btn_send.setText(tr("conn.console_send"))
        self.logcard.set_title(tr("conn.log_card"))
        self._source_changed()

    # ------------------------------------------------------------ actions
    def _source(self) -> str:
        return ("ble", "sim", "replay")[max(0, self.cmb_source.currentIndex())]

    def _source_changed(self, *_a) -> None:
        src = self._source()
        self.cmb_sim.setVisible(src == "sim")
        self.lst_devices.setVisible(src == "ble")
        self.lbl_tip.setVisible(src == "ble")
        self.btn_scan.setVisible(src == "ble")
        self._update_buttons()

    def _scan(self) -> None:
        self.lst_devices.clear()
        self.backend.scan()

    def _add_device(self, d: dict) -> None:
        rssi = f"  ·  {d['rssi']} dBm" if d.get("rssi") is not None else ""
        likely = f"  ·  ★ {tr('conn.likely')}" if d.get("likely") else ""
        item = QListWidgetItem(f"{d['name']}\n{d['address']}{rssi}{likely}")
        item.setData(Qt.ItemDataRole.UserRole, d)
        self.lst_devices.addItem(item)

    def _connect(self) -> None:
        src = self._source()
        if src == "sim":
            self.backend.connect_simulator(SIM_STATES[self.cmb_sim.currentIndex()])
        elif src == "replay":
            path, _ = QFileDialog.getOpenFileName(self, tr("conn.replay_pick"), str(self.settings.captures_dir),
                                                  "Captura NiroDash (*.jsonl)")
            if path:
                self.backend.connect_replay(path)
        else:
            item = self.lst_devices.currentItem()
            if item is None:
                return
            d = item.data(Qt.ItemDataRole.UserRole)
            self.settings.last_adapter_address = d["address"]
            self.settings.last_adapter_name = d["name"]
            self.settings.save()
            self.backend.connect_ble(d["address"])

    def _toggle_capture(self) -> None:
        if self._capturing:
            self.backend.stop_capture()
        else:
            self.backend.captures_dir = self.settings.captures_dir
            self.backend.mask_vin = self.chk_mask.isChecked()
            self.backend.start_capture()

    def _sweep(self) -> None:
        self.backend.captures_dir = self.settings.captures_dir
        self.backend.mask_vin = self.chk_mask.isChecked()
        self._sweeping = True
        self._update_buttons()
        self.backend.sample_sweep()

    def _on_sweep_progress(self, done: int, total: int) -> None:
        self._sweeping = done < total
        self.btn_sweep.setText(tr("conn.sweep_progress", done=done, total=total) if self._sweeping
                               else tr("conn.sweep"))
        self._update_buttons()

    def _mask_changed(self, on: bool) -> None:
        self.settings.mask_vin_in_captures = on
        self.settings.save()

    def _console_header(self) -> str | None:
        h = CONSOLE_HEADERS[max(0, self.cmb_header.currentIndex())]
        return h or None

    def _preview_guard(self, text: str) -> None:
        text = text.strip()
        if not text:
            self.lbl_guard.setText("")
            return
        g = self.backend.guard_preview
        hdr = self._console_header()
        if hdr and not text.upper().startswith("AT"):
            g.authorize(f"ATSH{hdr}")
        reason = g.check(text)
        self.lbl_guard.setText("✓" if reason is None else tr("conn.console_blocked", reason=reason))

    def _send_console(self) -> None:
        text = self.txt_cmd.text().strip()
        if not text:
            return
        hdr = self._console_header()
        if text.upper().replace(" ", "").startswith("AT"):
            hdr = None
        self.backend.console(text, hdr)

    # ------------------------------------------------------------ slots
    def _update_buttons(self) -> None:
        busy = self._state in ("connecting", "scanning", "reconnecting")
        connected = self._state == "connected"
        self.btn_scan.setEnabled(not busy)
        self.btn_connect.setEnabled(not busy and (self._source() != "ble" or self.lst_devices.count() > 0))
        self.btn_disconnect.setEnabled(connected or self._state == "reconnecting")
        self.btn_connect.setEnabled(self.btn_connect.isEnabled() and not connected)
        sweeping = getattr(self, "_sweeping", False)
        for b in (self.btn_vin, self.btn_volt, self.btn_send):
            b.setEnabled(connected and not sweeping)
        self.btn_sweep.setEnabled(connected and not sweeping)

    def on_state(self, state: str) -> None:
        self._state = state
        self.kv.set("state", tr(f"state.{state}"))
        self._update_buttons()

    def on_scan_results(self, devices: list) -> None:
        self.lst_devices.clear()
        for d in devices:
            self._add_device(d)
        if devices:
            self.lst_devices.setCurrentRow(0)
        else:
            self.out_log.appendPlainText(tr("conn.no_devices"))
        self._update_buttons()

    def on_adapter_info(self, info: dict) -> None:
        self.kv.set("transport", info.get("transport", ""))
        self.kv.set("version", info.get("version", ""))
        self.kv.set("description", info.get("description", ""))
        self.kv.set("protocol", f"{info.get('protocol_desc', '')} ({info.get('protocol', '')})")
        self.kv.set("gatt", info.get("gatt", "") or "—")
        self.kv.set("last_error", "")

    def on_error(self, key: str, detail: str) -> None:
        msg = tr(key) + (f"  [{detail}]" if detail else "")
        self.kv.set("last_error", msg)
        self.out_log.appendPlainText(f"⚠ {msg}")

    def on_capture(self, recording: bool, path: str) -> None:
        self._capturing = recording
        self._capture_path = path
        self._update_capture_labels()

    def _update_capture_labels(self) -> None:
        self.btn_capture.setText(tr("conn.capture_stop") if self._capturing else tr("conn.capture_start"))
        styled(self.btn_capture, "danger" if self._capturing else "")
        self.btn_capture.style().unpolish(self.btn_capture)
        self.btn_capture.style().polish(self.btn_capture)
        if self._capturing:
            self.lbl_cap_status.setText(tr("conn.capture_running", path=self._capture_path))
        elif self._capture_path:
            self.lbl_cap_status.setText(tr("conn.capture_saved", path=self._capture_path))
        else:
            self.lbl_cap_status.setText(tr("conn.capture_idle"))

    def on_console(self, cmd: str, raw: str, reason: str) -> None:
        if reason:
            self.out_console.appendPlainText(f"> {cmd}\n  {tr('conn.console_blocked', reason=reason)}")
        else:
            pretty = raw.replace("\r", "\n  ").rstrip("> \n")
            self.out_console.appendPlainText(f"> {cmd}\n  {pretty}")
