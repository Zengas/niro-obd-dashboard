"""Design tokens and Qt stylesheets (dark default, light option)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    surface: str
    surface2: str
    border: str
    text: str
    muted: str
    accent: str
    accent_text: str
    ok: str
    warn: str
    crit: str
    info: str
    chart_grid: str


DARK = Palette(
    name="dark",
    bg="#0E1116", surface="#151A21", surface2="#1C222B", border="#232A35",
    text="#E7EAF0", muted="#8A93A6", accent="#2EC4B6", accent_text="#05211E",
    ok="#3DD68C", warn="#F5B83D", crit="#FF5C5C", info="#5AA9FF", chart_grid="#262C36",
)

LIGHT = Palette(
    name="light",
    bg="#F4F6F9", surface="#FFFFFF", surface2="#EEF1F5", border="#D9DEE6",
    text="#151922", muted="#5D6677", accent="#0E9E92", accent_text="#FFFFFF",
    ok="#1F9D5C", warn="#B97800", crit="#D93636", info="#2B6FD6", chart_grid="#E3E7ED",
)

PALETTES = {"dark": DARK, "light": LIGHT}


def rgba(hex_color: str, alpha: int) -> str:
    """Qt reads 8-digit hex as #AARRGGBB, so use rgba() for translucency."""
    h = hex_color.lstrip("#")
    return f"rgba({int(h[0:2], 16)}, {int(h[2:4], 16)}, {int(h[4:6], 16)}, {alpha})"


def stylesheet(p: Palette, compact: bool = False) -> str:
    return _base(p) + (_compact() if compact else "")


def _compact() -> str:
    """Smaller type and padding for narrow windows (e.g. 1920x1080 at 150 % scaling)."""
    return """
QLabel[cls="bigValue"] { font-size: 17pt; }
QLabel[cls="heroValue"] { font-size: 30pt; }
QLabel[cls="unit"] { font-size: 9.5pt; }
QLabel#pageTitle { font-size: 14pt; }
QListWidget#nav::item { padding: 7px 8px; }
QPushButton { padding: 6px 10px; }
"""


def _base(p: Palette) -> str:
    return f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif; font-size: 10pt; color: {p.text}; }}
QMainWindow, QWidget#root {{ background: {p.bg}; }}
QWidget#page {{ background: {p.bg}; }}
QToolTip {{ background: {p.surface2}; color: {p.text}; border: 1px solid {p.border}; padding: 4px 6px; }}

/* Sidebar navigation */
QWidget#sidebar {{ background: {rgba(p.bg, 255) if p.name == "light" else "#0A0D11"}; border-right: 1px solid {p.border}; }}
QListWidget#nav {{ background: transparent; border: none; padding: 6px 12px; outline: none; }}
QListWidget#nav::item {{ padding: 10px 12px; margin: 1px 0; border-radius: 10px; color: {p.muted}; }}
QListWidget#nav::item:hover {{ background: {p.surface2}; color: {p.text}; }}
QListWidget#nav::item:selected {{ background: {p.surface2}; color: {p.accent}; font-weight: 600; }}
QLabel#brand {{ font-size: 16pt; font-weight: 700; color: {p.text}; padding: 20px 24px 2px 24px; }}
QLabel#brandSub {{ color: {p.muted}; padding: 0 24px 14px 24px; font-size: 8.5pt; }}

/* Top bar */
QFrame#topbar {{ background: {p.bg}; border-bottom: 1px solid {p.border}; }}
QLabel#pageTitle {{ font-size: 16pt; font-weight: 650; }}
QLabel[cls="pill"] {{ border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 9pt;
    background: {p.surface2}; color: {p.muted}; }}
