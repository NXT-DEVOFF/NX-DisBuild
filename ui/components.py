"""Kit de composants d'interface NX-DisBuild (cartes, boutons, pastilles, dialogues, toasts…)."""
from __future__ import annotations

from typing import Any, Callable, Iterable

from PySide6.QtCore import (
    Property, QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton, QCheckBox, QColorDialog, QDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
    QLayout, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QSpacerItem, QVBoxLayout, QWidget,
)

from ui.icons import icon, pixmap
from ui.theme import COLORS, col as tcol, font, qcolor, refresh_style, shadow

# ---------------------------------------------------------------------------
# Aides de texte
# ---------------------------------------------------------------------------
def label(text: str = "", *, name: str | None = None, size: int | None = None, weight: int | None = None,
          color: str | None = None, wrap: bool = False, bold: bool = False, selectable: bool = False,
          align: Qt.AlignmentFlag | None = None, mono: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    if size or weight or bold or mono:
        lbl.setFont(font(size or 13, weight or 500, bold=bold, mono=mono))
    if color:
        lbl.setStyleSheet(f"color: {tcol(color)};")
    lbl.setWordWrap(wrap)
    if selectable:
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    if align is not None:
        lbl.setAlignment(align)
    return lbl


def h1(text: str) -> QLabel:
    return label(text, name="h1")


def h2(text: str) -> QLabel:
    return label(text, name="h2")


def h3(text: str) -> QLabel:
    return label(text, name="h3")


def muted(text: str, wrap: bool = True) -> QLabel:
    return label(text, name="muted", wrap=wrap)


def small(text: str, wrap: bool = True) -> QLabel:
    return label(text, name="small", wrap=wrap)


class ElidedLabel(QLabel):
    """Étiquette sur une seule ligne : le texte est tronqué avec « … » selon la largeur disponible.

    La politique de taille horizontale « Ignored » évite d'imposer la largeur du texte à la colonne
    ou à la carte qui la contient. Le texte complet reste disponible dans l'infobulle.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None, *, name: str | None = None,
                 size: int | None = None, weight: int | None = None, color: str | None = None,
                 bold: bool = False, mono: bool = False):
        super().__init__(parent)
        if name:
            self.setObjectName(name)
        if size or weight or bold or mono:
            self.setFont(font(size or 13, weight or 500, bold=bold, mono=mono))
        if color:
            self.setStyleSheet(f"color: {tcol(color)};")
        self._full_text = str(text or "")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._elide()

    def setText(self, text: str) -> None:  # type: ignore[override]
        self._full_text = str(text or "")
        self._elide()

    def _elide(self) -> None:
        if not hasattr(self, "_full_text"):
            return
        width = self.contentsRect().width()
        if width <= 1:
            shown = self._full_text
        else:
            shown = self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, max(0, width))
        QLabel.setText(self, shown)
        self.setToolTip(self._full_text if shown != self._full_text else "")

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange, QEvent.Type.Polish):
            self._elide()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def sizeHint(self) -> QSize:
        return QSize(self.fontMetrics().horizontalAdvance(self._full_text) + 2, super().sizeHint().height())


def section_label(text: str) -> QLabel:
    return label(text.upper(), name="section")


# ---------------------------------------------------------------------------
# Aides de mise en page
# ---------------------------------------------------------------------------
def row(*items: Any, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QWidget:
    """Ligne horizontale : widgets, layouts, entiers (étirement) ou None (étirement 1)."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for it in items:
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addStretch(it)
        elif isinstance(it, QLayout):
            lay.addLayout(it)
        elif isinstance(it, QWidget):
            lay.addWidget(it)
    return w


def col(*items: Any, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for it in items:
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addStretch(it)
        elif isinstance(it, QLayout):
            lay.addLayout(it)
        elif isinstance(it, QWidget):
            lay.addWidget(it)
    return w


def clear_layout(layout: QLayout) -> None:
    """Vide un layout et détruit ses widgets."""
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


class FlowLayout(QLayout):
    """Layout qui place les widgets en ligne et passe à la ligne suivante (chips, cartes)."""

    def __init__(self, parent: QWidget | None = None, margin: int = 0, h_spacing: int = 10, v_spacing: int = 10):
        super().__init__(parent)
        self._items: list[Any] = []
        self._h = h_spacing
        self._v = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item: Any) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> Any:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> Any:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        x = rect.x() + m.left()
        y = rect.y() + m.top()
        right = rect.right() - m.right()
        line_h = 0
        for item in self._items:
            hint = item.sizeHint()
            w, h = hint.width(), hint.height()
            if x + w > right + 1 and line_h > 0:
                x = rect.x() + m.left()
                y += line_h + self._v
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += w + self._h
            line_h = max(line_h, h)
        return y + line_h + m.bottom() - rect.y()


# ---------------------------------------------------------------------------
# Cartes et conteneurs
# ---------------------------------------------------------------------------
class Card(QFrame):
    """Carte de contenu (fond surface, bordure fine, coins arrondis)."""

    def __init__(self, parent: QWidget | None = None, *, padding: int = 18, spacing: int = 10, variant: str = "card"):
        super().__init__(parent)
        self.setObjectName(variant)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(padding, padding, padding, padding)
        self.lay.setSpacing(spacing)

    def add(self, item: Any) -> Any:
        if isinstance(item, QLayout):
            self.lay.addLayout(item)
        elif isinstance(item, QWidget):
            self.lay.addWidget(item)
        elif item is None:
            self.lay.addStretch(1)
        elif isinstance(item, int):
            self.lay.addStretch(item)
        return item

    def add_row(self, *items: Any, spacing: int = 8) -> QWidget:
        w = row(*items, spacing=spacing)
        self.lay.addWidget(w)
        return w

    def add_title(self, text: str, icon_name: str | None = None, *, hint: str | None = None, icon_color: str = COLORS["accent"]) -> QWidget:
        parts: list[Any] = []
        if icon_name:
            ic = QLabel()
            ic.setPixmap(pixmap(icon_name, icon_color, 17))
            ic.setFixedSize(20, 20)
            parts.append(ic)
        parts.append(h3(text))
        if hint:
            parts.append(muted(hint, wrap=False))
        parts.append(None)
        w = row(*parts, spacing=8)
        self.lay.addWidget(w)
        return w


class HLine(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("divider")
        self.setFixedHeight(1)


class VLine(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("vdivider")
        self.setFixedWidth(1)


class ScrollArea(QScrollArea):
    """Zone défilante verticale transparente avec un layout `body`."""

    def __init__(self, parent: QWidget | None = None, *, spacing: int = 14, margins: tuple[int, int, int, int] = (0, 0, 6, 0)):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        inner = QWidget()
        inner.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)
        self.body.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setWidget(inner)
        self.viewport().setAutoFillBackground(False)

    def add(self, item: Any) -> Any:
        if isinstance(item, QLayout):
            self.body.addLayout(item)
        elif isinstance(item, QWidget):
            self.body.addWidget(item)
        elif item is None:
            self.body.addStretch(1)
        return item

    def addLayout(self, layout: QLayout) -> None:  # noqa: N802 (alias pratique)
        self.body.addLayout(layout)

    def addStretch(self, stretch: int = 0) -> None:  # noqa: N802 (alias pratique)
        self.body.addStretch(stretch)

    def addWidget(self, widget: QWidget, stretch: int = 0) -> None:  # noqa: N802 (alias pratique)
        self.body.addWidget(widget, stretch)

    def clear(self) -> None:
        clear_layout(self.body)


def scroll_wrap(widget: QWidget, margins: tuple[int, int, int, int] = (0, 0, 6, 0)) -> ScrollArea:
    sa = ScrollArea(margins=margins)
    sa.add(widget)
    return sa


# ---------------------------------------------------------------------------
# Boutons
# ---------------------------------------------------------------------------
_ICON_COLORS = {
    None: COLORS["text2"], "primary": "#FFFFFF", "danger": "#FF858A", "dangerSolid": "#FFFFFF",
    "success": "#74E08E", "soft": "#BEC5FF", "ghost": COLORS["text2"], "chip": "#B9C1D0", "nav": COLORS["text2"],
    "link": "#98A4FF",
}


def btn(text: str = "", icon_name: str | None = None, variant: str | None = None, *, size: str = "md",
        tooltip: str | None = None, icon_color: str | None = None, on_click: Callable | None = None,
        checkable: bool = False, icon_size: int | None = None) -> QPushButton:
    """Bouton stylé. size ∈ {'xs', 'sm', 'md', 'lg'} ; variant ∈ {'primary','danger','ghost','soft','chip'…}."""
    b = QPushButton(text)
    if variant:
        b.setProperty("variant", variant)
    b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    if icon_name:
        isz = icon_size or {"xs": 13, "sm": 14, "md": 15, "lg": 17}.get(size, 15)
        b.setIcon(icon(icon_name, icon_color or _ICON_COLORS.get(variant, COLORS["text2"]), isz))
        b.setIconSize(QSize(isz, isz))
    if size == "xs":
        b.setStyleSheet("padding: 3px 8px; font-size: 11.5px; border-radius: 7px;")
    elif size == "sm":
        b.setStyleSheet("padding: 5px 10px; font-size: 12px; border-radius: 8px;")
    elif size == "lg":
        b.setStyleSheet("padding: 11px 20px; font-size: 13.5px; border-radius: 11px;")
    if checkable:
        b.setCheckable(True)
    if tooltip:
        b.setToolTip(tooltip)
    if on_click:
        _connect_click(b, on_click)
    return b


def _connect_click(b: QPushButton, on_click: Callable) -> None:
    """Branche un clic sur `on_click` sans lui transmettre le booléen « coché » du signal clicked.

    Sans ce relais, un callback comme `lambda k=cle: ...` recevrait False à la place de `k`.
    """
    b.clicked.connect(lambda _checked=False, fn=on_click: fn())


def icon_button(icon_name: str, tooltip: str = "", *, variant: str | None = "ghost", size: int = 32, icon_size: int = 16,
                color: str | None = None, on_click: Callable | None = None) -> QPushButton:
    b = QPushButton()
    b.setProperty("variant", variant or "ghost")
    b.setIcon(icon(icon_name, color or _ICON_COLORS.get(variant, COLORS["text2"]), icon_size))
    b.setIconSize(QSize(icon_size, icon_size))
    b.setFixedSize(size, size)
    b.setStyleSheet("padding: 0px;")
    b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    if tooltip:
        b.setToolTip(tooltip)
    if on_click:
        _connect_click(b, on_click)
    return b


class Pill(QLabel):
    """Pastille d'état colorée."""

    KINDS = {
        "ok": ("pillOk", "#74E08E"), "warn": ("pillWarn", "#F2BC6B"), "err": ("pillErr", "#FF858A"),
        "muted": ("pillMuted", COLORS["text2"]), "accent": ("pillAccent", "#B4BCFF"),
        "purple": ("pillPurple", "#C7A6FF"), "cyan": ("pillCyan", "#7ADCEC"),
    }

    def __init__(self, text: str = "", kind: str = "muted", icon_name: str | None = None):
        super().__init__()
        self._icon_name = icon_name
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(25)
        self.set(text, kind, icon_name)

    def set(self, text: str, kind: str = "muted", icon_name: str | None = "keep") -> None:
        if icon_name != "keep":
            self._icon_name = icon_name
        variant, color = self.KINDS.get(kind, self.KINDS["muted"])
        self.setProperty("variant", variant)
        if self._icon_name:
            self.setPixmap(pixmap(self._icon_name, color, 11))
            self.setText("  " + text)
        else:
            self.setText(text)
        refresh_style(self)


class IconTile(QFrame):
    """Pastille carrée colorée contenant une icône."""

    def __init__(self, icon_name: str, color: str = COLORS["accent"], size: int = 42, icon_size: int = 20, alpha: float = 0.14):
        super().__init__()
        self.setFixedSize(size, size)
        c = QColor(tcol(color))
        bg = f"rgba({c.red()}, {c.green()}, {c.blue()}, {alpha})"
        self.setStyleSheet(f"background: {bg}; border: 1px solid rgba({c.red()}, {c.green()}, {c.blue()}, 0.28); border-radius: {int(size * 0.28)}px;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel()
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setPixmap(pixmap(icon_name, color, icon_size))
        lay.addWidget(lbl)


class StatCard(QFrame):
    """Carte de statistique (icône, valeur, libellé, détail)."""

    def __init__(self, icon_name: str, title: str, value: str = "0", sub: str = "", color: str = COLORS["accent"]):
        super().__init__()
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(14)
        self.tile = IconTile(icon_name, color, 46, 22)
        lay.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignTop)
        colv = QVBoxLayout()
        colv.setSpacing(1)
        self.value_lbl = label(value, name="kpi")
        # Les libellés passent à la ligne : la rangée de statistiques reste dans la largeur de la page.
        self.title_lbl = label(title, name="muted", wrap=True)
        self.sub_lbl = label(sub, name="small", wrap=True)
        colv.addWidget(self.value_lbl)
        colv.addWidget(self.title_lbl)
        if sub:
            colv.addWidget(self.sub_lbl)
        lay.addLayout(colv, 1)

    def set_value(self, value: str, sub: str | None = None) -> None:
        self.value_lbl.setText(value)
        if sub is not None:
            self.sub_lbl.setText(sub)


class PageHeader(QWidget):
    """En-tête de page : titre, sous-titre et boutons d'action à droite."""

    def __init__(self, title: str, subtitle: str = "", actions: Iterable[QWidget] | None = None):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(3)
        self.title_lbl = h1(title)
        left.addWidget(self.title_lbl)
        self.sub_lbl = muted(subtitle)
        if subtitle:
            left.addWidget(self.sub_lbl)
        lay.addLayout(left, 1)
        self.actions_lay = QHBoxLayout()
        self.actions_lay.setSpacing(8)
        self.actions_lay.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        lay.addLayout(self.actions_lay)
        for a in actions or []:
            self.add_action(a)

    def add_action(self, widget: QWidget) -> QWidget:
        self.actions_lay.addWidget(widget)
        return widget

    def set_subtitle(self, text: str) -> None:
        self.sub_lbl.setText(text)


class SearchBar(QLineEdit):
    def __init__(self, placeholder: str = "Rechercher…", parent: QWidget | None = None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.addAction(icon("search", COLORS["text3"], 15), QLineEdit.ActionPosition.LeadingPosition)
        self.setMinimumHeight(34)


class Switch(QAbstractButton):
    """Interrupteur animé (case à bascule moderne)."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedSize(42, 24)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._offset = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, v: float) -> None:
        self._offset = float(v)
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self) -> QSize:
        return QSize(42, 24)

    def paintEvent(self, event: Any) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track = QColor(COLORS["accent"]) if self.isChecked() else QColor("#2B3343")
        if not self.isEnabled():
            track.setAlpha(100)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 12, 12)
        knob = self.height() - 6
        x = 3 + self._offset * (self.width() - knob - 6)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, 3, knob, knob))
        p.end()


class ColorButton(QPushButton):
    """Bouton d'édition de couleur : pastille + code hexadécimal."""

    colorChanged = Signal(str)

    def __init__(self, color: str = "#99AAB5", parent: QWidget | None = None):
        super().__init__(parent)
        self._color = "#99AAB5"
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMinimumHeight(34)
        self.setStyleSheet("text-align: left; padding: 6px 10px;")
        self.clicked.connect(self._pick)
        self.set_color(color, emit=False)

    def color(self) -> str:
        return self._color

    def set_color(self, color: str, emit: bool = False) -> None:
        from core.plan import normalize_color
        c = normalize_color(color, "#99AAB5") or "#99AAB5"
        self._color = c
        pm = QPixmap(18, 18)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor("#3A4356"), 1))
        p.setBrush(QColor(c))
        p.drawRoundedRect(QRectF(1, 1, 16, 16), 5, 5)
        p.end()
        self.setIcon(pm)
        self.setIconSize(QSize(18, 18))
        self.setText(f"  {c}")
        if emit:
            self.colorChanged.emit(c)

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self._color), self, "Choisir une couleur")
        if c.isValid():
            self.set_color(c.name().upper(), emit=True)


