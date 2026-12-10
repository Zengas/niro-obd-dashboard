"""Shared helpers for live data pages."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QScrollArea, QSizePolicy, QSpacerItem, QVBoxLayout, QWidget

from nirodash.i18n import tr
from nirodash.obd.pids import signal_index


GRID_COLUMNS = 6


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
        self.grid.setContentsMargins(32, 22, 32, 24)
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(18)
        for c in range(GRID_COLUMNS):
            self.grid.setColumnStretch(c, 1)
        self.last = None

    def place(self, widget: QWidget, row: int, col: int, span: int = 1) -> QWidget:
        """Put a widget on the page's 6-column grid (mockup 6 layout)."""
        pol = widget.sizePolicy()
        pol.setHorizontalPolicy(QSizePolicy.Policy.Ignored)      # equal columns: width from stretch only
        widget.setSizePolicy(pol)
        self.grid.addWidget(widget, row, col, 1, span)
        return widget

    def end_rows(self, after: int) -> None:
        """Spare height goes below the last row (Qt ignores stretch on empty rows, so use a spacer)."""
        self.grid.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding), after, 0, 1, GRID_COLUMNS)
        self.grid.setRowStretch(after, 1)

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
