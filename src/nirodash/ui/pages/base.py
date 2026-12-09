"""Shared helpers for live data pages."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QScrollArea, QVBoxLayout, QWidget

from nirodash.i18n import tr
from nirodash.obd.pids import signal_index


class LivePage(QWidget):
    """Scrollable page with a grid; subclasses implement update_snapshot()/retranslate()."""

    STALE_S = 180.0

    def __init__(self, backend, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("page")
        self.backend = backend
        self.sig = signal_index(backend.pid_files)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("page")
        scroll.setWidget(inner)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)
        self.grid = QGridLayout(inner)
        self.grid.setContentsMargins(24, 20, 24, 24)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(16)
        self.last = None

    def verified(self, key: str) -> bool:
        entry = self.sig.get(key)
        return bool(entry and entry[2].verified)

    @staticmethod
    def unverified_tip() -> str:
        return tr("val.unverified")

    def age(self, snap, key: str) -> float | None:
        t = snap.stamps.get(key) if snap else None
        return None if t is None else time.monotonic() - t

    def stale_note(self, snap, key: str) -> str:
        a = self.age(snap, key)
        if a is None or a < self.STALE_S:
            return ""
        return tr("val.last_read", minutes=round(a / 60))

    def update_snapshot(self, snap) -> None:
        self.last = snap

    def retranslate(self) -> None:
        if self.last is not None:
            self.update_snapshot(self.last)
