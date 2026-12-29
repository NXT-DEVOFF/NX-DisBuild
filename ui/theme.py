"""Thème visuel de NX-DisBuild : palette noir & gris, accent indigo, feuille de style Qt."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QWidget

COLORS: dict[str, str] = {
    "bg": "#0A0C10",
    "sidebar": "#0C0F13",
    "topbar": "#0A0C10",
    "surface": "#12161C",
    "surface2": "#171C24",
    "surface3": "#1D232E",
    "surface4": "#252D3B",
    "inset": "#0D1116",
    "border": "#212733",
    "border_soft": "#191E27",
    "border_strong": "#333C4E",
    "text": "#F2F4F8",
    "text2": "#A6AFBF",
    "text3": "#727B8C",
    "text4": "#4E5666",
    "accent": "#6D7CFF",
    "accent_hover": "#8792FF",
    "accent_pressed": "#5865F2",
    "accent_soft": "rgba(109, 124, 255, 0.14)",
    "accent_soft2": "rgba(109, 124, 255, 0.22)",
    "green": "#3FB950",
    "green_soft": "rgba(63, 185, 80, 0.14)",
    "amber": "#E8A33D",
    "amber_soft": "rgba(232, 163, 61, 0.14)",
    "red": "#F0565C",
    "red_soft": "rgba(240, 86, 92, 0.14)",
    "cyan": "#3EC6D0",
    "cyan_soft": "rgba(62, 198, 208, 0.14)",
    "purple": "#A371F7",
    "purple_soft": "rgba(163, 113, 247, 0.14)",
    "pink": "#F472B6",
    "discord": "#5865F2",
}

FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Cascadia Mono"
_UI_FONT_CACHE: dict[tuple[int, int, bool], QFont] = {}


def col(name: str) -> str:
    """Couleur du thème par nom (ou la valeur telle quelle si inconnue)."""
    return COLORS.get(name, name)


def qcolor(name: str, alpha: int | None = None) -> QColor:
    c = QColor(COLORS.get(name, name))
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def font(size: float = 13, weight: int = 500, *, bold: bool = False, italic: bool = False, mono: bool = False) -> QFont:
    """Police de l'interface (Segoe UI), avec poids et taille en pixels."""
    px = int(round(size))
    w = 700 if bold else int(weight)
    key = (px, w, mono)
    if key in _UI_FONT_CACHE:
        return _UI_FONT_CACHE[key]
    f = QFont(MONO_FAMILY if mono else FONT_FAMILY)
    if mono:
        f.setFamilies(["Cascadia Mono", "Consolas", "Courier New"])
    else:
        f.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Inter", "Arial"])
    f.setPixelSize(px)
    f.setWeight(QFont.Weight(w) if w in (100, 200, 300, 400, 500, 600, 700, 800, 900) else QFont.Weight.Medium)
    f.setItalic(italic)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    _UI_FONT_CACHE[key] = f
    return f


def shadow(widget: QWidget, blur: int = 32, y: int = 10, alpha: int = 70) -> QGraphicsDropShadowEffect:
    """Ajoute une ombre portée discrète à un widget."""
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, y)
    eff.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(eff)
    return eff


def refresh_style(widget: QWidget) -> None:
    """Réapplique la feuille de style après un changement de propriété dynamique."""
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
        widget.update()