QLabel[cls="pill"][status="ok"] {{ background: {rgba(p.ok, 0x22)}; color: {p.ok}; }}
QLabel[cls="pill"][status="warn"] {{ background: {rgba(p.warn, 0x22)}; color: {p.warn}; }}
QLabel[cls="pill"][status="crit"] {{ background: {rgba(p.crit, 0x22)}; color: {p.crit}; }}
QLabel[cls="pill"][status="info"] {{ background: {rgba(p.info, 0x22)}; color: {p.info}; }}

/* Cards */
QFrame[cls="card"] {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 16px; }}
QLabel[cls="cardTitle"] {{ font-size: 11pt; font-weight: 600; }}
QLabel[cls="muted"] {{ color: {p.muted}; }}
QLabel[cls="key"] {{ color: {p.muted}; }}
QLabel[cls="value"] {{ font-weight: 600; }}
QLabel[cls="bigValue"] {{ font-size: 22pt; font-weight: 700; }}
QLabel[cls="unit"] {{ color: {p.muted}; font-size: 11pt; padding-bottom: 4px; }}
QLabel[cls="heroValue"] {{ font-size: 40pt; font-weight: 650; }}
QLabel[cls="bigValue"][status="warn"], QLabel[cls="heroValue"][status="warn"] {{ color: {p.warn}; }}
QLabel[cls="bigValue"][status="crit"], QLabel[cls="heroValue"][status="crit"] {{ color: {p.crit}; }}
QLabel[cls="bigValue"][status="ok"], QLabel[cls="heroValue"][status="ok"] {{ color: {p.ok}; }}
QLabel[cls="value"][status="warn"] {{ color: {p.warn}; }}
QLabel[cls="value"][status="crit"] {{ color: {p.crit}; }}
QLabel[cls="sectionHint"] {{ color: {p.muted}; font-size: 9pt; }}

/* Banner */
QFrame#banner {{ background: {p.surface}; border-top: 1px solid {p.border}; }}
QLabel#bannerText {{ color: {p.muted}; font-size: 9pt; }}

/* Inputs */
QPushButton {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {p.accent}; }}
QPushButton:pressed {{ background: {p.border}; }}
QPushButton:disabled {{ color: {p.muted}; border-color: {p.border}; background: {p.surface}; }}
QPushButton[cls="primary"] {{ background: {p.accent}; color: {p.accent_text}; border: none; font-weight: 650; }}
QPushButton[cls="primary"]:hover {{ background: {rgba(p.accent, 0xDD)}; }}
QPushButton[cls="primary"]:disabled {{ background: {p.surface2}; color: {p.muted}; }}
QPushButton[cls="danger"] {{ color: {p.crit}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: {p.surface2}; border: 1px solid {p.border};
    border-radius: 8px; padding: 6px 8px; selection-background-color: {p.accent}; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {p.accent}; }}
QComboBox QAbstractItemView {{ background: {p.surface}; border: 1px solid {p.border}; selection-background-color: {p.surface2}; }}
QCheckBox {{ spacing: 8px; }}
QListWidget, QTableWidget, QTreeWidget, QPlainTextEdit, QTextEdit {{ background: {p.surface2}; border: 1px solid {p.border};
    border-radius: 8px; }}
QListWidget::item {{ padding: 6px; }}
QListWidget::item:selected {{ background: {rgba(p.accent, 0x33)}; color: {p.text}; }}
QPlainTextEdit {{ font-family: "Cascadia Mono", "Consolas", monospace; font-size: 9pt; }}
QHeaderView::section {{ background: {p.surface}; color: {p.muted}; border: none; border-bottom: 1px solid {p.border}; padding: 6px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollArea {{ border: none; background: transparent; }}
QProgressBar {{ background: {p.surface2}; border: none; border-radius: 3px; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 3px; }}
QTableWidget {{ gridline-color: {p.border}; }}
QTableWidget::item {{ padding: 4px 6px; border-bottom: 1px solid {p.border}; }}
QTableWidget::item:selected {{ background: {rgba(p.accent, 0x33)}; color: {p.text}; }}
"""
