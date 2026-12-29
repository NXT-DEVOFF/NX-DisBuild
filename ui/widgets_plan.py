"""Widgets d'édition et de prévisualisation des plans de serveur (permissions, messages, aperçu Discord)."""
from __future__ import annotations

import html
import re
from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSizePolicy, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from core.permissions import (
    EVERYONE, PERMISSION_BY_KEY, PERMISSIONS, PERM_GROUPS, PRESETS, get_overwrite, overwrite_summary,
    permissions_in_group, set_overwrite,
)
from core.plan import CONTENT_KIND_LABELS, find_channel
from generators.content import content_to_messages, ticket_panel_message
from ui.components import (
    AppDialog, ElidedLabel, Pill, ScrollArea, btn, h3, icon_button, label, muted, row, section_label, small,
)
from ui.icons import icon, pixmap
from ui.theme import COLORS, font, refresh_style


# ---------------------------------------------------------------------------
# Markdown minimal → HTML (pour les aperçus d'embeds)
# ---------------------------------------------------------------------------
def md_to_html(text: str) -> str:
    s = html.escape(text or "")
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s, flags=re.S)
    s = re.sub(r"__(.+?)__", r"<u>\1</u>", s, flags=re.S)
    s = re.sub(r"~~(.+?)~~", r"<s>\1</s>", s, flags=re.S)
    s = re.sub(r"(?<![\*\w])\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", s)
    s = re.sub(r"`([^`\n]+)`", r"<span style='background-color:#1E1F22; color:#E3E5E8;'>&nbsp;\1&nbsp;</span>", s)
    return s.replace("\n", "<br>")


def role_color_pixmap(color: str, size: int = 12) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color if color and color.startswith("#") else "#99AAB5"))
    p.drawEllipse(1, 1, size * 2 - 2, size * 2 - 2)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