# ---------------------------------------------------------------------------
# États vides
# ---------------------------------------------------------------------------
class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str = "", action: QWidget | None = None, color: str = COLORS["accent"]):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 30, 24, 30)
        lay.setSpacing(10)
        lay.addStretch(1)
        tile = IconTile(icon_name, color, 58, 26, 0.12)
        lay.addWidget(tile, 0, Qt.AlignmentFlag.AlignHCenter)
        t = h3(title)
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t, 0, Qt.AlignmentFlag.AlignHCenter)
        if text:
            m = muted(text)
            m.setAlignment(Qt.AlignmentFlag.AlignCenter)
            m.setMaximumWidth(460)
            # Un QLabel à retour à la ligne ajouté avec un alignement dans une colonne reçoit une hauteur
            # trop petite (texte qui se chevauche) : on le centre via une ligne avec étirements.
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(0)
            line.addStretch(1)
            line.addWidget(m)
            line.addStretch(1)
            lay.addLayout(line)
        if action is not None:
            lay.addSpacing(6)
            lay.addWidget(action, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)


# ---------------------------------------------------------------------------
# Notifications éphémères (toasts)
# ---------------------------------------------------------------------------
_TOAST_COLORS = {
    "info": (COLORS["accent"], "#B4BCFF", "info"),
    "success": (COLORS["green"], "#74E08E", "check"),
    "warning": (COLORS["amber"], "#F2BC6B", "warning"),
    "error": (COLORS["red"], "#FF858A", "x"),
}


