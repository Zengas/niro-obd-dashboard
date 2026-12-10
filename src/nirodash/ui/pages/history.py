"""History & logs tab: logged sessions, chart any logged value, export, delete, open a capture replay."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from nirodash.i18n import tr
from nirodash.storage.db import HistoryStore
from nirodash.ui import fmt
from nirodash.ui.viz import palette
from nirodash.ui.widgets import Card, styled


class HistoryPage(QWidget):
    def __init__(self, backend, settings, parent=None):
        super().__init__(parent)
        self.setObjectName("page")
        self.backend, self.settings = backend, settings
        self.store: HistoryStore | None = None
        self.sessions = []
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

        self.list_card = Card()
        row = QHBoxLayout()
        self.btn_refresh, self.btn_csv, self.btn_xlsx = QPushButton(), QPushButton("CSV"), QPushButton("Excel")
        self.btn_delete = styled(QPushButton(), "danger")
        self.btn_replay = QPushButton()
        for b in (self.btn_refresh, self.btn_csv, self.btn_xlsx, self.btn_delete):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.btn_replay)
        self.list_card.body.addLayout(row)
        self.table = QTableWidget(0, 5)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(220)
        self.list_card.body.addWidget(self.table)
        self.lbl_info = styled(QLabel(""), "muted")
        self.lbl_info.setWordWrap(True)
        self.list_card.body.addWidget(self.lbl_info)
        g.addWidget(self.list_card, 0, 0)

        self.chart_card = Card()
        self.cmb_key = QComboBox()
        self.cmb_key.setMinimumWidth(260)
        self.chart_card.header.addWidget(self.cmb_key)
        self.plot = pg.PlotWidget()
        self.plot.setMenuEnabled(False)
        self.plot.setMinimumHeight(300)
        self.curve = self.plot.plot([], [])
        self.chart_card.body.addWidget(self.plot)
        g.addWidget(self.chart_card, 1, 0)
        g.setRowStretch(2, 1)

        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_csv.clicked.connect(lambda: self._export("csv"))
        self.btn_xlsx.clicked.connect(lambda: self._export("xlsx"))
        self.btn_delete.clicked.connect(self._delete)
        self.btn_replay.clicked.connect(self._replay)
        self.table.itemSelectionChanged.connect(self._selected)
        self.cmb_key.currentIndexChanged.connect(self._plot)
        backend.history_changed.connect(self.refresh)
        self.apply_palette()
        self.retranslate()

    # ------------------------------------------------------------ helpers
    def _open(self) -> HistoryStore | None:
        if self.store is None and self.backend.db_path:
            self.store = HistoryStore(Path(self.backend.db_path))
        return self.store

    def _current(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return self.sessions[rows[0].row()] if rows else None

    def apply_palette(self) -> None:
        pal = palette()
        self.plot.setBackground(pal.surface)
        for ax in ("left", "bottom"):
            a = self.plot.getAxis(ax)
            a.setPen(pg.mkPen(pal.chart_grid))
            a.setTextPen(pg.mkPen(pal.muted))
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.curve.setPen(pg.mkPen(pal.accent, width=2))

    def retranslate(self) -> None:
        self.list_card.set_title(tr("his.sessions"))
        self.btn_refresh.setText(tr("his.refresh"))
        self.btn_delete.setText(tr("his.delete"))
        self.btn_replay.setText(tr("his.replay"))
        self.table.setHorizontalHeaderLabels([tr(f"his.col.{c}") for c in ("start", "duration", "km", "source", "samples")])
        self.chart_card.set_title(tr("his.chart"))
        self.plot.setLabel("bottom", tr("his.minutes"))
        self.refresh()

    # ------------------------------------------------------------ actions
    def refresh(self) -> None:
        st = self._open()
        if st is None:
            self.lbl_info.setText(tr("his.no_db"))
            return
        sel = self._current()
        self.sessions = st.sessions()
        self.table.setRowCount(len(self.sessions))
        for i, s in enumerate(self.sessions):
            vals = [datetime.fromtimestamp(s.started).strftime("%Y-%m-%d %H:%M"),
                    f"{int(s.duration_s // 60)} min", fmt.num(s.km, 0), s.transport, fmt.num(s.samples, 0)]
            for c, v in enumerate(vals):
                self.table.setItem(i, c, QTableWidgetItem(v))
        hdr = self.table.horizontalHeader()
        for c in range(4):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.lbl_info.setText(tr("his.info", path=str(self.backend.db_path), n=len(self.sessions)))
        if sel is not None:
            for i, s in enumerate(self.sessions):
                if s.id == sel.id:
                    self.table.selectRow(i)
        elif self.sessions:
            self.table.selectRow(0)

    def _selected(self) -> None:
        s, st = self._current(), self._open()
        self.cmb_key.blockSignals(True)
        self.cmb_key.clear()
        if s and st:
            for k in st.keys(s.id):
                self.cmb_key.addItem(tr(f"key.{k}"), k)
            idx = self.cmb_key.findData("hv_power_kw")
            self.cmb_key.setCurrentIndex(max(0, idx))
        self.cmb_key.blockSignals(False)
        self._plot()

    def _plot(self) -> None:
        s, st, key = self._current(), self._open(), self.cmb_key.currentData()
        if not (s and st and key):
            self.curve.setData([], [])
            return
        pts = st.series(s.id, key)
        if pts:
            t0 = pts[0][0]
            self.curve.setData([(t - t0) / 60 for t, _ in pts], [v for _, v in pts])
        else:
            self.curve.setData([], [])

    def _export(self, kind: str) -> None:
        s, st = self._current(), self._open()
        if not (s and st):
            return
        folder = self.settings.documents_dir / "exports"
        folder.mkdir(parents=True, exist_ok=True)
        default = folder / f"nirodash-session-{s.id}-{datetime.fromtimestamp(s.started):%Y%m%d-%H%M}.{kind}"
        path, _ = QFileDialog.getSaveFileName(self, tr("his.export"), str(default), f"{kind.upper()} (*.{kind})")
        if not path:
            return
        (st.export_csv if kind == "csv" else st.export_xlsx)(s.id, Path(path))
        self.lbl_info.setText(tr("diag.saved", path=path))
        try:
            os.startfile(path)  # noqa: S606
        except OSError:
            pass

    def _delete(self) -> None:
        s, st = self._current(), self._open()
        if not (s and st):
            return
        ok = QMessageBox.question(self, tr("his.delete"), tr("his.delete_confirm",
                                  start=datetime.fromtimestamp(s.started).strftime("%Y-%m-%d %H:%M")))
        if ok == QMessageBox.StandardButton.Yes:
            st.delete(s.id)
            self.refresh()

    def _replay(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("conn.replay_pick"), str(self.settings.captures_dir),
                                              "Captura NiroDash (*.jsonl)")
        if path:
            self.backend.connect_replay(path)
