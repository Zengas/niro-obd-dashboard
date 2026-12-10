"""Sidebar icons: small stroke SVGs rendered in the theme's colours (normal = muted, selected = accent)."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

PATHS = {
    "connection": '<path d="M9 7l6 5-6 5"/><path d="M4 12h11"/><path d="M20 4v16"/>',
    "overview": '<path d="M4 14a8 8 0 0 1 16 0"/><path d="M12 14l4-4"/><path d="M4 18h16"/>',
    "battery": '<rect x="3" y="7" width="16" height="10" rx="2"/><path d="M21 11v2"/><path d="M7 10v4M11 10v4"/>',
    "charging": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    "drive": '<path d="M5 16l1.5-5h11L19 16"/><rect x="3" y="16" width="18" height="3" rx="1"/><circle cx="7" cy="19" r="1.5"/><circle cx="17" cy="19" r="1.5"/>',
    "tyres": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
    "climate": '<path d="M10 14V4a2 2 0 0 1 4 0v10a4 4 0 1 1-4 0z"/>',
    "diagnostics": '<path d="M12 3l9 16H3z"/><path d="M12 10v4M12 17v.5"/>',
    "history": '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
    "explorer": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4-4"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>',
}


def _pixmap(paths: str, color: str, size: int, dpr: float) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{paths}</svg>')
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    px.setDevicePixelRatio(dpr)
    p = QPainter(px)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    return px


def nav_icon(key: str, muted: str, accent: str, size: int = 20, dpr: float = 2.0) -> QIcon:
    icon = QIcon()
    paths = PATHS.get(key, PATHS["overview"])
    icon.addPixmap(_pixmap(paths, muted, size, dpr), QIcon.Mode.Normal)
    icon.addPixmap(_pixmap(paths, accent, size, dpr), QIcon.Mode.Selected)
    icon.addPixmap(_pixmap(paths, accent, size, dpr), QIcon.Mode.Active)
    return icon