class Toast(QFrame):
    def __init__(self, parent: QWidget, text: str, kind: str = "info", duration: int = 4200):
        super().__init__(parent)
        self._dur = duration
        accent, text_color, ic = _TOAST_COLORS.get(kind, _TOAST_COLORS["info"])
        c = QColor(accent)
        self.setStyleSheet(
            f"QFrame {{ background: #161B24; border: 1px solid rgba({c.red()}, {c.green()}, {c.blue()}, 0.55); border-radius: 12px; }}"
            "QLabel { border: none; background: transparent; }"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 11, 10, 11)
        lay.setSpacing(10)
        ic_lbl = QLabel()
        ic_lbl.setPixmap(pixmap(ic, accent, 16))
        ic_lbl.setFixedSize(18, 18)
        lay.addWidget(ic_lbl)
        self.text_lbl = QLabel(text[:400])
        self.text_lbl.setWordWrap(True)
        self.text_lbl.setMaximumWidth(400)
        self.text_lbl.setFont(font(12.5, 500))
        self.text_lbl.setStyleSheet(f"color: {text_color};")
        lay.addWidget(self.text_lbl, 1)
        close = QPushButton("✕")
        close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        close.setFixedSize(22, 22)
        close.setStyleSheet("QPushButton { background: transparent; border: none; color: #8A93A6; padding: 0; font-size: 12px; } QPushButton:hover { color: #FFFFFF; }")
        close.clicked.connect(self.dismiss)
        lay.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        self.adjustSize()
        shadow(self, 34, 10, 110)
        self._closed = False

    def dismiss(self) -> None:
        if self._closed:
            return
        self._closed = True
        toasts = getattr(self.parent(), "_active_toasts", [])
        if self in toasts:
            toasts.remove(self)
        self.hide()
        self.deleteLater()
        if self.parent() is not None:
            reposition_toasts(self.parent())


