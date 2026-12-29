"""Jeu d'icônes vectorielles (SVG inline) et logo de l'application."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ui.theme import COLORS

_SVG_OPEN = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
    'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
)

_RAW: dict[str, str] = {
    # Navigation
    "dashboard": '<rect x="3" y="3" width="7.5" height="9.5" rx="2"/><rect x="13.5" y="3" width="7.5" height="5.5" rx="2"/><rect x="13.5" y="11.5" width="7.5" height="9.5" rx="2"/><rect x="3" y="15.5" width="7.5" height="5.5" rx="2"/>',
    "sparkles": '<path d="M11 3l1.9 5.1L18 10l-5.1 1.9L11 17l-1.9-5.1L4 10l5.1-1.9L11 3z"/><path d="M18.5 14.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9.9-2.1z"/><path d="M5 17.5l.5 1.2 1.2.5-1.2.5L5 21l-.5-1.3-1.2-.5 1.2-.5L5 17.5z"/>',
    "server": '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01M11 7.5h6M11 16.5h6"/>',
    "shield": '<path d="M12 3l7.5 3v5.2c0 4.7-3.1 8.6-7.5 10.3-4.4-1.7-7.5-5.6-7.5-10.3V6L12 3z"/><path d="M9 12l2.2 2.2L15.2 10"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5 9-5z"/><path d="M3 12.5l9 5 9-5"/><path d="M3 17l9 5 9-5"/>',
    "image": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="8.5" cy="9.5" r="1.6"/><path d="M21 15.5l-4.5-4.5L7 20.5"/>',
    "ticket": '<path d="M3 8.5A2.5 2.5 0 015.5 6h13A2.5 2.5 0 0121 8.5v1.7a2 2 0 000 3.6v1.7a2.5 2.5 0 01-2.5 2.5h-13A2.5 2.5 0 013 15.5v-1.7a2 2 0 000-3.6V8.5z"/><path d="M14.5 6v2.6M14.5 11v2M14.5 14.6V18"/>',
    "rocket": '<path d="M5 15.5l-2 5.5 5.5-2"/><path d="M14.5 4.5c2.9-.8 5.1-.5 5.1-.5s.3 2.2-.5 5.1c-1 3.4-4.6 6.6-8.5 8.5L7 14c1.9-3.9 5.1-7.5 8.5-8.5z"/><circle cx="15" cy="9" r="1.6"/><path d="M7 14l-3 1M10 17l-1 3"/>',
    "bot": '<rect x="4" y="8" width="16" height="12" rx="3.5"/><path d="M12 8V4.5M9.5 4.5h5"/><circle cx="9" cy="13.5" r="1.2" fill="{color}" stroke="none"/><circle cx="15" cy="13.5" r="1.2" fill="{color}" stroke="none"/><path d="M9 17h6"/>',
    "archive": '<rect x="3" y="4" width="18" height="5" rx="1.8"/><path d="M5 9v9.5A1.5 1.5 0 006.5 20h11a1.5 1.5 0 001.5-1.5V9"/><path d="M10 13h4"/>',
    "gavel": '<path d="M13.5 4.5l6 6"/><path d="M10.5 7.5l6 6"/><path d="M13 5L8.5 9.5l5 5L18 10z"/><path d="M11 13l-7 7"/><path d="M3.5 13.5h5v3h-5z"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 00.3 1.9l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.9-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.9.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.9 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.9l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.9.3 1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.9-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.9 1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z"/>',
    # Actions
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "trash": '<path d="M4 7h16M9 7V4.5h6V7M6.5 7l.9 12.5h9.2L17.5 7M10 11v5.5M14 11v5.5"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2.2"/><path d="M5 15h-.5A1.5 1.5 0 013 13.5v-9A1.5 1.5 0 014.5 3h9A1.5 1.5 0 0115 4.5V5"/>',
    "refresh": '<path d="M20 11a8 8 0 10-2.3 5.7"/><path d="M20 4.5V11h-6.5"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "play": '<path d="M7.5 4.8v14.4L19.5 12 7.5 4.8z" fill="{color}"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2.2" fill="{color}" stroke="none"/>',
    "download": '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 20h14"/>',
    "upload": '<path d="M12 20V9M7.5 13.5L12 9l4.5 4.5M5 4h14"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.6-3.6"/>',
    "chevron-down": '<path d="M6 9l6 6 6-6"/>',
    "chevron-right": '<path d="M9 6l6 6-6 6"/>',
    "chevron-up": '<path d="M6 15l6-6 6 6"/>',
    "chevron-left": '<path d="M15 6l-6 6 6 6"/>',
    "arrow-right": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "arrow-up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "arrow-down": '<path d="M12 5v14M6 13l6 6 6-6"/>',
    "save": '<path d="M5 4h11l3 3v13H5V4z"/><path d="M8 4v5h7V4M8 20v-6h8v6"/>',
    "send": '<path d="M21 3L10 14M21 3l-7 18-4-7-7-4 18-7z"/>',
    "external": '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 01-1 1H5a1 1 0 01-1-1V7a1 1 0 011-1h5"/>',
    "eye": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M3 3l18 18"/><path d="M10.6 6.1A9.8 9.8 0 0112 6c6 0 9.5 6 9.5 6a16.5 16.5 0 01-3.2 3.9M6.4 6.9A15.7 15.7 0 002.5 12S6 18 12 18a9.6 9.6 0 003.3-.6"/><path d="M9.9 9.9a3 3 0 004.2 4.2"/>',
    "filter": '<path d="M3 5h18l-7 8v6l-4 2v-8L3 5z"/>',
    "sort": '<path d="M8 5v14M5 8l3-3 3 3M16 19V5M13 16l3 3 3-3"/>',
    "wand": '<path d="M4 20L15.5 8.5"/><path d="M14 4l1 2.2 2.2 1L15 8.2 14 10.5l-1-2.3-2.2-1 2.2-1L14 4z"/><path d="M19.5 11.5l.6 1.4 1.4.6-1.4.6-.6 1.4-.6-1.4-1.4-.6 1.4-.6.6-1.4z"/>',
    "power": '<path d="M12 3v9"/><path d="M6.3 6.6a8 8 0 1011.4 0"/>',
    "undo": '<path d="M4 9h10a6 6 0 010 12h-3"/><path d="M8 5L4 9l4 4"/>',
    # Objets
    "folder": '<path d="M3 7.5A2.5 2.5 0 015.5 5H9l2 2.2h7.5A2.5 2.5 0 0121 9.7v7.8a2.5 2.5 0 01-2.5 2.5h-13A2.5 2.5 0 013 17.5v-10z"/>',
    "hash": '<path d="M5 9h14M5 15h14M10 4L8 20M16 4l-2 16"/>',
    "volume": '<path d="M4 9.5v5h4l5 4V5.5l-5 4H4z"/><path d="M16.5 9a4.2 4.2 0 010 6M19 6.5a8 8 0 010 11"/>',
    "lock": '<rect x="5" y="11" width="14" height="9.5" rx="2.2"/><path d="M8 11V8a4 4 0 018 0v3"/><path d="M12 15v2"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/>',
    "warning": '<path d="M12 3.8l9.2 16H2.8L12 3.8z"/><path d="M12 10v4.5M12 17.4v.1"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.8v.1"/>',
    "key": '<circle cx="8" cy="15.5" r="4"/><path d="M11 12.5l8.5-8.5M16.5 7l3 3M14 9.5l2 2"/>',
    "link": '<path d="M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 00-5.7 0l-3 3a4 4 0 005.7 5.7l1-1"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.3 2"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5c0-3.9 3.4-6.3 7.5-6.3s7.5 2.4 7.5 6.3"/>',
    "users": '<circle cx="9" cy="8.5" r="3.5"/><path d="M2.5 20c0-3.5 2.9-5.8 6.5-5.8s6.5 2.3 6.5 5.8"/><path d="M16 5.2a3.5 3.5 0 010 6.6M18 14.6c2.1.6 3.5 2.3 3.5 5.4"/>',
    "list": '<path d="M8.5 6h12M8.5 12h12M8.5 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
    "star": '<path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.2 1 5.9-5.2-2.8-5.2 2.8 1-5.9L3.5 9.7l5.9-.8L12 3.5z"/>',
    "palette": '<path d="M12 3a9 9 0 000 18h1.4a2 2 0 002-2c0-.6-.2-1-.5-1.4-.3-.4-.5-.8-.5-1.3 0-1.1.9-2 2-2H18a3 3 0 003-3C21 7.4 17 3 12 3z"/><circle cx="7.5" cy="11.5" r="1" fill="{color}"/><circle cx="10.5" cy="7.6" r="1" fill="{color}"/><circle cx="15" cy="8" r="1" fill="{color}"/>',
    "sliders": '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    "file": '<path d="M6 3h8l4 4v14H6V3z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
    "book": '<path d="M4 5.5A2.5 2.5 0 016.5 3H19v15.5H6.5A2.5 2.5 0 004 21V5.5z"/><path d="M4 19a2.5 2.5 0 012.5-2.5H19"/>',
    "crown": '<path d="M3 8l4.2 4L12 5l4.8 7L21 8l-2 11H5L3 8z"/>',
    "flag": '<path d="M5 21V4M5 4h12l-2 4 2 4H5"/>',
    "terminal": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 9.5l3 2.5-3 2.5M13 15h4"/>',
    "bolt": '<path d="M13 2.5L4.5 14H11l-1 7.5L18.5 10H12l1-7.5z"/>',
    "cpu": '<rect x="7" y="7" width="10" height="10" rx="2"/><path d="M9.5 3v4M14.5 3v4M9.5 17v4M14.5 17v4M3 9.5h4M3 14.5h4M17 9.5h4M17 14.5h4"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "badge": '<path d="M12 3l2.2 1.6 2.7-.2 1 2.5 2.3 1.4-.6 2.7.6 2.7-2.3 1.4-1 2.5-2.7-.2L12 21l-2.2-1.6-2.7.2-1-2.5-2.3-1.4.6-2.7-.6-2.7 2.3-1.4 1-2.5 2.7.2L12 3z"/><path d="M9 12l2.2 2.2L15.2 10"/>',
    "hazard": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.2"/><path d="M12 8.8V3.4M9.2 13.6l-4.7 2.8M14.8 13.6l4.7 2.8"/>',
    "city": '<path d="M3 21V9h6v12M9 21V5h6v16M15 21v-8h6v8M2.5 21h19"/><path d="M11.5 8.5h1M11.5 12h1M11.5 15.5h1M5.5 12.5h1M5.5 16h1M17.5 16.5h1"/>',
    "gamepad": '<path d="M7 8h10a4.5 4.5 0 014.4 5.5l-.8 4a2.6 2.6 0 01-4.6 1L14.5 16h-5L8 18.5a2.6 2.6 0 01-4.6-1l-.8-4A4.5 4.5 0 017 8z"/><path d="M8 11v3M6.5 12.5h3M15.5 11.5h.01M17.5 13.5h.01"/>',
    "briefcase": '<rect x="3" y="7.5" width="18" height="12.5" rx="2.2"/><path d="M9 7.5V5.5A1.5 1.5 0 0110.5 4h3A1.5 1.5 0 0115 5.5v2M3 13h18M12 12v2.5"/>',
    "lifebuoy": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M5.6 5.6l3.6 3.6M18.4 5.6l-3.6 3.6M5.6 18.4l3.6-3.6M18.4 18.4l-3.6-3.6"/>',
    "inbox": '<path d="M3 13l2.5-8h13L21 13v5.5A1.5 1.5 0 0119.5 20h-15A1.5 1.5 0 013 18.5V13z"/><path d="M3 13h5l1.5 2.5h5L16 13h5"/>',
    "activity": '<path d="M3 12h4l2.5-7 4.5 14 3-7h4"/>',
    "target": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2" fill="{color}"/>',
    "message": '<path d="M4 5h16a1 1 0 011 1v10a1 1 0 01-1 1H9l-5 4v-4H4a1 1 0 01-1-1V6a1 1 0 011-1z"/>',
    "monitor": '<rect x="3" y="4" width="18" height="12.5" rx="2.2"/><path d="M8 20.5h8M12 16.5v4"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2.2"/><path d="M3.5 7l8.5 6 8.5-6"/>',
    "logout": '<path d="M9 4H5.5A1.5 1.5 0 004 5.5v13A1.5 1.5 0 005.5 20H9M16 8l4 4-4 4M20 12H9"/>',
}


def svg_markup(name: str, color: str = COLORS["text2"], stroke: float = 1.8) -> str:
    body = _RAW.get(name, _RAW["info"])
    return _SVG_OPEN.format(color=color, sw=stroke, body=body.replace("{color}", color))


@lru_cache(maxsize=1024)
def _render_pixmap(name: str, color: str, size: int, scale: int = 2) -> QPixmap:
    svg = svg_markup(name, color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size * scale, size * scale))
    painter.end()
    pm.setDevicePixelRatio(float(scale))
    return pm


def icon(name: str, color: str = COLORS["text2"], size: int = 18) -> QIcon:
    """QIcon à partir du jeu d'icônes interne."""
    return QIcon(_render_pixmap(name, color, size))


def pixmap(name: str, color: str = COLORS["text2"], size: int = 18) -> QPixmap:
    return _render_pixmap(name, color, size)


def has_icon(name: str) -> bool:
    return name in _RAW


@lru_cache(maxsize=32)
def logo_pixmap(size: int = 40) -> QPixmap:
    """Logo NX-DisBuild (assets/logo.svg) rendu à la taille demandée."""
    from core import paths
    logo_path = paths.assets_dir() / "logo.svg"
    renderer = QSvgRenderer(str(logo_path)) if logo_path.exists() else QSvgRenderer(QByteArray(svg_markup("bolt", COLORS["accent"]).encode()))
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(p, QRectF(0, 0, size * scale, size * scale))
    p.end()
    pm.setDevicePixelRatio(float(scale))
    return pm


def logo_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(_logo_icon_pixmap(s))
    return ic


@lru_cache(maxsize=16)
def _logo_icon_pixmap(size: int) -> QPixmap:
    from core import paths
    logo_path = paths.assets_dir() / "logo.svg"
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    if logo_path.exists():
        renderer = QSvgRenderer(str(logo_path))
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(p, QRectF(0, 0, size, size))
        p.end()
    return pm