# ---------------------------------------------------------------------------
# Liste de permissions à cases (éditeur de permissions d'un rôle)
# ---------------------------------------------------------------------------
class PermissionChecklist(QWidget):
    """Liste groupée des permissions d'un rôle, avec filtre et préréglages."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None, *, confirm_cb: Callable[[str], bool] | None = None):
        super().__init__(parent)
        self._role: dict[str, Any] | None = None
        self._confirm_cb = confirm_cb
        self._boxes: dict[str, QCheckBox] = {}
        self._group_widgets: list[tuple[str, QWidget, QLabel]] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filtrer les permissions…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search", COLORS["text3"], 14), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._apply_filter)
        top.addWidget(self.search, 1)
        self.preset_btn = btn("Préréglages", "sliders", size="sm")
        menu = QMenu(self.preset_btn)
        for name in PRESETS:
            act = menu.addAction(name)
            act.triggered.connect(lambda checked=False, n=name: self._apply_preset(n))
        self.preset_btn.setMenu(menu)
        top.addWidget(self.preset_btn)
        self.clear_btn = btn("Tout retirer", "x", size="sm", on_click=lambda: self._apply_preset("Aucune"))
        top.addWidget(self.clear_btn)
        root.addLayout(top)

        self.scroll = ScrollArea(spacing=10)
        self._content = QWidget()
        self._content_lay = QVBoxLayout(self._content)
        self._content_lay.setContentsMargins(0, 2, 6, 2)
        self._content_lay.setSpacing(8)
        for group in PERM_GROUPS:
            head = section_label(group)
            holder = QFrame()
            holder.setObjectName("inset")
            gl = QVBoxLayout(holder)
            gl.setContentsMargins(12, 8, 12, 8)
            gl.setSpacing(2)
            for p in permissions_in_group(group):
                cb = QCheckBox(p["label"])
                cb.setToolTip(p["desc"])
                cb.setFont(font(12.5, 500))
                if p["danger"] >= 3:
                    cb.setStyleSheet("color: #F2BC6B; font-weight: 600;")
                cb.toggled.connect(lambda checked, k=p["key"]: self._on_toggle(k, checked))
                self._boxes[p["key"]] = cb
                gl.addWidget(cb)
            self._group_widgets.append((group, holder, head))
            self._content_lay.addWidget(head)
            self._content_lay.addWidget(holder)
        self._content_lay.addStretch(1)
        self.scroll.add(self._content)
        root.addWidget(self.scroll, 1)
        self.set_role(None)

    def set_role(self, role: dict[str, Any] | None) -> None:
        self._role = role
        enabled = role is not None
        self.search.setEnabled(role is not None)
        self.preset_btn.setEnabled(enabled)
        self.clear_btn.setEnabled(enabled)
        self.refresh()

    def refresh(self) -> None:
        role = self._role
        for key, cb in self._boxes.items():
            cb.blockSignals(True)
            cb.setChecked(bool(role and (role.get("permissions") or {}).get(key)))
            cb.setEnabled(role is not None)
            cb.blockSignals(False)

    def _on_toggle(self, key: str, checked: bool) -> None:
        role = self._role
        if role is None:
            return
        info = PERMISSION_BY_KEY.get(key, {})
        if checked and info.get("danger", 0) >= 2 and self._confirm_cb is not None:
            if not self._confirm_cb(key):
                cb = self._boxes[key]
                cb.blockSignals(True)
                cb.setChecked(False)
                cb.blockSignals(False)
                return
        perms = role.setdefault("permissions", {})
        if checked:
            perms[key] = True
        else:
            perms.pop(key, None)
        self.changed.emit()

    def _apply_preset(self, name: str) -> None:
        role = self._role
        if role is None:
            return
        perms_list = list(PRESETS.get(name, []))
        if self._confirm_cb is not None:
            for key in list(perms_list):
                info = PERMISSION_BY_KEY.get(key, {})
                if info.get("danger", 0) >= 2 and not self._confirm_cb(key):
                    perms_list.remove(key)
        role["permissions"] = {k: True for k in perms_list}
        self.refresh()
        self.changed.emit()

    def _apply_filter(self, text: str) -> None:
        q = (text or "").strip().lower()
        for group, holder, head in self._group_widgets:
            any_visible = False
            lay = holder.layout()
            for i in range(lay.count()):
                w = lay.itemAt(i).widget()
                if isinstance(w, QCheckBox):
                    key = next((k for k, b in self._boxes.items() if b is w), "")
                    info = PERMISSION_BY_KEY.get(key, {})
                    match = not q or q in info.get("label", "").lower() or q in info.get("desc", "").lower() or q in key.lower()
                    w.setVisible(match)
                    any_visible = any_visible or match
            holder.setVisible(any_visible)
            head.setVisible(any_visible)


# ---------------------------------------------------------------------------
# Dialogue de modification d'une surcharge (salle/catégorie × rôle)
# ---------------------------------------------------------------------------
class OverwriteDialog(AppDialog):
    """Matrice tri-état : ✓ Autoriser · — Refuser · ○ Hériter."""

    def __init__(self, parent: QWidget | None, plan: dict[str, Any], container: dict[str, Any], target: str,
                 container_label: str, role_label: str):
        super().__init__(parent, f"Permissions de « {role_label} »", icon_name="shield", width=640, icon_color=COLORS["accent"])
        self.plan = plan
        self.container = container
        self.target = target
        self._boxes: dict[str, QCheckBox] = {}
        self._group_widgets: list[tuple[QWidget, QLabel]] = []
        self.add_text(f"Accès de « {role_label} » dans {container_label}. Les permissions non modifiées héritent des niveaux supérieurs.", muted_style=True)

        legend = row(
            label("✓ Autoriser", size=12, weight=600, color="#74E08E", wrap=False),
            label("— Refuser", size=12, weight=600, color="#FF858A", wrap=False),
            label("○ Hériter", size=12, weight=600, color=COLORS["text2"], wrap=False),
            None,
            spacing=16,
        )
        self.body.addWidget(legend)

        presets = QHBoxLayout()
        presets.setSpacing(6)
        for text, icon_name, handler in (
            ("Accès complet", "check", lambda: self._preset("full")),
            ("Lecture seule", "eye", lambda: self._preset("read")),
            ("Aucun accès", "lock", lambda: self._preset("none")),
            ("Réinitialiser", "undo", lambda: self._preset("reset")),
        ):
            presets.addWidget(btn(text, icon_name, size="sm", on_click=handler))
        presets.addStretch(1)
        self.body.addLayout(presets)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Filtrer les permissions…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search", COLORS["text3"], 14), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._filter)
        self.body.addWidget(self.search)

        self.scroll = ScrollArea(spacing=8)
        self.scroll.setMinimumHeight(340)
        self.scroll.setMaximumHeight(380)
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 6, 0)
        cl.setSpacing(8)
        for group in PERM_GROUPS:
            head = section_label(group)
            holder = QFrame()
            holder.setObjectName("inset")
            gl = QVBoxLayout(holder)
            gl.setContentsMargins(12, 8, 12, 8)
            gl.setSpacing(3)
            for p in permissions_in_group(group):
                cb = QCheckBox(p["label"])
                cb.setTristate(True)
                cb.setToolTip(p["desc"])
                cb.setFont(font(12.5, 500))
                self._boxes[p["key"]] = cb
                gl.addWidget(cb)
            self._group_widgets.append((holder, head))
            cl.addWidget(head)
            cl.addWidget(holder)
        cl.addStretch(1)
        self.scroll.add(content)
        self.body.addWidget(self.scroll)

        ow = get_overwrite(container, target) or {"allow": [], "deny": []}
        for key, cb in self._boxes.items():
            if key in ow.get("allow", []):
                cb.setCheckState(Qt.CheckState.Checked)
            elif key in ow.get("deny", []):
                cb.setCheckState(Qt.CheckState.PartiallyChecked)
            else:
                cb.setCheckState(Qt.CheckState.Unchecked)

        self.add_footer("Annuler", "ghost", close_after=False, on_click=self.reject)
        self.add_footer("Appliquer", "primary", icon_name="check", default=True)

    def _set_all(self, state_of: Callable[[str], Qt.CheckState]) -> None:
        for key, cb in self._boxes.items():
            cb.setCheckState(state_of(key))

    def _preset(self, kind: str) -> None:
        if kind == "full":
            self._set_all(lambda k: Qt.CheckState.Checked)
        elif kind == "read":
            allow = {"view_channel", "read_message_history", "use_application_commands"}
            deny = {"send_messages", "send_messages_in_threads", "create_public_threads", "create_private_threads",
                    "attach_files", "embed_links", "add_reactions", "speak", "connect", "stream", "mention_everyone"}
            self._set_all(lambda k: Qt.CheckState.Checked if k in allow else (Qt.CheckState.PartiallyChecked if k in deny else Qt.CheckState.Unchecked))
        elif kind == "none":
            self._set_all(lambda k: Qt.CheckState.PartiallyChecked if k == "view_channel" else Qt.CheckState.Unchecked)
        else:
            self._set_all(lambda k: Qt.CheckState.Unchecked)

    def _filter(self, text: str) -> None:
        q = (text or "").strip().lower()
        for holder, head in self._group_widgets:
            lay = holder.layout()
            any_visible = False
            for i in range(lay.count()):
                w = lay.itemAt(i).widget()
                if isinstance(w, QCheckBox):
                    key = next((k for k, b in self._boxes.items() if b is w), "")
                    info = PERMISSION_BY_KEY.get(key, {})
                    match = not q or q in info.get("label", "").lower() or q in info.get("desc", "").lower() or q in key.lower()
                    w.setVisible(match)
                    any_visible = any_visible or match
            holder.setVisible(any_visible)
            head.setVisible(any_visible)

    def result_lists(self) -> tuple[list[str], list[str]]:
        allow: list[str] = []
        deny: list[str] = []
        for key, cb in self._boxes.items():
            st = cb.checkState()
            if st == Qt.CheckState.Checked:
                allow.append(key)
            elif st == Qt.CheckState.PartiallyChecked:
                deny.append(key)
        return allow, deny


def edit_overwrite(parent: QWidget | None, plan: dict[str, Any], container: dict[str, Any], target: str,
                   container_label: str) -> bool:
    """Ouvre le dialogue de surcharge et applique le résultat dans `container`. Retourne True si modifié."""
    if target == EVERYONE:
        role_label = "@everyone"
    else:
        key = target[5:] if target.startswith("role:") else target
        role = next((r for r in plan.get("roles", []) if r["key"] == key), None)
        role_label = role["name"] if role else key
    dlg = OverwriteDialog(parent, plan, container, target, container_label, role_label)
    if dlg.exec() != AppDialog.DialogCode.Accepted:
        return False
    allow, deny = dlg.result_lists()
    set_overwrite(container, target, allow, deny)
    return True


# ---------------------------------------------------------------------------
# Liste éditable des surcharges d'un salon / d'une catégorie
# ---------------------------------------------------------------------------
class OverwriteListEditor(QWidget):
    """Affiche les surcharges de permissions d'un conteneur avec ajout / édition / suppression."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.plan: dict[str, Any] | None = None
        self.container: dict[str, Any] | None = None
        self.container_label = ""
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(6)

    def set_context(self, plan: dict[str, Any] | None, container: dict[str, Any] | None, label_text: str = "") -> None:
        self.plan = plan
        self.container = container
        self.container_label = label_text
        self.refresh()

    def refresh(self) -> None:
        while self._lay.count():
            item = self._lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self.plan or self.container is None:
            self._lay.addWidget(small("Sélectionnez une catégorie ou un salon."))
            return
        summary = overwrite_summary(self.plan, self.container)
        if not summary:
            self._lay.addWidget(small("Aucune surcharge : tout le monde hérite des permissions des rôles."))
        for item in summary:
            self._lay.addWidget(self._make_row(item))
        add_btn = btn("Ajouter un rôle…", "plus", size="sm")
        menu = QMenu(add_btn)
        existing = {ow["target"] for ow in self.container.get("overwrites", []) or []}
        added = False
        if EVERYONE not in existing:
            act = menu.addAction("🌐  @everyone")
            act.triggered.connect(lambda checked=False: self._edit(EVERYONE))
            added = True
        for r in sorted([r for r in self.plan.get("roles", []) if not r.get("everyone")], key=lambda r: -r.get("position", 0)):
            if f"role:{r['key']}" not in existing:
                act = menu.addAction(f"●  {r['name']}")
                act.triggered.connect(lambda checked=False, k=r["key"]: self._edit(f"role:{k}"))
                added = True
        if not added:
            act = menu.addAction("Tous les rôles ont déjà une surcharge")
            act.setEnabled(False)
        add_btn.setMenu(menu)
        self._lay.addWidget(add_btn, 0, Qt.AlignmentFlag.AlignLeft)

    def _make_row(self, item: dict[str, Any]) -> QWidget:
        f = QFrame()
        f.setObjectName("inset")
        lay = QHBoxLayout(f)
        lay.setContentsMargins(10, 6, 6, 6)
        lay.setSpacing(8)
        dot = QLabel()
        dot.setPixmap(role_color_pixmap(item["color"], 11))
        dot.setFixedSize(14, 14)
        lay.addWidget(dot)
        name = label(item["name"], size=12.5, weight=600, wrap=False)
        lay.addWidget(name)
        parts = []
        if item["allow"]:
            parts.append(f"✓ {len(item['allow'])}")
        if item["deny"]:
            parts.append(f"✕ {len(item['deny'])}")
        lay.addWidget(small(" · ".join(parts) or "hérite", wrap=False))
        lay.addStretch(1)
        lay.addWidget(icon_button("edit", "Modifier cette surcharge", variant="ghost", size=28, icon_size=14, on_click=lambda: self._edit(item["target"])))
        lay.addWidget(icon_button("trash", "Supprimer la surcharge", variant="ghost", size=28, icon_size=14, color="#FF858A", on_click=lambda: self._remove(item["target"])))
        return f

    def _edit(self, target: str) -> None:
        if not self.plan or self.container is None:
            return
        if edit_overwrite(self.window(), self.plan, self.container, target, self.container_label or "ce salon"):
            self.refresh()
            self.changed.emit()

    def _remove(self, target: str) -> None:
        if not self.container:
            return
        self.container["overwrites"] = [ow for ow in self.container.get("overwrites", []) if ow.get("target") != target]
        self.refresh()
        self.changed.emit()