def show_toast(window: QWidget, text: str, kind: str = "info", duration: int = 4200) -> None:
    """Affiche une notification en bas à droite de la fenêtre principale."""
    if window is None:
        return
    toasts: list[Toast] = getattr(window, "_active_toasts", None)
    if toasts is None:
        toasts = []
        window._active_toasts = toasts  # type: ignore[attr-defined]
    # Limite à 3 notifications visibles
    while len(toasts) >= 3:
        old = toasts[0]
        old._closed = True
        toasts.pop(0)
        old.hide()
        old.deleteLater()
    toast = Toast(window, text, kind, duration)
    toasts.append(toast)
    toast.show()
    toast.raise_()
    reposition_toasts(window)
    QTimer.singleShot(duration, toast.dismiss)


def reposition_toasts(window: QWidget) -> None:
    toasts: list[Toast] = getattr(window, "_active_toasts", [])
    toasts = [t for t in toasts if not t._closed]
    y = window.height() - 26
    for t in reversed(toasts):
        t.adjustSize()
        w = min(t.width(), 480)
        x = window.width() - w - 26
        y -= t.height()
        t.move(max(10, x), max(10, y))
        y -= 10


# ---------------------------------------------------------------------------
# Dialogues
# ---------------------------------------------------------------------------
class AppDialog(QDialog):
    """Boîte de dialogue sans cadre, sombre et arrondie, avec en-tête et pied de page."""

    def __init__(self, parent: QWidget | None = None, title: str = "", *, icon_name: str | None = None,
                 width: int = 540, height: int | None = None, icon_color: str = COLORS["accent"]):
        super().__init__(parent)
        self.setWindowTitle(title or "NX-DisBuild")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self._drag_pos: QPoint | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        self.shell = QFrame(self)
        self.shell.setObjectName("dialogShell")
        self.shell.setStyleSheet("QFrame#dialogShell { background: #10141A; border: 1px solid #2C3546; border-radius: 16px; }")
        shadow(self.shell, 46, 10, 170)
        outer.addWidget(self.shell)
        self.root = QVBoxLayout(self.shell)
        self.root.setContentsMargins(22, 18, 22, 20)
        self.root.setSpacing(14)
        self.header = QHBoxLayout()
        self.header.setSpacing(10)
        if icon_name:
            tile = IconTile(icon_name, icon_color, 34, 17)
            self.header.addWidget(tile)
        self.title_lbl = h2(title)
        self.header.addWidget(self.title_lbl)
        self.header.addStretch(1)
        close = icon_button("x", "Fermer", variant="ghost", size=30, icon_size=15)
        close.clicked.connect(self.reject)
        self.header.addWidget(close)
        self.root.addLayout(self.header)
        self.body = QVBoxLayout()
        self.body.setSpacing(12)
        self.root.addLayout(self.body, 1)
        self.footer = QHBoxLayout()
        self.footer.setSpacing(8)
        self.root.addLayout(self.footer)
        self._footer_ready = False
        self._fixed_width = width
        self.setFixedWidth(width + 32)
        if height:
            self.setFixedHeight(height + 32)

    def add(self, item: Any) -> Any:
        if isinstance(item, QLayout):
            self.body.addLayout(item)
        elif isinstance(item, QWidget):
            self.body.addWidget(item)
        elif item is None:
            self.body.addStretch(1)
        return item

    def add_text(self, text: str, *, muted_style: bool = False) -> QLabel:
        lbl = label(text, name="muted" if muted_style else None, wrap=True, size=13, color=None if not muted_style else COLORS["text2"])
        self.body.addWidget(lbl)
        return lbl

    def add_footer(self, text: str, variant: str | None = None, *, icon_name: str | None = None, on_click: Callable | None = None,
                   default: bool = False, close_after: bool = True) -> QPushButton:
        if not self._footer_ready:
            self.footer.addStretch(1)
            self._footer_ready = True
        b = btn(text, icon_name, variant)
        if default:
            b.setDefault(True)

        def _wrapped() -> None:
            if on_click:
                on_click()
            if close_after:
                self.accept()
        b.clicked.connect(_wrapped)
        self.footer.addWidget(b)
        return b

    def finish(self) -> None:
        self.adjustSize()
        self.setFixedWidth(self._fixed_width + 32)

    # Déplacement par l'en-tête
    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 84:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        parent = self.parentWidget()
        if parent is not None:
            pg = parent.window().geometry()
            self.move(pg.center().x() - self.width() // 2, pg.center().y() - self.height() // 2)
        self.raise_()
        self.activateWindow()


class ConfirmDialog(AppDialog):
    def __init__(self, parent: QWidget | None, title: str, message: str, *, confirm_label: str = "Confirmer",
                 cancel_label: str = "Annuler", danger: bool = False, icon_name: str = "warning",
                 details: str | None = None, checkbox_text: str | None = None, checkbox_checked: bool = False):
        super().__init__(parent, title, icon_name=icon_name, width=500,
                         icon_color=COLORS["red"] if danger else COLORS["accent"])
        self.confirmed = False
        self.checkbox: QCheckBox | None = None
        self.add_text(message)
        if details:
            box = QFrame()
            box.setObjectName("inset")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 10)
            bl.addWidget(label(details, wrap=True, size=12.5, color=COLORS["text2"], selectable=True))
            self.body.addWidget(box)
        if checkbox_text:
            self.checkbox = QCheckBox(checkbox_text)
            self.checkbox.setChecked(checkbox_checked)
            self.body.addWidget(self.checkbox)
        self.add_footer(cancel_label, "ghost", close_after=False, on_click=self.reject)
        self.add_footer(confirm_label, "dangerSolid" if danger else "primary", default=True, on_click=self._accept)

    def _accept(self) -> None:
        self.confirmed = True
        self.accept()