_QSS_TEMPLATE = """
* { outline: none; }
QWidget { color: @text@; font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", "Arial"; font-size: 13px; }
QMainWindow, QDialog { background: @bg@; }
QToolTip { background: @surface3@; color: @text@; border: 1px solid @border_strong@; padding: 6px 8px; border-radius: 6px; }

/* ---------- Conteneurs ---------- */
QFrame#sidebar { background: @sidebar@; border-right: 1px solid @border_soft@; }
QFrame#topbar { background: @topbar@; border-bottom: 1px solid @border_soft@; }
QFrame#card { background: @surface@; border: 1px solid @border@; border-radius: 14px; }
QFrame#cardFlat { background: @surface@; border: 1px solid @border_soft@; border-radius: 12px; }
QFrame#inset { background: @inset@; border: 1px solid @border_soft@; border-radius: 10px; }
QFrame#insetCard { background: @surface2@; border: 1px solid @border@; border-radius: 10px; }
QFrame#divider { background: @border_soft@; max-height: 1px; min-height: 1px; border: none; }
QFrame#vdivider { background: @border_soft@; max-width: 1px; min-width: 1px; border: none; }
QFrame#hero { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #161C2E, stop:0.55 #11151E, stop:1 #0F1319); border: 1px solid #28304A; border-radius: 16px; }
QFrame#banner { background: rgba(232, 163, 61, 0.10); border: 1px solid rgba(232, 163, 61, 0.35); border-radius: 12px; }
QFrame#bannerInfo { background: rgba(109, 124, 255, 0.10); border: 1px solid rgba(109, 124, 255, 0.30); border-radius: 12px; }

/* ---------- Libellés ---------- */
QLabel { background: transparent; }
QLabel#h1 { font-size: 24px; font-weight: 700; color: @text@; }
QLabel#h2 { font-size: 17px; font-weight: 700; color: @text@; }
QLabel#h3 { font-size: 14px; font-weight: 600; color: @text@; }
QLabel#section { font-size: 11px; font-weight: 700; color: @text3@; letter-spacing: 1px; }
QLabel#muted { color: @text2@; font-size: 12.5px; }
QLabel#small { color: @text3@; font-size: 11.5px; }
QLabel#kpi { font-size: 27px; font-weight: 700; color: @text@; }
QLabel#mono { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 12px; color: @text2@; }
QLabel#brand { font-size: 17px; font-weight: 700; color: @text@; letter-spacing: 0.3px; }
QLabel#brandSub { font-size: 10.5px; color: @text3@; letter-spacing: 1.2px; font-weight: 600; }
QLabel[variant="pillOk"] { background: @green_soft@; color: #74E08E; border: 1px solid rgba(63,185,80,0.32); border-radius: 11px; padding: 3px 10px; font-size: 11.5px; font-weight: 600; }
QLabel[variant="pillWarn"] { background: @amber_soft@; color: #F2BC6B; border: 1px solid rgba(232,163,61,0.34); border-radius: 11px; padding: 3px 10px; font-size: 11.5px; font-weight: 600; }
QLabel[variant="pillErr"] { background: @red_soft@; color: #FF858A; border: 1px solid rgba(240,86,92,0.36); border-radius: 11px; padding: 3px 10px; font-size: 11.5px; font-weight: 600; }
QLabel[variant="pillMuted"] { background: rgba(166,175,191,0.09); color: @text2@; border: 1px solid rgba(166,175,191,0.20); border-radius: 11px; padding: 3px 10px; font-size: 11.5px; font-weight: 600; }
QLabel[variant="pillAccent"] { background: @accent_soft@; color: #B4BCFF; border: 1px solid rgba(109,124,255,0.36); border-radius: 11px; padding: 3px 10px; font-size: 11.5px; font-weight: 600; }
QLabel[variant="pillPurple"] { background: @purple_soft@; color: #C7A6FF; border: 1px solid rgba(163,113,247,0.36); border-radius: 11px; padding: 3px 10px; font-size: 11.5px; font-weight: 600; }
QLabel[variant="pillCyan"] { background: @cyan_soft@; color: #7ADCEC; border: 1px solid rgba(62,198,208,0.34); border-radius: 11px; padding: 3px 10px; font-size: 11.5px; font-weight: 600; }
QLabel[variant="tag"] { background: @surface2@; color: @text2@; border: 1px solid @border@; border-radius: 7px; padding: 2px 8px; font-size: 11px; font-weight: 600; }

/* ---------- Boutons ---------- */
QPushButton { background: @surface2@; color: #E6EAF1; border: 1px solid #2A3242; border-radius: 9px; padding: 8px 14px; font-weight: 600; font-size: 12.5px; }
QPushButton:hover { background: #1E2532; border-color: #3A4458; }
QPushButton:pressed { background: #131820; }
QPushButton:focus { border-color: @accent@; }
QPushButton:disabled { color: #5C6577; background: #11151B; border-color: #1C222C; }
QPushButton[variant="primary"] { background: @accent@; color: #FFFFFF; border: 1px solid #8390FF; }
QPushButton[variant="primary"]:hover { background: @accent_hover@; }
QPushButton[variant="primary"]:pressed { background: @accent_pressed@; }
QPushButton[variant="primary"]:disabled { background: #272D55; color: #8F97CC; border-color: #303769; }
QPushButton[variant="danger"] { background: rgba(240,86,92,0.12); color: #FF858A; border: 1px solid rgba(240,86,92,0.36); }
QPushButton[variant="danger"]:hover { background: rgba(240,86,92,0.22); border-color: @red@; }
QPushButton[variant="danger"]:disabled { color: #7A4A4E; background: #171012; border-color: #2A1A1D; }
QPushButton[variant="dangerSolid"] { background: #DC4C52; color: #FFFFFF; border: 1px solid #F0565C; }
QPushButton[variant="dangerSolid"]:hover { background: #EC5A60; }
QPushButton[variant="success"] { background: @green_soft@; color: #74E08E; border: 1px solid rgba(63,185,80,0.34); }
QPushButton[variant="success"]:hover { background: rgba(63,185,80,0.24); }
QPushButton[variant="ghost"] { background: transparent; border: 1px solid transparent; color: @text2@; padding: 6px 10px; font-weight: 500; }
QPushButton[variant="ghost"]:hover { background: @surface2@; color: @text@; }
QPushButton[variant="chip"] { background: @surface2@; border: 1px solid #262E3C; border-radius: 15px; padding: 6px 13px; font-weight: 500; color: #B9C1D0; }
QPushButton[variant="chip"]:hover { border-color: @accent@; color: @text@; }
QPushButton[variant="chip"]:checked { background: @accent_soft2@; border-color: @accent@; color: #D3D8FF; }
QPushButton[variant="soft"] { background: @accent_soft@; border: 1px solid rgba(109,124,255,0.30); color: #BEC5FF; }
QPushButton[variant="soft"]:hover { background: @accent_soft2@; border-color: @accent@; }
QPushButton[variant="nav"] { background: transparent; border: none; border-radius: 9px; padding: 0px; text-align: left; color: #9AA3B4; font-weight: 500; font-size: 13px; }
QPushButton[variant="nav"]:hover { background: rgba(255,255,255,0.045); color: #E8EBF2; }
QPushButton[variant="nav"][active="true"] { background: rgba(109,124,255,0.13); color: #FFFFFF; font-weight: 600; }
QPushButton[variant="seg"] { background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 6px 12px; color: @text2@; font-weight: 600; }
QPushButton[variant="seg"]:hover { color: @text@; background: rgba(255,255,255,0.04); }
QPushButton[variant="seg"]:checked { background: @surface3@; color: @text@; border-color: @border_strong@; }
QPushButton[variant="link"] { background: transparent; border: none; color: #98A4FF; padding: 2px 4px; font-weight: 600; text-align: left; }
QPushButton[variant="link"]:hover { color: #BAC2FF; text-decoration: underline; }

/* ---------- Champs ---------- */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: @inset@; border: 1px solid #262E3C; border-radius: 9px; padding: 7px 10px; color: @text@;
    selection-background-color: #5865F2; selection-color: #FFFFFF;
}
QLineEdit { min-height: 19px; }
QLineEdit:hover, QPlainTextEdit:hover, QTextEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover { border-color: #344054; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border: 1px solid @accent@; background: #0F141A; }
QLineEdit:disabled, QPlainTextEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled { color: @text3@; background: #0C1015; border-color: #1B212A; }
QLineEdit:read-only { color: @text2@; }
QComboBox { padding-right: 26px; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: none; width: 0; height: 0; border-left: 4px solid transparent; border-right: 4px solid transparent; border-top: 5px solid #8A93A6; margin-right: 10px; }
QComboBox QAbstractItemView { background: #151A22; border: 1px solid @border_strong@; border-radius: 8px; padding: 4px; outline: none; selection-background-color: rgba(109,124,255,0.24); selection-color: #FFFFFF; }
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { width: 18px; background: transparent; border: none; subcontrol-origin: border; }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-position: top right; margin-top: 3px; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-position: bottom right; margin-bottom: 3px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: none; width: 0; height: 0; border-left: 4px solid transparent; border-right: 4px solid transparent; border-bottom: 5px solid #8A93A6; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: none; width: 0; height: 0; border-left: 4px solid transparent; border-right: 4px solid transparent; border-top: 5px solid #8A93A6; }
QSpinBox::up-arrow:disabled, QSpinBox::down-arrow:disabled { border-bottom-color: #3A4252; border-top-color: #3A4252; }

/* ---------- Cases et boutons radio ---------- */
QCheckBox, QRadioButton { spacing: 8px; color: #D8DDE7; background: transparent; }
QCheckBox::indicator { width: 17px; height: 17px; border-radius: 5px; border: 1px solid #39435A; background: @inset@; }
QCheckBox::indicator:hover { border-color: @accent@; }
QCheckBox::indicator:checked { background: @accent@; border-color: @accent@; image: url(@assets@/check.svg); }
QCheckBox::indicator:indeterminate { background: @accent@; border-color: @accent@; image: url(@assets@/dash.svg); }
QCheckBox::indicator:disabled { background: #12161C; border-color: #222833; }
QRadioButton::indicator { width: 17px; height: 17px; border-radius: 9px; border: 1px solid #39435A; background: @inset@; }
QRadioButton::indicator:hover { border-color: @accent@; }
QRadioButton::indicator:checked { border: 5px solid @accent@; background: #FFFFFF; }

/* ---------- Listes, arbres, tableaux ---------- */
QListWidget, QTreeWidget, QTableWidget, QTableView { background: transparent; border: none; outline: none; color: #DCE1EA; alternate-background-color: #10141A; gridline-color: transparent; }
QListWidget::item, QTreeWidget::item { border-radius: 8px; padding: 5px 6px; color: #C9D0DC; }
QListWidget::item:hover, QTreeWidget::item:hover { background: rgba(255,255,255,0.04); }
QListWidget::item:selected, QTreeWidget::item:selected { background: rgba(109,124,255,0.16); color: #FFFFFF; }
QTreeWidget::branch { background: transparent; }
QTableWidget::item { padding: 7px 10px; border-bottom: 1px solid #191E27; }
QTableWidget::item:selected { background: rgba(109,124,255,0.16); color: #FFFFFF; }
QHeaderView { background: transparent; }
QHeaderView::section { background: transparent; color: #7D8698; border: none; border-bottom: 1px solid @border@; padding: 8px 10px; font-weight: 700; font-size: 11px; letter-spacing: 0.4px; }
QTableCornerButton::section { background: transparent; border: none; }

/* ---------- Onglets ---------- */
QTabWidget::pane { border: none; background: transparent; top: -1px; }
QTabBar { background: transparent; }
QTabBar::tab { background: transparent; color: #8892A4; padding: 10px 14px; border: none; border-bottom: 2px solid transparent; font-weight: 600; font-size: 12.5px; }
QTabBar::tab:hover { color: #D7DCE6; }
QTabBar::tab:selected { color: #FFFFFF; border-bottom: 2px solid @accent@; }

/* ---------- Barres de défilement ---------- */
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #2A3242; min-height: 28px; border-radius: 4px; }
QScrollBar::handle:vertical:hover { background: #3B4559; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #2A3242; min-width: 28px; border-radius: 4px; }
QScrollBar::handle:horizontal:hover { background: #3B4559; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* ---------- Progression, curseurs, séparateurs ---------- */
QProgressBar { background: #171C25; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; text-align: center; color: transparent; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #5865F2, stop:1 #8B96FF); border-radius: 4px; }
QSlider::groove:horizontal { height: 5px; background: #1C222D; border-radius: 3px; }
QSlider::sub-page:horizontal { background: @accent@; border-radius: 3px; }
QSlider::handle:horizontal { background: #FFFFFF; width: 15px; height: 15px; margin: -6px 0; border-radius: 7px; border: 3px solid @accent@; }
QSplitter::handle { background: transparent; }
QSplitter::handle:hover { background: rgba(109,124,255,0.25); }

/* ---------- Menus, boîtes de dialogue ---------- */
QMenu { background: #151A22; border: 1px solid @border_strong@; border-radius: 9px; padding: 5px; }
QMenu::item { padding: 7px 24px 7px 10px; border-radius: 6px; color: #DCE1EA; }
QMenu::item:selected { background: rgba(109,124,255,0.18); color: #FFFFFF; }
QMenu::item:disabled { color: @text4@; }
QMenu::separator { height: 1px; background: @border@; margin: 5px 6px; }
QMessageBox { background: #11151B; }
QMessageBox QLabel { color: @text@; }
QDialog { background: #0E1217; }
QGroupBox { border: 1px solid @border@; border-radius: 10px; margin-top: 12px; padding: 12px 10px 8px 10px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; color: @text2@; }
"""


def build_qss() -> str:
    from core import paths
    assets = str(paths.assets_dir()).replace("\\", "/")
    qss = _QSS_TEMPLATE
    for key, value in COLORS.items():
        qss = qss.replace(f"@{key}@", value)
    qss = qss.replace("@assets@", assets)
    return qss


def apply_theme(app: QApplication) -> None:
    """Applique le thème sombre premium à toute l'application."""
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(COLORS["bg"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(COLORS["text"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(COLORS["inset"]))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(COLORS["surface"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(COLORS["text"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(COLORS["surface2"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(COLORS["text"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(COLORS["accent"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(COLORS["surface3"]))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(COLORS["text"]))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(COLORS["text3"]))
    app.setPalette(pal)
    app.setFont(font(13))
    app.setStyleSheet(build_qss())