# ---------------------------------------------------------------------------
# Aperçus style Discord
# ---------------------------------------------------------------------------
class DiscordEmbedPreview(QFrame):
    """Aperçu d'un embed Discord."""

    def __init__(self, embed: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        c = QColor("#5865F2")
        try:
            c = QColor(int(embed.get("color", 0x5865F2)))
        except Exception:
            pass
        self.setStyleSheet(
            f"QFrame {{ background: #2B2D31; border-left: 4px solid {c.name()}; border-radius: 5px; }}"
            "QLabel { background: transparent; border: none; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(6)
        if embed.get("author", {}).get("name"):
            lay.addWidget(label(embed["author"]["name"], size=11.5, weight=600, color="#DBDEE1", wrap=True))
        if embed.get("title"):
            t = QLabel(md_to_html(str(embed["title"])))
            t.setTextFormat(Qt.TextFormat.RichText)
            t.setWordWrap(True)
            t.setFont(font(14, 700))
            t.setStyleSheet("color: #FFFFFF;")
            lay.addWidget(t)
        if embed.get("description"):
            d = QLabel(md_to_html(str(embed["description"])))
            d.setTextFormat(Qt.TextFormat.RichText)
            d.setWordWrap(True)
            d.setFont(font(12.5, 400))
            d.setStyleSheet("color: #DBDEE1;")
            d.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            lay.addWidget(d)
        if embed.get("fields"):
            for fld in embed["fields"][:6]:
                lay.addWidget(label(str(fld.get("name", "")), size=12.5, weight=700, color="#FFFFFF", wrap=True))
                fv = QLabel(md_to_html(str(fld.get("value", ""))))
                fv.setTextFormat(Qt.TextFormat.RichText)
                fv.setWordWrap(True)
                fv.setStyleSheet("color: #DBDEE1; font-size: 12.5px;")
                lay.addWidget(fv)
        foot = (embed.get("footer") or {}).get("text")
        if foot:
            lay.addWidget(label(str(foot), size=11, weight=500, color="#949BA4", wrap=True))


class TicketPanelPreview(QFrame):
    """Aperçu d'un panneau de tickets (embed + bouton)."""

    def __init__(self, system: dict[str, Any], server_name: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet("QFrame#panelMock { background: #313338; border: 1px solid #23252A; border-radius: 8px; } QLabel { background: transparent; }")
        self.setObjectName("panelMock")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        head = row(label("NX-DisBuild", size=12.5, weight=700, color="#FFFFFF", wrap=False),
                   label("BOT", size=9.5, weight=700, color="#FFFFFF", wrap=False), None, spacing=6)
        # badge BOT
        bot_badge = head.findChildren(QLabel)[1]
        bot_badge.setStyleSheet("background: #5865F2; border-radius: 4px; padding: 1px 5px;")
        lay.addWidget(head)
        payload = ticket_panel_message(system, server_name)
        for emb in payload["embeds"]:
            lay.addWidget(DiscordEmbedPreview(emb))
        b = QPushButton(f"{payload.get('button_emoji', '🎫')}  {payload.get('button_label', 'Ouvrir un ticket')}")
        b.setCursor(Qt.CursorShape.ArrowCursor)
        b.setStyleSheet("QPushButton { background: #5865F2; color: #FFFFFF; border: none; border-radius: 4px; padding: 8px 14px; font-weight: 600; } QPushButton:hover { background: #4752C4; }")
        b.setFixedHeight(34)
        lay.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)


class ServerPreview(QWidget):
    """Aperçu « façon Discord » de la structure du serveur et des messages publiés."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.plan: dict[str, Any] | None = None
        self._selected_key: str | None = None
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        # Panneau des salons
        self.side = QFrame()
        self.side.setObjectName("discordSide")
        self.side.setFixedWidth(250)
        self.side.setStyleSheet("QFrame#discordSide { background: #1B1D22; border: 1px solid #23262D; border-radius: 12px; }")
        sl = QVBoxLayout(self.side)
        sl.setContentsMargins(10, 12, 8, 10)
        sl.setSpacing(6)
        self.srv_lbl = ElidedLabel("Serveur", size=14, weight=700, color="#F2F3F5")
        self.srv_lbl.setContentsMargins(6, 2, 6, 6)
        sl.addWidget(self.srv_lbl)
        self.ch_scroll = ScrollArea(spacing=2, margins=(0, 0, 2, 0))
        sl.addWidget(self.ch_scroll, 1)
        root.addWidget(self.side)
        # Panneau des messages
        self.main = QFrame()
        self.main.setObjectName("discordMain")
        self.main.setStyleSheet("QFrame#discordMain { background: #26292F; border: 1px solid #23262D; border-radius: 12px; }")
        ml = QVBoxLayout(self.main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(0)
        self.head_lbl = label("# salon", size=15, weight=700, color="#FFFFFF", wrap=False)
        self.topic_lbl = label("", name="small", wrap=False, color="#9AA2B1")
        head_w = QWidget()
        hl = QVBoxLayout(head_w)
        hl.setContentsMargins(18, 12, 18, 10)
        hl.setSpacing(2)
        hl.addWidget(self.head_lbl)
        hl.addWidget(self.topic_lbl)
        ml.addWidget(head_w)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background: #34383F;")
        ml.addWidget(line)
        self.msg_scroll = ScrollArea(spacing=12, margins=(18, 14, 12, 16))
        ml.addWidget(self.msg_scroll, 1)
        root.addWidget(self.main, 1)

    def set_plan(self, plan: dict[str, Any] | None) -> None:
        self.plan = plan
        self._rebuild()

    def _rebuild(self) -> None:
        self.ch_scroll.clear()
        plan = self.plan
        if not plan:
            self.head_lbl.setText("# aperçu")
            self.topic_lbl.setText("Aucun plan à prévisualiser.")
            self.ch_scroll.add(small("—"))
            return
        self.srv_lbl.setText(f"🏰  {plan['server']['name']}")
        first_key = None
        for cat in plan.get("categories", []):
            cat_lbl = label(cat["name"].upper(), size=10.5, weight=700, color="#7E8696", wrap=False)
            cat_lbl.setContentsMargins(6, 10, 4, 2)
            self.ch_scroll.add(cat_lbl)
            for ch in cat.get("channels", []):
                if first_key is None:
                    first_key = ch["key"]
                self.ch_scroll.add(self._channel_row(cat, ch))
        if self._selected_key is None or find_channel(plan, self._selected_key)[1] is None:
            self._selected_key = first_key
        self._show_channel()

    def _channel_row(self, cat: dict[str, Any], ch: dict[str, Any]) -> QWidget:
        selected = ch["key"] == self._selected_key
        b = QPushButton()
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFixedHeight(30)
        b.setStyleSheet(
            "QPushButton { background: %s; border: none; border-radius: 6px; text-align: left; padding: 0 8px; color: %s; font-size: 13px; font-weight: %s; }"
            "QPushButton:hover { background: #2A2D35; color: #FFFFFF; }"
            % ("#32363F" if selected else "transparent", "#FFFFFF" if selected else "#A6AEBC", "600" if selected else "500")
        )
        b.setIcon(icon("hash" if ch.get("type", "text") == "text" else "volume", "#C4CAD5" if selected else "#7E8696", 15))
        b.setIconSize(QSize(15, 15))
        txt = ch["name"]
        if ch.get("content", {}).get("kind", "none") != "none":
            txt += "  •"
        b.setText("  " + txt[:30])
        b.clicked.connect(lambda checked=False, k=ch["key"]: self._select(k))
        return b

    def _select(self, key: str) -> None:
        self._selected_key = key
        self._rebuild()
        self._show_channel()

    def _show_channel(self) -> None:
        plan = self.plan
        self.msg_scroll.clear()
        if not plan or not self._selected_key:
            return
        cat, ch = find_channel(plan, self._selected_key)
        if ch is None:
            return
        is_voice = ch.get("type") == "voice"
        self.head_lbl.setText(("🔊 " if is_voice else "# ") + ch["name"])
        self.topic_lbl.setText((ch.get("topic") or ("Salon vocal" if is_voice else "Aucun sujet"))[:140])
        if is_voice:
            self.msg_scroll.add(small(f"Salon vocal — limite : {ch.get('user_limit') or 'illimitée'} membres · débit : {ch.get('bitrate', 64)} kb/s"))
            return
        content = ch.get("content") or {}
        kind = content.get("kind", "none")
        if kind == "none":
            hint = row(icon_label("message", COLORS["text3"]), small("Aucun message automatique dans ce salon. Rédigez-en un dans l'onglet Contenus."))
            self.msg_scroll.add(hint)
            return
        if kind == "ticket_panel":
            ts = next((t for t in plan.get("ticket_systems", []) if t["key"] == content.get("ticket_key")), None)
            if ts:
                self.msg_scroll.add(TicketPanelPreview(ts, plan["server"]["name"]))
            else:
                self.msg_scroll.add(small("Système de tickets introuvable pour ce panneau."))
            return
        author = row(label("NX-DisBuild", size=13, weight=700, color="#FFFFFF", wrap=False), None, spacing=6)
        self.msg_scroll.add(author)
        for payload in content_to_messages(content, plan["server"]["name"]):
            if payload.get("content"):
                c = QLabel(md_to_html(payload["content"]))
                c.setTextFormat(Qt.TextFormat.RichText)
                c.setWordWrap(True)
                c.setStyleSheet("color: #DBDEE1; font-size: 13px;")
                self.msg_scroll.add(c)
            for emb in payload.get("embeds", []):
                self.msg_scroll.add(DiscordEmbedPreview(emb))


def icon_label(icon_name: str, color: str = COLORS["text2"], size: int = 15) -> QLabel:
    lbl = QLabel()
    lbl.setPixmap(pixmap(icon_name, color, size))
    lbl.setFixedSize(size + 2, size + 2)
    return lbl


# ---------------------------------------------------------------------------
# Arbre de structure d'un plan (aperçu de modèle, résultat IA…)
# ---------------------------------------------------------------------------
def build_plan_tree(plan: dict[str, Any]) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setHeaderHidden(True)
    tree.setIndentation(16)
    tree.setAnimated(True)
    tree.setUniformRowHeights(True)
    tree.setStyleSheet("QTreeWidget { font-size: 12.5px; } QTreeWidget::item { padding: 4px 4px; }")
    for cat in sorted(plan.get("categories", []), key=lambda c: c.get("position", 0)):
        c_item = QTreeWidgetItem([f"{cat['name']}   ({len(cat.get('channels', []))})"])
        c_item.setIcon(0, icon("folder", "#E8A33D", 15))
        c_item.setFont(0, font(12.5, 700))
        tree.addTopLevelItem(c_item)
        for ch in cat.get("channels", []):
            is_voice = ch.get("type") == "voice"
            txt = ch["name"]
            content = ch.get("content") or {}
            if content.get("kind", "none") != "none":
                txt += f"   ·  {CONTENT_KIND_LABELS.get(content['kind'], content['kind'])}"
            ch_item = QTreeWidgetItem([txt])
            ch_item.setIcon(0, icon("volume" if is_voice else "hash", COLORS["text2"], 14))
            if content.get("kind", "none") != "none":
                ch_item.setForeground(0, QColor("#A6AFBF"))
            c_item.addChild(ch_item)
        c_item.setExpanded(True)
    return tree