def confirm(parent: QWidget | None, title: str, message: str, *, confirm_label: str = "Confirmer", danger: bool = False,
            details: str | None = None, icon_name: str | None = None, checkbox_text: str | None = None,
            checkbox_checked: bool = False) -> bool:
    dlg = ConfirmDialog(parent, title, message, confirm_label=confirm_label, danger=danger, details=details,
                        icon_name=icon_name or ("warning" if danger else "info"), checkbox_text=checkbox_text,
                        checkbox_checked=checkbox_checked)
    dlg.exec()
    return dlg.confirmed


def confirm_option(parent: QWidget | None, title: str, message: str, *, confirm_label: str = "Confirmer", danger: bool = False,
                   details: str | None = None, checkbox_text: str = "", checkbox_checked: bool = False) -> tuple[bool, bool]:
    dlg = ConfirmDialog(parent, title, message, confirm_label=confirm_label, danger=danger, details=details,
                        icon_name="warning" if danger else "info", checkbox_text=checkbox_text, checkbox_checked=checkbox_checked)
    dlg.exec()
    return dlg.confirmed, bool(dlg.checkbox and dlg.checkbox.isChecked())


def alert(parent: QWidget | None, title: str, message: str, *, kind: str = "info", details: str | None = None) -> None:
    icon_map = {"info": ("info", COLORS["accent"]), "success": ("check", COLORS["green"]), "warning": ("warning", COLORS["amber"]), "error": ("x", COLORS["red"])}
    ic, cc = icon_map.get(kind, icon_map["info"])
    dlg = AppDialog(parent, title, icon_name=ic, width=480, icon_color=cc)
    dlg.add_text(message)
    if details:
        box = QFrame()
        box.setObjectName("inset")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.addWidget(label(details, wrap=True, size=12.5, color=COLORS["text2"], selectable=True))
        dlg.body.addWidget(box)
    dlg.add_footer("Fermer", "primary", default=True)
    dlg.exec()


