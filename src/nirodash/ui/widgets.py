"""Small reusable UI building blocks."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget


def styled(widget, cls: str):
    widget.setProperty("cls", cls)
    return widget


def set_status(label: QLabel, status: str) -> None:
    """status: ok | warn | crit | info | '' (neutral). Re-polishes the style."""
    label.setProperty("status", status)
    label.style().unpolish(label)
    label.style().polish(label)


def pill(text: str = "", status: str = "") -> QLabel:
    lab = styled(QLabel(text), "pill")
    lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
    set_status(lab, status)
    return lab


class Card(QFrame):
    def __init__(self, title: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        styled(self, "card")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(20, 18, 20, 18)
        self.outer.setSpacing(12)
        self.header = QHBoxLayout()
        self.title = styled(QLabel(title), "cardTitle")
        self.header.addWidget(self.title)
        self.header.addStretch(1)
        self.outer.addLayout(self.header)
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        self.outer.addLayout(self.body, 1)   # spare height goes to the body, never above the title

    def set_title(self, text: str) -> None:
        self.title.setText(text)
        self.title.setVisible(bool(text) or self.header.count() > 2)


def equalize_columns(grid) -> None:
    """Make a grid's columns exactly equal: widths come only from the column stretch, not from content."""
    for i in range(grid.count()):
        item = grid.itemAt(i)
        w = item.widget() if item is not None else None
        if w is not None:
            pol = w.sizePolicy()
            pol.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
            w.setSizePolicy(pol)


def side_column(*cards: QWidget) -> QWidget:
    """Cards stacked vertically; the last one stretches so the column ends level with its row."""
    w = QWidget()
    w.setObjectName("page")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(18)
    for i, c in enumerate(cards):
        lay.addWidget(c, 1 if i == len(cards) - 1 else 0)
    return w


class KeyValueGrid(QWidget):
    """Two-column grid of muted keys and bold values, addressable by id."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(7)
        self.grid.setColumnStretch(1, 1)
        self.keys: dict[str, QLabel] = {}
        self.values: dict[str, QLabel] = {}

    def add(self, ident: str, key_text: str, value: str = "—") -> QLabel:
        row = len(self.keys)
        k = styled(QLabel(key_text), "key")
        v = styled(QLabel(value), "value")
        v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.setWordWrap(True)
        self.grid.addWidget(k, row, 0, Qt.AlignmentFlag.AlignTop)
        self.grid.addWidget(v, row, 1)
        self.keys[ident], self.values[ident] = k, v
        return v

    def set(self, ident: str, value: str) -> None:
        self.values[ident].setText(value if value not in (None, "") else "—")

    def set_key(self, ident: str, text: str) -> None:
        self.keys[ident].setText(text)