def prompt_text(parent: QWidget | None, title: str, prompt: str, *, default: str = "", placeholder: str = "",
                confirm_label: str = "Valider", icon_name: str = "edit") -> str | None:
    dlg = AppDialog(parent, title, icon_name=icon_name, width=470)
    result: dict[str, str | None] = {"value": None}
    dlg.add_text(prompt, muted_style=True)
    edit = QLineEdit(default)
    edit.setPlaceholderText(placeholder)
    edit.setMinimumHeight(36)
    dlg.body.addWidget(edit)

    def _ok() -> None:
        result["value"] = edit.text().strip()
    dlg.add_footer("Annuler", "ghost", close_after=False, on_click=dlg.reject)
    dlg.add_footer(confirm_label, "primary", default=True, on_click=_ok)

    def _submit() -> None:
        _ok()
        dlg.accept()

    edit.returnPressed.connect(_submit)
    dlg.finish()
    edit.setFocus()
    dlg.exec()
    return result["value"]


class TextPromptDialog(AppDialog):
    """Dialogue avec plusieurs champs (clé → valeur)."""

    def __init__(self, parent: QWidget | None, title: str, fields: list[dict[str, Any]], *, icon_name: str = "edit",
                 confirm_label: str = "Valider", width: int = 500, intro: str | None = None):
        super().__init__(parent, title, icon_name=icon_name, width=width)
        self.values: dict[str, str] = {}
        self._widgets: dict[str, Any] = {}
        if intro:
            self.add_text(intro, muted_style=True)
        for f in fields:
            lbl = label(f.get("label", f["key"]), size=12.5, weight=600, color=COLORS["text2"])
            self.body.addWidget(lbl)
            kind = f.get("type", "text")
            default = f.get("default", "")
            if kind == "textarea":
                from PySide6.QtWidgets import QPlainTextEdit
                w = QPlainTextEdit(str(default))
                w.setPlaceholderText(f.get("placeholder", ""))
                w.setFixedHeight(f.get("height", 96))
            elif kind == "combo":
                from PySide6.QtWidgets import QComboBox
                w = QComboBox()
                for opt in f.get("options", []):
                    w.addItem(opt if isinstance(opt, str) else opt[0], None if isinstance(opt, str) else opt[1])
                if default:
                    idx = w.findText(str(default))
                    if idx >= 0:
                        w.setCurrentIndex(idx)
            else:
                w = QLineEdit(str(default))
                w.setPlaceholderText(f.get("placeholder", ""))
                if kind == "password":
                    w.setEchoMode(QLineEdit.EchoMode.Password)
                w.setMinimumHeight(36)
            self._widgets[f["key"]] = w
            self.body.addWidget(w)
        self.add_footer("Annuler", "ghost", close_after=False, on_click=self.reject)
        self.add_footer(confirm_label, "primary", default=True, on_click=self._collect)
        self.finish()

    def _collect(self) -> None:
        from PySide6.QtWidgets import QComboBox, QPlainTextEdit
        for key, w in self._widgets.items():
            if isinstance(w, QComboBox):
                self.values[key] = str(w.currentData() if w.currentData() is not None else w.currentText())
            elif isinstance(w, QPlainTextEdit):
                self.values[key] = w.toPlainText().strip()
            else:
                self.values[key] = w.text().strip()
