"""Éditeur de serveur : structure (catégories, salons), rôles, messages, bienvenue/modération, aperçu."""
from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton,
    QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from core.permissions import EVERYONE, PERMISSION_BY_KEY, overwrite_summary
from core.plan import (
    CONTENT_KIND_LABELS, CONTENT_KINDS, SANCTION_ACTIONS, SANCTION_LABELS, TICKET_TYPE_EMOJI, clone_plan,
    default_content, duplicate_category, duplicate_channel, duplicate_role, find_category, find_channel, find_role,
    new_category, new_channel, new_role, ordered_roles, reorder_roles,
)
from core.plan import sanitize_text_channel_name
from core.utils import truncate
from generators.content import content_to_messages, ticket_panel_message
from ui.components import (
    Card, ColorButton, EmptyState, FlowLayout, PageHeader, Pill, ScrollArea, Switch, btn, clear_layout, confirm, h3,
    icon_button, label, muted, row, section_label, small, alert,
)
from ui.icons import icon, pixmap
from ui.theme import COLORS, font, refresh_style
from ui.widgets_plan import (
    DiscordEmbedPreview, OverwriteListEditor, PermissionChecklist, ServerPreview, TicketPanelPreview, build_plan_tree,
    role_color_pixmap,
)
from ui.widgets_plan import icon_label


def _sync_positions(plan: dict[str, Any]) -> None:
    for i, cat in enumerate(plan.get("categories", [])):
        cat["position"] = i
        for j, ch in enumerate(cat.get("channels", [])):
            ch["position"] = j
    reorder_roles(plan)


class ServerEditorPage(QWidget):
    TABS = [("structure", "Structure", "folder"), ("roles", "Rôles", "shield"), ("contents", "Messages", "message"),
            ("extras", "Bienvenue & modération", "bot"), ("preview", "Aperçu", "eye")]

    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self.server_id: int | None = None
        self.plan: dict[str, Any] | None = None
        self.dirty = False
        self._loading = False
        self._saving = False
        self._tab = "structure"
        self.sel_cat: str | None = None
        self.sel_ch: str | None = None
        self.sel_role: str | None = None
        self.sel_content_ch: str | None = None
        self._body_built = False
        self._loaded_updated_at: str | None = None
        self._workers: list[Any] = []
        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(900)
        self._autosave.timeout.connect(self._do_autosave)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(260)
        self._preview_timer.timeout.connect(self._update_content_preview)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(12)
        self.header = PageHeader("Éditeur de serveur", "Modifiez la structure, les rôles, les permissions et les messages du serveur actif.")
        self.dirty_pill = Pill("Enregistré", "muted", "check")
        self.header.add_action(self.dirty_pill)
        self.header.add_action(btn("Déployer", "rocket", "soft", on_click=self._goto_deploy))
        self.header.add_action(btn("Enregistrer", "save", "primary", on_click=lambda: self._save(manual=True)))
        root.addWidget(self.header)

        self.root_body = QWidget()
        self.root_body_lay = QVBoxLayout(self.root_body)
        self.root_body_lay.setContentsMargins(0, 0, 0, 0)
        self.root_body_lay.setSpacing(10)
        root.addWidget(self.root_body, 1)

        self._refresh_page()

    # ================================================================== page
    def _refresh_page(self) -> None:
        clear_layout(self.root_body_lay)
        self._body_built = False
        srv = self.ctx.active_server()
        if srv is None or not srv.get("plan"):
            self.server_id = None
            self.plan = None
            self._loaded_updated_at = None
            self._set_dirty(False)
            self.root_body_lay.addWidget(EmptyState(
                "server", "Aucun serveur actif",
                "Créez un serveur avec l'IA NVIDIA ou choisissez un modèle pour commencer à le personnaliser.",
                row(btn("Studio IA", "sparkles", "primary", on_click=lambda: self.main.navigate("studio")),
                    btn("Voir les modèles", "layers", on_click=lambda: self.main.navigate("templates")), spacing=8),
            ))
            return
        self.server_id = srv["id"]
        self.plan = clone_plan(srv["plan"])
        self._loaded_updated_at = srv.get("updated_at")
        self.sel_cat = self.sel_ch = self.sel_role = self.sel_content_ch = None
        self._set_dirty(False)
        self.header.set_subtitle(f"Modifiez la structure, les rôles, les permissions et les messages de « {srv['name']} ».")
        self._build_body()
        self._refresh_all()

    def _build_body(self) -> None:
        if self._body_built or self.plan is None:
            return
        self._body_built = True
        # Onglets segmentés
        bar = QHBoxLayout()
        bar.setSpacing(4)
        self.tab_buttons: dict[str, QPushButton] = {}
        for tid, text, ic in self.TABS:
            b = btn(text.replace("&", "&&"), ic, "seg", checkable=True)
            b.clicked.connect(lambda checked=False, t=tid: self._switch_tab(t))
            self.tab_buttons[tid] = b
            bar.addWidget(b)
        bar.addStretch(1)
        self.root_body_lay.addLayout(bar)
        self.stack = QStackedWidget()
        self.root_body_lay.addWidget(self.stack, 1)
        self._tab_index: dict[str, int] = {}
        for tid, _text, _ic in self.TABS:
            w = QWidget()
            wl = QVBoxLayout(w)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(0)
            self._tab_index[tid] = self.stack.addWidget(w)
            if tid == "structure":
                self._build_structure_tab(wl)
            elif tid == "roles":
                self._build_roles_tab(wl)
            elif tid == "contents":
                self._build_contents_tab(wl)
            elif tid == "extras":
                self._build_extras_tab(wl)
            else:
                self._build_preview_tab(wl)
        self._switch_tab(self._tab)

    def _switch_tab(self, tab: str, refresh: bool = True) -> None:
        if not self._body_built:
            return
        self._tab = tab
        self.stack.setCurrentIndex(self._tab_index[tab])
        for tid, b in self.tab_buttons.items():
            b.setChecked(tid == tab)
            refresh_style(b)
        if refresh and tab == "preview" and self.plan is not None:
            self.preview_w.set_plan(self.plan)
            self.preview_info.setText(self._preview_summary())

    # ------------------------------------------------------------ état / save
    def _set_dirty(self, dirty: bool) -> None:
        self.dirty = dirty
        self._update_dirty_ui()

    def _update_dirty_ui(self) -> None:
        if self.dirty:
            self.dirty_pill.set("Modifications non enregistrées", "warn", "edit")
        else:
            self.dirty_pill.set("Enregistré", "muted", "check")

    def _touch(self) -> None:
        if self._loading:
            return
        self._set_dirty(True)
        self._autosave.start()

    def _do_autosave(self) -> None:
        if not self.dirty or self._saving or not self.server_id or self.plan is None:
            return
        try:
            self._saving = True
            res = self.ctx.save_server_plan(self.server_id, clone_plan(self.plan), log_action=None)
            self._loaded_updated_at = res.get("updated_at") or self._loaded_updated_at
        except Exception as exc:
            self.main.toast(f"Enregistrement automatique impossible : {exc}", "error")
            return
        finally:
            self._saving = False
        self._set_dirty(False)

    def _save(self, manual: bool = False) -> bool:
        if not self.server_id or self.plan is None:
            return False
        if self._saving:
            return False
        self._autosave.stop()
        from core.plan import validate_plan
        errors, _warnings = validate_plan(self.plan)
        if errors and manual:
            alert(self, "Plan incomplet", "Corrigez les erreurs suivantes avant d'enregistrer :", kind="warning",
                  details="\n".join("• " + e for e in errors[:10]))
            return False
        self._saving = True
        try:
            _sync_positions(self.plan)
            res = self.ctx.save_server_plan(self.server_id, clone_plan(self.plan),
                                            log_action="Plan du serveur enregistré" if manual else None)
        except Exception as exc:
            alert(self, "Enregistrement impossible", str(exc), kind="error")
            return False
        finally:
            self._saving = False
        self._loaded_updated_at = res.get("updated_at") or self._loaded_updated_at
        self._set_dirty(False)
        if manual:
            self.plan = res["plan"]
            keep = (self.sel_cat, self.sel_ch, self.sel_role, self.sel_content_ch, self._tab)
            self._refresh_all()
            self.sel_cat, self.sel_ch, self.sel_role, self.sel_content_ch, tab = keep
            self._switch_tab(tab)
            self.main.toast("Plan du serveur enregistré.", "success")
        return True

    def _refresh_all(self) -> None:
        if not self._body_built or self.plan is None:
            return
        self._rebuild_structure_tree(self.sel_ch or self.sel_cat)
        self._rebuild_role_list()
        self._rebuild_contents_list()
        self._refresh_extras_widgets()
        if self.sel_role is None and self.plan["roles"]:
            self.sel_role = next((r["key"] for r in self.plan["roles"] if not r.get("everyone")), "everyone")
        self._show_role_detail()
        if self._tab == "preview":
            self.preview_w.set_plan(self.plan)
            self.preview_info.setText(self._preview_summary())

    def _goto_deploy(self) -> None:
        if self.server_id:
            self.main.open_server(self.server_id, "deploy")

    # ================================================================== STRUCTURE
    def _build_structure_tab(self, parent_lay: QVBoxLayout) -> None:
        split = QHBoxLayout()
        split.setSpacing(12)
        parent_lay.addLayout(split, 1)

        left = Card(padding=12, spacing=8)
        # 326 px : les trois boutons d'ajout (« Catégorie », « Texte », « Vocal ») tiennent en entier.
        left.setFixedWidth(326)
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(h3("Structure"))
        head.addStretch(1)
        for text, ic, tip, fn in (
            ("Catégorie", "folder", "Ajouter une catégorie", self._add_category),
            ("Texte", "hash", "Ajouter un salon textuel", lambda: self._add_channel("text")),
            ("Vocal", "volume", "Ajouter un salon vocal", lambda: self._add_channel("voice")),
        ):
            b = btn(text, ic, size="xs", tooltip=tip, on_click=fn)
            head.addWidget(b)
        left.lay.addLayout(head)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setAnimated(True)
        self.tree.setIconSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(15, 15))
        self.tree.currentItemChanged.connect(self._on_tree_selected)
        left.lay.addWidget(self.tree, 1)
        left.lay.addWidget(small("Sélectionnez une catégorie ou un salon pour le modifier. Les modifications sont enregistrées automatiquement."))
        split.addWidget(left)

        detail_card = Card(padding=0, spacing=0)
        self.node_scroll = ScrollArea(spacing=12, margins=(16, 14, 14, 16))
        detail_card.lay.addWidget(self.node_scroll)
        split.addWidget(detail_card, 1)

    def _rebuild_structure_tree(self, select_key: str | None = None) -> None:
        if self.plan is None:
            return
        self.tree.blockSignals(True)
        self.tree.clear()
        selected_item: QTreeWidgetItem | None = None
        for cat in self.plan.get("categories", []):
            ci = QTreeWidgetItem([f"{cat['name']}  ({len(cat.get('channels', []))})"])
            ci.setData(0, Qt.ItemDataRole.UserRole, ("cat", cat["key"]))
            ci.setIcon(0, icon("folder", "#E8A33D", 15))
            ci.setFont(0, font(12.5, 700))
            self.tree.addTopLevelItem(ci)
            for ch in cat.get("channels", []):
                is_voice = ch.get("type") == "voice"
                has_content = (ch.get("content") or {}).get("kind", "none") != "none"
                text = ch["name"] + ("  •" if has_content and not is_voice else "")
                chi = QTreeWidgetItem([text])
                chi.setData(0, Qt.ItemDataRole.UserRole, ("ch", ch["key"]))
                chi.setIcon(0, icon("volume" if is_voice else "hash", COLORS["text2"], 14))
                ci.addChild(chi)
                if select_key == ch["key"]:
                    selected_item = chi
            ci.setExpanded(True)
            if select_key == cat["key"]:
                selected_item = ci
        self.tree.blockSignals(False)
        if selected_item is not None:
            self.tree.setCurrentItem(selected_item)
        elif self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))

    def _on_tree_selected(self, item: QTreeWidgetItem | None, _prev: Any = None) -> None:
        if item is None or self.plan is None:
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, key = data
        if kind == "cat":
            self.sel_cat, self.sel_ch = key, None
        else:
            cat, ch = find_channel(self.plan, key)
            self.sel_cat = cat["key"] if cat else None
            self.sel_ch = key if ch else None
        self._show_node_detail()

    def _selected_container(self) -> tuple[str | None, dict[str, Any] | None]:
        if self.plan is None:
            return None, None
        if self.sel_ch:
            cat, ch = find_channel(self.plan, self.sel_ch)
            if ch is not None:
                return "ch", ch
        if self.sel_cat:
            cat = find_category(self.plan, self.sel_cat)
            if cat is not None:
                return "cat", cat
        return None, None

    def _show_node_detail(self) -> None:
        clear_layout(self.node_scroll.body)
        if self.plan is None:
            return
        kind, obj = self._selected_container()
        if obj is None:
            self.node_scroll.add(EmptyState("folder", "Aucune sélection", "Choisissez une catégorie ou un salon dans la liste, ou créez-en un nouveau."))
            return
        if kind == "cat":
            self._build_category_detail(obj)
        else:
            self._build_channel_detail(obj)

    def _node_toolbar(self, label_text: str, up_fn: Callable, down_fn: Callable, dup_fn: Callable, del_fn: Callable, can_delete: bool = True) -> QHBoxLayout:
        r = QHBoxLayout()
        r.setSpacing(6)
        r.addWidget(h3(label_text))
        r.addStretch(1)
        r.addWidget(icon_button("arrow-up", "Monter", size=30, icon_size=15, on_click=up_fn))
        r.addWidget(icon_button("arrow-down", "Descendre", size=30, icon_size=15, on_click=down_fn))
        r.addWidget(icon_button("copy", "Dupliquer", size=30, icon_size=15, on_click=dup_fn))
        if can_delete:
            r.addWidget(icon_button("trash", "Supprimer", size=30, icon_size=15, color="#FF858A", on_click=del_fn))
        return r

    def _build_category_detail(self, cat: dict[str, Any]) -> None:
        card = Card(padding=16, spacing=10)
        card.lay.addLayout(self._node_toolbar(
            "Catégorie", lambda: self._move_category(cat["key"], -1), lambda: self._move_category(cat["key"], 1),
            lambda: self._duplicate_category(cat["key"]), lambda: self._delete_category(cat["key"]),
        ))
        card.lay.addWidget(label("Nom de la catégorie", size=12, weight=600, color=COLORS["text2"]))
        name = QLineEdit(cat["name"])
        name.setMaxLength(100)
        name.textEdited.connect(lambda t, c=cat: self._edit_cat_name(c, t))
        card.lay.addWidget(name)
        card.lay.addWidget(small(f"{len(cat.get('channels', []))} salon(s) dans cette catégorie. Utilisez les boutons « Texte » ou « Vocal » pour en ajouter."))
        self.node_scroll.add(card)

        ow_card = Card(padding=16, spacing=10)
        ow_card.add_title("Permissions de la catégorie", "shield", hint="Appliquées à tous les salons de la catégorie, sauf surcharge du salon")
        editor = OverwriteListEditor()
        editor.changed.connect(self._touch)
        ow_card.add(editor)
        self.node_scroll.add(ow_card)
        editor.set_context(self.plan, cat, f"la catégorie « {cat['name']} »")
        self.node_scroll.add(None)

    def _build_channel_detail(self, ch: dict[str, Any]) -> None:
        cat, _ = find_channel(self.plan, ch["key"])
        is_voice = ch.get("type") == "voice"
        card = Card(padding=16, spacing=10)
        card.lay.addLayout(self._node_toolbar(
            "Salon vocal" if is_voice else "Salon textuel",
            lambda: self._move_channel(ch["key"], -1), lambda: self._move_channel(ch["key"], 1),
            lambda: self._duplicate_channel(ch["key"]), lambda: self._delete_channel(ch["key"]),
        ))
        card.lay.addWidget(label("Nom du salon", size=12, weight=600, color=COLORS["text2"]))
        name = QLineEdit(ch["name"])
        name.setMaxLength(100)
        if not is_voice:
            name.setPlaceholderText("minuscules-avec-tirets")
        name.textEdited.connect(lambda t, c=ch: self._edit_ch_name(c, t, False))
        name.editingFinished.connect(lambda c=ch, e=name: self._edit_ch_name(c, e.text(), False))
        card.lay.addWidget(name)
        if not is_voice:
            card.lay.addWidget(small("Nom affiché : les majuscules et espaces sont convertis automatiquement en minuscules et tirets à l'enregistrement."))
            card.lay.addWidget(label("Sujet (topic)", size=12, weight=600, color=COLORS["text2"]))
            topic = QLineEdit(ch.get("topic", ""))
            topic.setMaxLength(1024)
            topic.setPlaceholderText("Décrivez le but de ce salon (affiché en haut du salon dans Discord).")
            topic.textEdited.connect(lambda t, c=ch: self._set_ch_field(c, "topic", t))
            card.lay.addWidget(topic)
            opts = QHBoxLayout()
            opts.setSpacing(14)
            v1 = QVBoxLayout()
            v1.setSpacing(4)
            v1.addWidget(label("Mode lent (secondes)", size=12, weight=600, color=COLORS["text2"]))
            slow = QSpinBox()
            slow.setRange(0, 21600)
            slow.setSingleStep(5)
            slow.setSpecialValueText("Désactivé")
            slow.setSuffix(" s")
            slow.setValue(int(ch.get("slowmode", 0) or 0))
            slow.valueChanged.connect(lambda v, c=ch: self._set_ch_field(c, "slowmode", int(v)))
            v1.addWidget(slow)
            opts.addLayout(v1)
            v2 = QVBoxLayout()
            v2.setSpacing(4)
            v2.addWidget(label("Salon NSFW", size=12, weight=600, color=COLORS["text2"]))
            nsfw = Switch(bool(ch.get("nsfw", False)))
            nsfw.toggled.connect(lambda v, c=ch: self._set_ch_field(c, "nsfw", bool(v)))
            v2.addWidget(nsfw, 0, Qt.AlignmentFlag.AlignLeft)
            opts.addLayout(v2)
            opts.addStretch(1)
            card.lay.addLayout(opts)
        else:
            opts = QHBoxLayout()
            opts.setSpacing(14)
            v1 = QVBoxLayout()
            v1.setSpacing(4)
            v1.addWidget(label("Limite de membres (0 = illimitée)", size=12, weight=600, color=COLORS["text2"]))
            lim = QSpinBox()
            lim.setRange(0, 99)
            lim.setValue(int(ch.get("user_limit", 0) or 0))
            lim.valueChanged.connect(lambda v, c=ch: self._set_ch_field(c, "user_limit", int(v)))
            v1.addWidget(lim)
            opts.addLayout(v1)
            v2 = QVBoxLayout()
            v2.setSpacing(4)
            v2.addWidget(label("Débit audio (kb/s)", size=12, weight=600, color=COLORS["text2"]))
            bit = QSpinBox()
            bit.setRange(8, 384)
            bit.setValue(int(ch.get("bitrate", 64) or 64))
            bit.valueChanged.connect(lambda v, c=ch: self._set_ch_field(c, "bitrate", int(v)))
            v2.addWidget(bit)
            opts.addLayout(v2)
            opts.addStretch(1)
            card.lay.addLayout(opts)
        self.node_scroll.add(card)

        if not is_voice:
            content = ch.get("content") or {}
            kind = content.get("kind", "none")
            c_card = Card(padding=14, spacing=6, variant="insetCard")
            r = QHBoxLayout()
            r.setSpacing(8)
            r.addWidget(icon_label("message", COLORS["accent"], 15))
            txt = "Aucun message automatique dans ce salon." if kind == "none" else f"Contenu : {CONTENT_KIND_LABELS.get(kind, kind)}" + (f" — {truncate(content.get('title') or '', 50)}" if content.get("title") else "")
            r.addWidget(label(txt, size=12.5, weight=500, wrap=False), 1)
            r.addWidget(btn("Modifier le message", "edit", "soft", size="sm", on_click=lambda checked=False, k=ch["key"]: self._edit_content(k)))
            c_card.lay.addLayout(r)
            self.node_scroll.add(c_card)

        ow_card = Card(padding=16, spacing=10)
        ow_card.add_title("Permissions du salon", "shield", hint="Surcharges prioritaires sur celles de la catégorie")
        editor = OverwriteListEditor()
        editor.changed.connect(self._touch)
        ow_card.add(editor)
        self.node_scroll.add(ow_card)
        editor.set_context(self.plan, ch, f"le salon « #{ch['name']} »")
        self.node_scroll.add(None)

    # ---------------------------------------------------- actions structure
    def _edit_cat_name(self, cat: dict[str, Any], text: str) -> None:
        cat["name"] = (text or "").strip() or cat["name"]
        item = self.tree.currentItem()
        if item is not None:
            item.setText(0, f"{cat['name']}  ({len(cat.get('channels', []))})")
        self._touch()

    def _edit_ch_name(self, ch: dict[str, Any], text: str, rebuild: bool = True) -> None:
        raw = (text or "").strip()
        if not raw:
            return
        if ch.get("type") == "voice":
            new = raw[:100]
        else:
            new = sanitize_text_channel_name(raw)
        cat, _ = find_channel(self.plan, ch["key"])
        others = [c["name"].lower() for c in (cat or {}).get("channels", []) if c["key"] != ch["key"]]
        base = new
        i = 2
        while new.lower() in others:
            suffix = f"-{i}" if ch.get("type") != "voice" else f" {i}"
            new = base[: 100 - len(suffix)] + suffix
            i += 1
        if new == ch["name"]:
            return
        ch["name"] = new
        item = self.tree.currentItem()
        if item is not None:
            item.setText(0, new + ("  •" if ch.get("type") != "voice" and (ch.get("content") or {}).get("kind", "none") != "none" else ""))
        if rebuild:
            self._rebuild_contents_list()
        self._touch()

    def _set_ch_field(self, ch: dict[str, Any], field: str, value: Any) -> None:
        if self._loading:
            return
        ch[field] = value
        self._touch()

    def _add_category(self) -> None:
        if self.plan is None:
            return
        if len(self.plan["categories"]) >= 60:
            self.main.toast("Limite de 60 catégories atteinte.", "warning")
            return
        cat = new_category(self.plan, "NOUVELLE CATÉGORIE")
        self.plan["categories"].append(cat)
        self.sel_cat, self.sel_ch = cat["key"], None
        self._touch()
        self._rebuild_structure_tree(cat["key"])
        self._show_node_detail()
        self._switch_tab("structure", refresh=False)

    def _add_channel(self, ctype: str) -> None:
        if self.plan is None:
            return
        cat = find_category(self.plan, self.sel_cat)
        if cat is None:
            cats = self.plan.get("categories", [])
            if not cats:
                cat = new_category(self.plan, "GÉNÉRAL")
                self.plan["categories"].append(cat)
            else:
                cat = cats[-1]
        if len(cat["channels"]) >= 50:
            self.main.toast("Limite de 50 salons par catégorie atteinte.", "warning")
            return
        ch = new_channel(self.plan, ctype, "Nouveau vocal" if ctype == "voice" else "nouveau-salon")
        existing = {c["name"].lower() for c in cat["channels"]}
        base = ch["name"]
        i = 2
        while ch["name"].lower() in existing:
            suffix = f"-{i}" if ctype != "voice" else f" {i}"
            ch["name"] = base[: 100 - len(suffix)] + suffix
            i += 1
        cat["channels"].append(ch)
        self.sel_cat, self.sel_ch = cat["key"], ch["key"]
        self._touch()
        self._rebuild_structure_tree(ch["key"])
        self._show_node_detail()
        self._switch_tab("structure", refresh=False)
        w = self.node_scroll.body.itemAt(1)
        if w and w.widget():
            edits = w.widget().findChildren(QLineEdit)
            if edits:
                edits[0].setFocus()
                edits[0].selectAll()

    def _move_category(self, key: str, delta: int) -> None:
        cats = self.plan["categories"]
        idx = next((i for i, c in enumerate(cats) if c["key"] == key), -1)
        j = idx + delta
        if idx < 0 or j < 0 or j >= len(cats):
            return
        cats[idx], cats[j] = cats[j], cats[idx]
        _sync_positions(self.plan)
        self._touch()
        self._rebuild_structure_tree(key)

    def _move_channel(self, key: str, delta: int) -> None:
        cat, ch = find_channel(self.plan, key)
        if not cat or not ch:
            return
        chs = cat["channels"]
        idx = chs.index(ch)
        j = idx + delta
        if j < 0 or j >= len(chs):
            return
        chs[idx], chs[j] = chs[j], chs[idx]
        _sync_positions(self.plan)
        self._touch()
        self._rebuild_structure_tree(key)
        self._show_node_detail()

    def _duplicate_category(self, key: str) -> None:
        new_cat = duplicate_category(self.plan, key)
        if new_cat is None:
            return
        _sync_positions(self.plan)
        self.sel_cat, self.sel_ch = new_cat["key"], None
        self._touch()
        self._rebuild_structure_tree(new_cat["key"])
        self._show_node_detail()
        self.main.toast("Catégorie dupliquée.", "success")

    def _duplicate_channel(self, key: str) -> None:
        new_ch = duplicate_channel(self.plan, key)
        if new_ch is None:
            return
        _sync_positions(self.plan)
        cat, _ = find_channel(self.plan, new_ch["key"])
        self.sel_cat, self.sel_ch = (cat["key"] if cat else None), new_ch["key"]
        self._touch()
        self._rebuild_structure_tree(new_ch["key"])
        self._show_node_detail()
        self.main.toast("Salon dupliqué.", "success")

    def _cleanup_channel_refs(self, keys: set[str]) -> None:
        plan = self.plan
        w = plan.get("welcome") or {}
        if w.get("channel_key") in keys:
            w["channel_key"] = None
        m = plan.get("moderation") or {}
        if m.get("log_channel_key") in keys:
            m["log_channel_key"] = None
        for a in plan.get("auto_messages", []):
            a["channel_keys"] = [k for k in a.get("channel_keys", []) if k not in keys]

    def _delete_channel(self, key: str) -> None:
        cat, ch = find_channel(self.plan, key)
        if not cat or not ch:
            return
        kind = (ch.get("content") or {}).get("kind", "none")
        extra = "\n\nCe salon contient un message configuré (règlement, annonce, panneau de tickets…)." if kind != "none" else ""
        if not confirm(self, "Supprimer le salon", f"Supprimer le salon « {ch['name']} » de la catégorie « {cat['name']} » ?{extra}",
                       confirm_label="Supprimer", danger=True, icon_name="trash"):
            return
        idx = cat["channels"].index(ch)
        cat["channels"].remove(ch)
        self._cleanup_channel_refs({key})
        cat_key = cat["key"]
        self.sel_ch = None
        self.sel_cat = cat_key
        if self.sel_content_ch == key:
            self.sel_content_ch = None
        _sync_positions(self.plan)
        self._touch()
        self._rebuild_structure_tree(cat_key)
        self._show_node_detail()
        self._rebuild_contents_list()
        self.main.toast("Salon supprimé.", "success")

    def _delete_category(self, key: str) -> None:
        cat = find_category(self.plan, key)
        if not cat:
            return
        n = len(cat.get("channels", []))
        if not confirm(self, "Supprimer la catégorie",
                       f"Supprimer la catégorie « {cat['name']} » et ses {n} salon(s) ? Cette action supprime aussi leurs messages et permissions configurés.",
                       confirm_label="Supprimer", danger=True, icon_name="trash"):
            return
        keys = {c["key"] for c in cat["channels"]}
        self.plan["categories"].remove(cat)
        self._cleanup_channel_refs(keys)
        if self.sel_ch in keys:
            self.sel_ch = None
        if self.sel_cat == key:
            self.sel_cat = None
        for k in keys:
            if self.sel_content_ch == k:
                self.sel_content_ch = None
        _sync_positions(self.plan)
        self._touch()
        self._rebuild_structure_tree(None)
        self._show_node_detail()
        self._rebuild_contents_list()
        self.main.toast("Catégorie supprimée.", "success")

    def _edit_content(self, ch_key: str) -> None:
        self.sel_content_ch = ch_key
        cat, ch = find_channel(self.plan, ch_key)
        if cat:
            self.sel_cat, self.sel_ch = cat["key"], ch_key
        self._rebuild_contents_list()
        self._show_content_detail()
        self._switch_tab("contents", refresh=False)
        self._rebuild_structure_tree(ch_key)

    # ================================================================== RÔLES
    def _build_roles_tab(self, parent_lay: QVBoxLayout) -> None:
        split = QHBoxLayout()
        split.setSpacing(12)
        parent_lay.addLayout(split, 1)
        left = Card(padding=12, spacing=8)
        left.setFixedWidth(300)
        head = QHBoxLayout()
        head.addWidget(h3("Rôles"))
        head.addStretch(1)
        head.addWidget(btn("Nouveau rôle", "plus", "soft", size="sm", on_click=self._add_role))
        left.lay.addLayout(head)
        self.roles_scroll = ScrollArea(spacing=3, margins=(0, 0, 4, 0))
        left.lay.addWidget(self.roles_scroll, 1)
        left.lay.addWidget(small("L'ordre de la liste correspond à la hiérarchie Discord : le premier rôle est le plus haut placé."))
        split.addWidget(left)
        detail_card = Card(padding=0, spacing=0)
        self.role_detail_scroll = ScrollArea(spacing=12, margins=(16, 14, 14, 16))
        detail_card.lay.addWidget(self.role_detail_scroll)
        split.addWidget(detail_card, 1)

    def _rebuild_role_list(self) -> None:
        if not hasattr(self, "roles_scroll") or self.plan is None:
            return
        self.roles_scroll.clear()
        roles = self.plan.get("roles", [])
        non_ev = sorted([r for r in roles if not r.get("everyone")], key=lambda r: r.get("position", 0), reverse=True)
        everyone = [r for r in roles if r.get("everyone")]
        ordered = non_ev + everyone
        if self.sel_role is None and ordered:
            self.sel_role = ordered[0]["key"]
        for r in ordered:
            selected = r["key"] == self.sel_role
            b = QPushButton()
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(36)
            b.setStyleSheet(
                "QPushButton { text-align: left; padding: 0 10px; border-radius: 8px; background: %s; border: 1px solid %s; color: %s; font-weight: 600; }"
                "QPushButton:hover { background: #1D2532; }"
                % ("rgba(109,124,255,0.16)" if selected else "transparent", COLORS["accent"] if selected else "transparent", "#FFFFFF" if selected else "#C9D0DC")
            )
            b.setIcon(role_color_pixmap(r.get("color", "#99AAB5"), 10))
            perms = r.get("permissions") or {}
            suffix = "  ·  Admin" if perms.get("administrator") and not r.get("everyone") else ""
            b.setText(f"  {r['name']}{suffix}")
            b.setIconSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(12, 12))
            b.clicked.connect(lambda checked=False, k=r["key"]: self._select_role(k))
            self.roles_scroll.add(b)

    def _select_role(self, key: str) -> None:
        self.sel_role = key
        self._rebuild_role_list()
        self._show_role_detail()
        self._switch_tab("roles", refresh=False)

    def _current_role(self) -> dict[str, Any] | None:
        if self.plan is None or not self.sel_role:
            return None
        return find_role(self.plan, self.sel_role)

    def _show_role_detail(self) -> None:
        if not hasattr(self, "role_detail_scroll"):
            return
        clear_layout(self.role_detail_scroll.body)
        role = self._current_role()
        if role is None:
            self.role_detail_scroll.add(EmptyState("shield", "Aucun rôle sélectionné", "Choisissez un rôle dans la liste ou créez-en un nouveau."))
            return
        is_everyone = bool(role.get("everyone"))

        id_card = Card(padding=16, spacing=10)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(role_icon := QLabel())
        role_icon.setPixmap(role_color_pixmap(role.get("color", "#99AAB5"), 14))
        role_icon.setFixedSize(18, 18)
        self.role_title_lbl = h3("@everyone — rôle de base" if is_everyone else "Identité du rôle")
        top.addWidget(self.role_title_lbl)
        top.addStretch(1)
        if not is_everyone:
            top.addWidget(icon_button("arrow-up", "Monter dans la hiérarchie", size=30, icon_size=15, on_click=lambda: self._move_role(role["key"], 1)))
            top.addWidget(icon_button("arrow-down", "Descendre dans la hiérarchie", size=30, icon_size=15, on_click=lambda: self._move_role(role["key"], -1)))
            top.addWidget(icon_button("copy", "Dupliquer le rôle", size=30, icon_size=15, on_click=lambda: self._duplicate_role(role["key"])))
            top.addWidget(icon_button("trash", "Supprimer le rôle", size=30, icon_size=15, color="#FF858A", on_click=lambda: self._delete_role(role["key"])))
        id_card.lay.addLayout(top)

        grid = QHBoxLayout()
        grid.setSpacing(10)
        v1 = QVBoxLayout()
        v1.setSpacing(4)
        v1.addWidget(label("Nom du rôle", size=12, weight=600, color=COLORS["text2"]))
        name = QLineEdit(role["name"])
        name.setMaxLength(100)
        name.setEnabled(not is_everyone)
        name.textEdited.connect(lambda t, r=role: self._edit_role_name(r, t))
        v1.addWidget(name)
        grid.addLayout(v1, 3)
        v2 = QVBoxLayout()
        v2.setSpacing(4)
        v2.addWidget(label("Couleur", size=12, weight=600, color=COLORS["text2"]))
        color = ColorButton(role.get("color", "#99AAB5"))
        color.setEnabled(not is_everyone)
        color.colorChanged.connect(lambda c, r=role: self._edit_role_color(r, c))
        v2.addWidget(color)
        grid.addLayout(v2, 2)
        id_card.lay.addLayout(grid)

        if not is_everyone:
            sw = QHBoxLayout()
            sw.setSpacing(16)
            s1 = QHBoxLayout()
            s1.setSpacing(8)
            s1.addWidget(Switch(bool(role.get("hoist", False))))
            s1.addWidget(label("Afficher séparément dans la liste des membres", size=12.5))
            sw.addLayout(s1)
            s2 = QHBoxLayout()
            s2.setSpacing(8)
            s2.addWidget(Switch(bool(role.get("mentionable", False))))
            s2.addWidget(label("Mentionnable", size=12.5))
            sw.addLayout(s2)
            sw.addStretch(1)
            id_card.lay.addLayout(sw)
            # Bind switches (créés ci-dessus dans l'ordre)
            switches = id_card.findChildren(Switch)
            if len(switches) >= 2:
                switches[0].toggled.connect(lambda v, r=role: self._edit_role_field(r, "hoist", bool(v)))
                switches[1].toggled.connect(lambda v, r=role: self._edit_role_field(r, "mentionable", bool(v)))
            id_card.lay.addWidget(label("Description (interne, non affichée dans Discord)", size=12, weight=600, color=COLORS["text2"]))
            desc = QLineEdit(role.get("description", ""))
            desc.setMaxLength(300)
            desc.setPlaceholderText("Rôle attribué aux membres vérifiés…")
            desc.textEdited.connect(lambda t, r=role: self._edit_role_field(r, "description", t))
            id_card.lay.addWidget(desc)
        else:
            id_card.lay.addWidget(muted("Le rôle @everyone est attribué à tous les membres du serveur. Ses permissions servent de base ; les surcharges de salons et les rôles supplémentaires les complètent ou les restreignent."))
        self.role_detail_scroll.add(id_card)

        perm_card = Card(padding=16, spacing=10)
        ph = QHBoxLayout()
        ph.addWidget(h3("Permissions du rôle"))
        ph.addStretch(1)
        self.role_count_lbl = small("", wrap=False)
        ph.addWidget(self.role_count_lbl)
        self.role_admin_pill = Pill("Administrateur", "warn", "warning")
        ph.addWidget(self.role_admin_pill)
        perm_card.lay.addLayout(ph)
        if is_everyone:
            perm_card.lay.addWidget(small("Les permissions sensibles (Administrateur, Gérer le serveur, Bannir…) sont signalées et demandent une confirmation."))
        checklist = PermissionChecklist(confirm_cb=lambda key, r=role: self._confirm_perm(r, key))
        checklist.set_role(role)
        checklist.changed.connect(lambda r=role: self._on_perms_changed(r))
        perm_card.lay.addWidget(checklist)
        self.role_detail_scroll.add(perm_card)
        self._update_role_summary(role)
        self.role_detail_scroll.add(None)

    def _update_role_summary(self, role: dict[str, Any]) -> None:
        if not hasattr(self, "role_count_lbl"):
            return
        perms = role.get("permissions") or {}
        n = sum(1 for v in perms.values() if v)
        self.role_count_lbl.setText(f"{n} permission(s) accordée(s)")
        self.role_admin_pill.setVisible(bool(perms.get("administrator")))

    def _confirm_perm(self, role: dict[str, Any], key: str) -> bool:
        info = PERMISSION_BY_KEY.get(key, {})
        if not self.ctx.settings.get("confirm_sensitive", True):
            return True
        return confirm(
            self, "Permission sensible",
            f"Autoriser « {info.get('label', key)} » pour le rôle « {role['name']} » ?",
            confirm_label="Autoriser", danger=info.get("danger", 0) >= 3, icon_name="warning",
            details=(info.get("desc", "") + "\n\nCette permission donne des droits étendus sur le serveur Discord.").strip(),
        )

    def _on_perms_changed(self, role: dict[str, Any]) -> None:
        self._update_role_summary(role)
        self._touch()

    def _edit_role_name(self, role: dict[str, Any], text: str) -> None:
        raw = (text or "").strip().lstrip("@").strip()
        if not raw:
            return
        others = [r["name"].lower() for r in self.plan["roles"] if r["key"] != role["key"]]
        base = raw[:100]
        new = base
        i = 2
        while new.lower() in others:
            new = f"{base} {i}"[:100]
            i += 1
        role["name"] = new
        self._rebuild_role_list()
        self._touch()

    def _edit_role_color(self, role: dict[str, Any], color: str) -> None:
        role["color"] = color
        self._rebuild_role_list()
        self._touch()

    def _edit_role_field(self, role: dict[str, Any], field: str, value: Any) -> None:
        if self._loading:
            return
        role[field] = value
        self._touch()

    def _add_role(self) -> None:
        if self.plan is None:
            return
        if len(self.plan["roles"]) >= 240:
            self.main.toast("Limite de rôles atteinte.", "warning")
            return
        role = new_role(self.plan, "Nouveau rôle")
        existing = {r["name"].lower() for r in self.plan["roles"]}
        base = role["name"]
        i = 2
        while role["name"].lower() in existing:
            role["name"] = f"{base} {i}"
            i += 1
        self.plan["roles"].append(role)
        _sync_positions(self.plan)
        self.sel_role = role["key"]
        self._touch()
        self._rebuild_role_list()
        self._show_role_detail()
        self._switch_tab("roles", refresh=False)

    def _move_role(self, key: str, delta: int) -> None:
        non_ev = sorted([r for r in self.plan["roles"] if not r.get("everyone")], key=lambda r: r.get("position", 0))
        idx = next((i for i, r in enumerate(non_ev) if r["key"] == key), -1)
        j = idx + delta
        if idx < 0 or j < 0 or j >= len(non_ev):
            return
        non_ev[idx], non_ev[j] = non_ev[j], non_ev[idx]
        for i, r in enumerate(non_ev):
            r["position"] = i + 1
        reorder_roles(self.plan)
        self._touch()
        self._rebuild_role_list()
        self._show_role_detail()

    def _duplicate_role(self, key: str) -> None:
        new_role_obj = duplicate_role(self.plan, key)
        if new_role_obj is None:
            return
        self.sel_role = new_role_obj["key"]
        self._touch()
        self._rebuild_role_list()
        self._show_role_detail()
        self.main.toast("Rôle dupliqué.", "success")

    def _delete_role(self, key: str) -> None:
        role = find_role(self.plan, key)
        if not role or role.get("everyone"):
            return
        target = f"role:{key}"
        used_in = []
        for cat in self.plan.get("categories", []):
            for cont in [cat] + list(cat.get("channels", [])):
                if any(ow.get("target") == target for ow in cont.get("overwrites", []) or []):
                    used_in.append(cont["name"])
            for ch in cat.get("channels", []):
                for ow in ch.get("overwrites", []) or []:
                    if ow.get("target") == target and ch["name"] not in used_in:
                        used_in.append(ch["name"])
        in_tickets = [t["name"] for t in self.plan.get("ticket_systems", []) if key in (t.get("support_role_keys") or [])]
        details = []
        if used_in:
            details.append("Surcharges de permissions supprimées dans : " + ", ".join(used_in[:8]))
        if in_tickets:
            details.append("Retiré des rôles du staff des tickets : " + ", ".join(in_tickets))
        if (role.get("permissions") or {}).get("administrator"):
            details.append("Ce rôle possède la permission Administrateur.")
        if not confirm(self, "Supprimer le rôle", f"Supprimer le rôle « {role['name']} » du plan du serveur ?",
                       confirm_label="Supprimer", danger=True, icon_name="trash", details="\n".join(details) or None):
            return
        for cat in self.plan.get("categories", []):
            for cont in [cat] + list(cat.get("channels", [])):
                cont["overwrites"] = [ow for ow in cont.get("overwrites", []) or [] if ow.get("target") != target]
        for t in self.plan.get("ticket_systems", []):
            t["support_role_keys"] = [k for k in (t.get("support_role_keys") or []) if k != key]
        self.plan["roles"].remove(role)
        reorder_roles(self.plan)
        self.sel_role = next((r["key"] for r in self.plan["roles"] if not r.get("everyone")), "everyone")
        self._touch()
        self._rebuild_role_list()
        self._show_role_detail()
        self.main.toast("Rôle supprimé.", "success")

    # ================================================================== MESSAGES
    def _build_contents_tab(self, parent_lay: QVBoxLayout) -> None:
        split = QHBoxLayout()
        split.setSpacing(12)
        parent_lay.addLayout(split, 1)
        left = Card(padding=12, spacing=8)
        left.setFixedWidth(280)
        head = QHBoxLayout()
        head.addWidget(h3("Salons textuels"))
        head.addStretch(1)
        left.lay.addLayout(head)
        self.contents_scroll = ScrollArea(spacing=3, margins=(0, 0, 4, 0))
        left.lay.addWidget(self.contents_scroll, 1)
        left.lay.addWidget(small("Un point • signale un salon avec un message configuré (règlement, annonce, accueil, panneau de tickets…)."))
        split.addWidget(left)
        detail_card = Card(padding=0, spacing=0)
        self.content_detail_scroll = ScrollArea(spacing=12, margins=(16, 14, 14, 16))
        detail_card.lay.addWidget(self.content_detail_scroll)
        split.addWidget(detail_card, 1)

    def _rebuild_contents_list(self) -> None:
        if not hasattr(self, "contents_scroll") or self.plan is None:
            return
        self.contents_scroll.clear()
        self._content_buttons: dict[str, QPushButton] = {}
        first: str | None = None
        current_cat: str | None = None
        for cat in self.plan.get("categories", []):
            for ch in cat.get("channels", []):
                if ch.get("type") != "text":
                    continue
                if first is None:
                    first = ch["key"]
                if cat["key"] != current_cat:
                    current_cat = cat["key"]
                    cl = label(cat["name"].upper(), size=10, weight=700, color=COLORS["text3"], wrap=False)
                    cl.setContentsMargins(6, 8, 0, 2)
                    self.contents_scroll.add(cl)
                has = (ch.get("content") or {}).get("kind", "none") != "none"
                selected = ch["key"] == self.sel_content_ch
                b = QPushButton("  # " + ch["name"] + ("   •" if has else ""))
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setFixedHeight(32)
                b.setIcon(icon("message", COLORS["accent"] if has else COLORS["text3"], 13))
                b.setStyleSheet(
                    "QPushButton { text-align: left; padding: 0 8px; border-radius: 7px; background: %s; border: 1px solid %s; color: %s; font-size: 12.5px; font-weight: 500; }"
                    "QPushButton:hover { background: #1D2532; }"
                    % ("rgba(109,124,255,0.16)" if selected else "transparent", COLORS["accent"] if selected else "transparent", "#FFFFFF" if selected else "#C1C8D4")
                )
                b.clicked.connect(lambda checked=False, k=ch["key"]: self._select_content_channel(k))
                self.contents_scroll.add(b)
                self._content_buttons[ch["key"]] = b
        if first is None:
            self.contents_scroll.add(small("Aucun salon textuel dans le plan."))
            self.sel_content_ch = None
        elif self.sel_content_ch is None or self.sel_content_ch not in self._content_buttons:
            self.sel_content_ch = first
        self._show_content_detail()

    def _select_content_channel(self, key: str) -> None:
        self.sel_content_ch = key
        cat, ch = find_channel(self.plan, key)
        if cat:
            self.sel_cat, self.sel_ch = cat["key"], key
        self._rebuild_contents_list()

    def _show_content_detail(self) -> None:
        if not hasattr(self, "content_detail_scroll") or self.plan is None:
            return
        clear_layout(self.content_detail_scroll.body)
        if not self.sel_content_ch:
            self.content_detail_scroll.add(EmptyState("message", "Aucun salon textuel", "Ajoutez un salon textuel dans l'onglet Structure."))
            return
        cat, ch = find_channel(self.plan, self.sel_content_ch)
        if ch is None:
            self.content_detail_scroll.add(EmptyState("message", "Salon introuvable", "Sélectionnez un autre salon."))
            return
        content = ch.setdefault("content", default_content())

        editor = Card(padding=16, spacing=10)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(h3(f"Message du salon #{ch['name']}"))
        head.addStretch(1)
        copy_btn = btn("Copier d'un autre salon", "copy", size="sm")
        menu = QMenu(copy_btn)
        added = False
        for c2 in self.plan.get("categories", []):
            for ch2 in c2.get("channels", []):
                if ch2["key"] != ch["key"] and ch2.get("type") == "text" and (ch2.get("content") or {}).get("kind", "none") != "none":
                    act = menu.addAction(f"#{ch2['name']}  ({CONTENT_KIND_LABELS.get(ch2['content']['kind'], ch2['content']['kind'])})")
                    act.triggered.connect(lambda checked=False, k2=ch2["key"], k=ch["key"]: self._copy_content(k2, k))
                    added = True
        if not added:
            act = menu.addAction("Aucun autre salon avec message")
            act.setEnabled(False)
        copy_btn.setMenu(menu)
        head.addWidget(copy_btn)
        head.addWidget(btn("Vider", "trash", "danger", size="sm", on_click=lambda checked=False, k=ch["key"]: self._clear_content(k)))
        editor.lay.addLayout(head)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        v1 = QVBoxLayout()
        v1.setSpacing(4)
        v1.addWidget(label("Type de contenu", size=12, weight=600, color=COLORS["text2"]))
        self.c_kind = QComboBox()
        for k in CONTENT_KINDS:
            self.c_kind.addItem(CONTENT_KIND_LABELS.get(k, k), k)
        self.c_kind.setCurrentIndex(max(0, self.c_kind.findData(content.get("kind", "none"))))
        v1.addWidget(self.c_kind)
        row1.addLayout(v1, 2)
        v2 = QVBoxLayout()
        v2.setSpacing(4)
        v2.addWidget(label("Couleur de l'embed", size=12, weight=600, color=COLORS["text2"]))
        self.c_color = ColorButton(content.get("color", "#5865F2"))
        v2.addWidget(self.c_color)
        row1.addLayout(v2, 2)
        v3 = QVBoxLayout()
        v3.setSpacing(4)
        v3.addWidget(label("Format", size=12, weight=600, color=COLORS["text2"]))
        sw_row = QHBoxLayout()
        sw_row.setSpacing(8)
        self.c_embed = Switch(bool(content.get("embed", True)))
        sw_row.addWidget(self.c_embed)
        sw_row.addWidget(label("Embed Discord", size=12.5))
        sw_row.addStretch(1)
        v3.addLayout(sw_row)
        row1.addLayout(v3, 2)
        editor.lay.addLayout(row1)

        self.c_ticket_row = QWidget()
        tr = QHBoxLayout(self.c_ticket_row)
        tr.setContentsMargins(0, 0, 0, 0)
        tr.setSpacing(8)
        tr.addWidget(label("Système de tickets affiché", size=12, weight=600, color=COLORS["text2"]))
        self.c_ticket = QComboBox()
        for ts in self.plan.get("ticket_systems", []):
            self.c_ticket.addItem(f"{ts.get('button_emoji', '🎫')}  {ts['name']}", ts["key"])
        if content.get("ticket_key"):
            idx = self.c_ticket.findData(content["ticket_key"])
            if idx >= 0:
                self.c_ticket.setCurrentIndex(idx)
        tr.addWidget(self.c_ticket, 1)
        editor.lay.addWidget(self.c_ticket_row)
        self.c_ticket_row.setVisible(content.get("kind") == "ticket_panel")

        editor.lay.addWidget(label("Titre (affiché en gras dans l'embed)", size=12, weight=600, color=COLORS["text2"]))
        self.c_title = QLineEdit(content.get("title", ""))
        self.c_title.setMaxLength(256)
        self.c_title.setPlaceholderText("Ex. : Règlement du serveur")
        editor.lay.addWidget(self.c_title)

        editor.lay.addWidget(label("Texte du message — variables : {server}, {user} — Markdown Discord : **gras**, *italique*, __souligné__, `code`", size=12, weight=600, color=COLORS["text2"]))
        self.c_body = QPlainTextEdit(content.get("body", ""))
        self.c_body.setPlaceholderText("Rédigez ici le contenu du message…")
        self.c_body.setFixedHeight(170)
        editor.lay.addWidget(self.c_body)

        self.c_kind.currentIndexChanged.connect(lambda i: self._on_content_kind(ch, self.c_kind.currentData()))
        self.c_color.colorChanged.connect(lambda c: self._on_content_field(ch, "color", c))
        self.c_embed.toggled.connect(lambda v: self._on_content_field(ch, "embed", bool(v), True))
        self.c_ticket.currentIndexChanged.connect(lambda i: self._on_content_field(ch, "ticket_key", self.c_ticket.currentData(), True))
        self.c_title.textEdited.connect(lambda t: self._on_content_field(ch, "title", t))
        self.c_body.textChanged.connect(lambda: self._on_content_field(ch, "body", self.c_body.toPlainText()))
        self.content_detail_scroll.add(editor)

        pv_card = Card(padding=16, spacing=10)
        pv_card.add_title("Aperçu du message", "eye", hint="Rendu approximatif dans Discord")
        self.content_preview_holder = QWidget()
        pv_lay = QVBoxLayout(self.content_preview_holder)
        pv_lay.setContentsMargins(0, 0, 0, 0)
        pv_lay.setSpacing(10)
        pv_card.add(self.content_preview_holder)
        self.content_detail_scroll.add(pv_card)
        self.content_detail_scroll.add(None)
        self._update_content_preview()

    def _on_content_kind(self, ch: dict[str, Any], kind: str) -> None:
        content = ch["content"]
        content["kind"] = kind or "none"
        if content["kind"] == "ticket_panel":
            systems = self.plan.get("ticket_systems", [])
            if systems and content.get("ticket_key") not in {t["key"] for t in systems}:
                content["ticket_key"] = systems[0]["key"]
                if hasattr(self, "c_ticket"):
                    self.c_ticket.blockSignals(True)
                    self.c_ticket.setCurrentIndex(max(0, self.c_ticket.findData(content["ticket_key"])))
                    self.c_ticket.blockSignals(False)
            if not systems:
                self.main.toast("Créez d'abord un système de tickets dans la page Tickets.", "warning")
        else:
            content["ticket_key"] = None
        if hasattr(self, "c_ticket_row"):
            self.c_ticket_row.setVisible(content["kind"] == "ticket_panel")
        self._touch()
        self._preview_timer.start()
        self._refresh_tree_label(ch)
        self._refresh_content_button(ch)

    def _on_content_field(self, ch: dict[str, Any], field: str, value: Any, immediate_type: bool = False) -> None:
        if self._loading:
            return
        ch["content"][field] = value
        self._touch()
        self._preview_timer.start()
        if field in ("title", "kind", "ticket_key"):
            self._refresh_tree_label(ch)
            self._refresh_content_button(ch)

    def _refresh_tree_label(self, ch: dict[str, Any]) -> None:
        if not hasattr(self, "tree"):
            return
        for i in range(self.tree.topLevelItemCount()):
            ci = self.tree.topLevelItem(i)
            for j in range(ci.childCount()):
                chi = ci.child(j)
                data = chi.data(0, Qt.ItemDataRole.UserRole)
                if data and data[1] == ch["key"]:
                    has = (ch.get("content") or {}).get("kind", "none") != "none"
                    chi.setText(0, ch["name"] + ("  •" if has else ""))

    def _refresh_content_button(self, ch: dict[str, Any]) -> None:
        b = getattr(self, "_content_buttons", {}).get(ch["key"])
        if b is not None:
            has = (ch.get("content") or {}).get("kind", "none") != "none"
            b.setText("  # " + ch["name"] + ("   •" if has else ""))
            b.setIcon(icon("message", COLORS["accent"] if has else COLORS["text3"], 13))

    def _update_content_preview(self) -> None:
        if not hasattr(self, "content_preview_holder") or self.plan is None or not self.sel_content_ch:
            return
        try:
            lay = self.content_preview_holder.layout()
            clear_layout(lay)
            cat, ch = find_channel(self.plan, self.sel_content_ch)
            if ch is None:
                return
            content = ch.get("content") or {}
            kind = content.get("kind", "none")
            srv_name = self.plan["server"]["name"]
            if kind == "none":
                lay.addWidget(muted("Choisissez un type de contenu (règlement, annonce, message de bienvenue, panneau de tickets…) pour publier un message dans ce salon."))
                return
            if kind == "ticket_panel":
                ts = next((t for t in self.plan.get("ticket_systems", []) if t["key"] == content.get("ticket_key")), None)
                if ts:
                    lay.addWidget(TicketPanelPreview(ts, srv_name))
                else:
                    lay.addWidget(muted("Aucun système de tickets sélectionné."))
                return
            author = QLabel("NX-DisBuild")
            author.setStyleSheet("color: #FFFFFF; font-weight: 700; font-size: 13px; background: transparent;")
            lay.addWidget(author)
            payloads = content_to_messages(content, srv_name)
            if not payloads:
                lay.addWidget(muted("Renseignez un titre ou un texte pour voir l'aperçu du message."))
            for payload in payloads[:4]:
                if payload.get("content"):
                    from ui.widgets_plan import md_to_html
                    c = QLabel(md_to_html(payload["content"]))
                    c.setTextFormat(Qt.TextFormat.RichText)
                    c.setWordWrap(True)
                    c.setStyleSheet("color: #DBDEE1; font-size: 13px; background: transparent;")
                    lay.addWidget(c)
                for emb in payload.get("embeds", []):
                    lay.addWidget(DiscordEmbedPreview(emb))
            if len(payloads) > 4:
                lay.addWidget(small(f"… et {len(payloads) - 4} autre(s) message(s) (limite Discord de 10 embeds)."))
        except RuntimeError:
            pass

    def _clear_content(self, ch_key: str) -> None:
        cat, ch = find_channel(self.plan, ch_key)
        if not ch:
            return
        if not confirm(self, "Vider le message", f"Supprimer le message configuré dans le salon « #{ch['name']} » ?", confirm_label="Vider", danger=True, icon_name="trash"):
            return
        ch["content"] = default_content()
        self._touch()
        self._rebuild_contents_list()
        self._rebuild_structure_tree(self.sel_ch or self.sel_cat)

    def _copy_content(self, src_key: str, dst_key: str) -> None:
        import copy as _copy
        _c1, src = find_channel(self.plan, src_key)
        _c2, dst = find_channel(self.plan, dst_key)
        if not src or not dst:
            return
        content = _copy.deepcopy(src.get("content") or default_content())
        if content.get("kind") == "ticket_panel":
            content["ticket_key"] = None
            content["kind"] = "info"
        dst["content"] = content
        self._touch()
        self._rebuild_contents_list()
        self._rebuild_structure_tree(self.sel_ch or self.sel_cat)
        self.main.toast(f"Message copié depuis #{src['name']}.", "success")

    # ============================================================ EXTRAS
    def _text_channels(self) -> list[dict[str, Any]]:
        out = []
        for cat in self.plan.get("categories", []):
            for ch in cat.get("channels", []):
                if ch.get("type") == "text":
                    out.append(ch)
        return out

    def _build_extras_tab(self, parent_lay: QVBoxLayout) -> None:
        scroll = ScrollArea(spacing=12)
        parent_lay.addWidget(scroll, 1)
        self.extras_scroll = scroll
        plan = self.plan

        # --- Bienvenue
        w_card = Card(padding=16, spacing=10)
        wh = QHBoxLayout()
        wh.addWidget(h3("Message de bienvenue"))
        wh.addStretch(1)
        self.w_enabled = Switch(bool((plan.get("welcome") or {}).get("enabled", False)))
        wh.addWidget(label("Activer", size=12.5, weight=600, color=COLORS["text2"]))
        wh.addWidget(self.w_enabled)
        w_card.lay.addLayout(wh)
        w_card.lay.addWidget(small("Le bot souhaite la bienvenue aux nouveaux membres dans le salon choisi. Variables : {user} (mention), {server} (nom du serveur)."))
        wrow = QHBoxLayout()
        wrow.setSpacing(10)
        wv1 = QVBoxLayout()
        wv1.setSpacing(4)
        wv1.addWidget(label("Salon de bienvenue", size=12, weight=600, color=COLORS["text2"]))
        self.w_channel = QComboBox()
        wv1.addWidget(self.w_channel)
        wrow.addLayout(wv1, 2)
        wv2 = QVBoxLayout()
        wv2.setSpacing(4)
        wv2.addWidget(label("Couleur", size=12, weight=600, color=COLORS["text2"]))
        self.w_color = ColorButton((plan.get("welcome") or {}).get("color", "#5865F2"))
        wv2.addWidget(self.w_color)
        wrow.addLayout(wv2, 1)
        w_card.lay.addLayout(wrow)
        w_card.lay.addWidget(label("Titre", size=12, weight=600, color=COLORS["text2"]))
        self.w_title = QLineEdit()
        self.w_title.setMaxLength(256)
        self.w_title.setPlaceholderText("Bienvenue !")
        w_card.lay.addWidget(self.w_title)
        w_card.lay.addWidget(label("Message", size=12, weight=600, color=COLORS["text2"]))
        self.w_message = QPlainTextEdit()
        self.w_message.setFixedHeight(66)
        self.w_message.setPlaceholderText("Bienvenue {user} sur **{server}** ! Consulte le règlement et présente-toi.")
        w_card.lay.addWidget(self.w_message)
        scroll.add(w_card)

        # --- Modération
        m_card = Card(padding=16, spacing=10)
        mh = QHBoxLayout()
        mh.addWidget(h3("Modération automatique"))
        mh.addStretch(1)
        self.m_enabled = Switch(bool((plan.get("moderation") or {}).get("enabled", False)))
        mh.addWidget(label("Activer", size=12.5, weight=600, color=COLORS["text2"]))
        mh.addWidget(self.m_enabled)
        m_card.lay.addLayout(mh)
        m_card.lay.addWidget(small("Le bot supprime les messages contenant un mot interdit, avertit l'auteur et applique la sanction configurée. Nécessite l'intent privilégié « Message Content »."))
        mrow = QHBoxLayout()
        mrow.setSpacing(10)
        mv1 = QVBoxLayout()
        mv1.setSpacing(4)
        mv1.addWidget(label("Salon de journalisation", size=12, weight=600, color=COLORS["text2"]))
        self.m_log = QComboBox()
        mv1.addWidget(self.m_log)
        mrow.addLayout(mv1, 2)
        mv2 = QVBoxLayout()
        mv2.setSpacing(4)
        mv2.addWidget(label("Message d'avertissement public (optionnel)", size=12, weight=600, color=COLORS["text2"]))
        self.m_warn_msg = QLineEdit()
        self.m_warn_msg.setMaxLength(500)
        self.m_warn_msg.setPlaceholderText("Votre message a été supprimé : langage interdit.")
        mv2.addWidget(self.m_warn_msg)
        mrow.addLayout(mv2, 3)
        m_card.lay.addLayout(mrow)
        m_card.lay.addWidget(label("Mots interdits (un par ligne)", size=12, weight=600, color=COLORS["text2"]))
        self.m_words = QPlainTextEdit()
        self.m_words.setFixedHeight(76)
        self.m_words.setPlaceholderText("mot1\nmot2\ninsulte")
        m_card.lay.addWidget(self.m_words)
        sh = QHBoxLayout()
        sh.addWidget(label("Sanctions par infraction", size=12, weight=600, color=COLORS["text2"]))
        sh.addStretch(1)
        sh.addWidget(btn("Ajouter une sanction", "plus", "soft", size="sm", on_click=self._add_sanction))
        m_card.lay.addLayout(sh)
        self.sanctions_box = QVBoxLayout()
        self.sanctions_box.setSpacing(6)
        m_card.lay.addLayout(self.sanctions_box)
        scroll.add(m_card)

        # --- Messages automatiques
        a_card = Card(padding=16, spacing=10)
        ah = QHBoxLayout()
        ah.addWidget(h3("Réponses automatiques"))
        ah.addStretch(1)
        ah.addWidget(btn("Ajouter une réponse", "plus", "soft", size="sm", on_click=self._add_auto))
        a_card.lay.addLayout(ah)
        a_card.lay.addWidget(small("Le bot répond automatiquement lorsqu'un message contient le déclencheur (ou lui correspond exactement)."))
        self.autos_box = QVBoxLayout()
        self.autos_box.setSpacing(6)
        a_card.lay.addLayout(self.autos_box)
        scroll.add(a_card)

        # --- Notes
        n_card = Card(padding=16, spacing=8)
        n_card.add_title("Notes internes du plan", "file", hint="Non déployées sur Discord")
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setFixedHeight(70)
        self.notes_edit.setPlaceholderText("Une note par ligne : idées, points à vérifier, éléments à créer manuellement…")
        n_card.lay.addWidget(self.notes_edit)
        scroll.add(n_card)
        scroll.add(None)

        # Liaisons
        self.w_enabled.toggled.connect(lambda v: self._set_welcome("enabled", bool(v)))
        self.w_channel.currentIndexChanged.connect(lambda i: self._set_welcome("channel_key", self.w_channel.currentData()))
        self.w_color.colorChanged.connect(lambda c: self._set_welcome("color", c))
        self.w_title.textEdited.connect(lambda t: self._set_welcome("title", t))
        self.w_message.textChanged.connect(lambda: self._set_welcome("message", self.w_message.toPlainText()))
        self.m_enabled.toggled.connect(lambda v: self._set_mod("enabled", bool(v)))
        self.m_log.currentIndexChanged.connect(lambda i: self._set_mod("log_channel_key", self.m_log.currentData()))
        self.m_warn_msg.textEdited.connect(lambda t: self._set_mod("warn_message", t))
        self.m_words.textChanged.connect(lambda: self._set_mod("forbidden_words", [w.strip().lower() for w in self.m_words.toPlainText().splitlines() if w.strip()][:200]))
        self.notes_edit.textChanged.connect(self._on_notes_changed)

    def _refresh_extras_widgets(self) -> None:
        if not hasattr(self, "extras_scroll") or self.plan is None:
            return
        self._loading = True
        try:
            chans = self._text_channels()
            w = self.plan.setdefault("welcome", {})
            m = self.plan.setdefault("moderation", {})
            for combo, current in ((self.w_channel, w.get("channel_key")), (self.m_log, m.get("log_channel_key"))):
                combo.blockSignals(True)
                combo.clear()
                combo.addItem("Aucun salon", None)
                for ch in chans:
                    combo.addItem(f"# {ch['name']}", ch["key"])
                idx = combo.findData(current)
                combo.setCurrentIndex(idx if idx >= 0 else 0)
                combo.blockSignals(False)
            self.w_enabled.blockSignals(True)
            self.w_enabled.setChecked(bool(w.get("enabled", False)))
            self.w_enabled.blockSignals(False)
            self.w_color.blockSignals(True)
            self.w_color.set_color(w.get("color", "#5865F2"), emit=False)
            self.w_color.blockSignals(False)
            self.w_title.blockSignals(True)
            self.w_title.setText(w.get("title", "Bienvenue !"))
            self.w_title.blockSignals(False)
            self.w_message.blockSignals(True)
            self.w_message.setPlainText(w.get("message", ""))
            self.w_message.blockSignals(False)
            self.m_enabled.blockSignals(True)
            self.m_enabled.setChecked(bool(m.get("enabled", False)))
            self.m_enabled.blockSignals(False)
            self.m_warn_msg.blockSignals(True)
            self.m_warn_msg.setText(m.get("warn_message", ""))
            self.m_warn_msg.blockSignals(False)
            self.m_words.blockSignals(True)
            self.m_words.setPlainText("\n".join(m.get("forbidden_words", [])))
            self.m_words.blockSignals(False)
            self._rebuild_sanctions()
            self._rebuild_autos()
            self.notes_edit.blockSignals(True)
            self.notes_edit.setPlainText("\n".join(self.plan.get("notes", [])))
            self.notes_edit.blockSignals(False)
        finally:
            self._loading = False

    def _set_welcome(self, field: str, value: Any) -> None:
        if self._loading or self.plan is None:
            return
        self.plan.setdefault("welcome", {})[field] = value
        self._touch()

    def _set_mod(self, field: str, value: Any) -> None:
        if self._loading or self.plan is None:
            return
        self.plan.setdefault("moderation", {})[field] = value
        self._touch()

    def _on_notes_changed(self) -> None:
        if self._loading or self.plan is None:
            return
        notes = [ln.strip()[:500] for ln in self.notes_edit.toPlainText().splitlines() if ln.strip()][:20]
        self.plan["notes"] = notes
        self._touch()

    # --- sanctions
    def _rebuild_sanctions(self) -> None:
        from PySide6.QtWidgets import QCheckBox
        clear_layout(self.sanctions_box)
        sanctions = (self.plan.get("moderation") or {}).get("sanctions", [])
        if not sanctions:
            self.sanctions_box.addWidget(small("Aucune sanction configurée : le bot supprime le message et avertit l'auteur."))
            return
        for i, san in enumerate(sanctions):
            fr = QFrame()
            fr.setObjectName("inset")
            r = QHBoxLayout(fr)
            r.setContentsMargins(10, 7, 8, 7)
            r.setSpacing(8)
            viol = QLineEdit(san.get("violation", ""))
            viol.setPlaceholderText("Infraction (ex. insulte, spam, publicité)")
            viol.setMaxLength(100)
            viol.textEdited.connect(lambda t, idx=i: self._set_sanction(idx, "violation", t))
            r.addWidget(viol, 3)
            act = QComboBox()
            for key in SANCTION_ACTIONS:
                act.addItem(SANCTION_LABELS[key], key)
            act.setCurrentIndex(max(0, act.findData(san.get("action", "warn"))))
            r.addWidget(act, 2)
            dur = QSpinBox()
            dur.setRange(1, 40320)
            dur.setSuffix(" min")
            dur.setValue(int(san.get("duration_minutes") or 60))
            dur.setVisible(san.get("action") == "mute")
            r.addWidget(dur, 1)

            def _action_changed(_idx: int, idx: int = i, combo: QComboBox = act, spin: QSpinBox = dur) -> None:
                self._set_sanction(idx, "action", combo.currentData())
                spin.setVisible(combo.currentData() == "mute")

            act.currentIndexChanged.connect(_action_changed)
            dur.valueChanged.connect(lambda v, idx=i: self._set_sanction(idx, "duration_minutes", int(v)))
            r.addWidget(icon_button("trash", "Retirer la sanction", size=28, icon_size=14, color="#FF858A",
                                    on_click=lambda checked=False, idx=i: self._remove_sanction(idx)))
            self.sanctions_box.addWidget(fr)

    def _set_sanction(self, idx: int, field: str, value: Any) -> None:
        if self._loading or self.plan is None:
            return
        sans = self.plan.get("moderation", {}).get("sanctions", [])
        if 0 <= idx < len(sans):
            sans[idx][field] = value
            if field == "violation":
                sans[idx]["violation"] = str(value or "").strip()[:100]
            self._touch()

    def _add_sanction(self) -> None:
        mod = self.plan.setdefault("moderation", {})
        sans = mod.setdefault("sanctions", [])
        if len(sans) >= 30:
            self.main.toast("Limite de 30 sanctions atteinte.", "warning")
            return
        sans.append({"violation": "Spam", "action": "warn", "duration_minutes": 60})
        self._loading = True
        self._rebuild_sanctions()
        self._loading = False
        self._touch()

    def _remove_sanction(self, idx: int) -> None:
        sans = self.plan.get("moderation", {}).get("sanctions", [])
        if 0 <= idx < len(sans):
            sans.pop(idx)
        self._loading = True
        self._rebuild_sanctions()
        self._loading = False
        self._touch()

    # --- messages automatiques
    def _rebuild_autos(self) -> None:
        clear_layout(self.autos_box)
        autos = self.plan.get("auto_messages", [])
        if not autos:
            self.autos_box.addWidget(small("Aucune réponse automatique. Exemple : déclencheur « ip » → réponse « L'adresse IP du serveur est play.exemple.fr »."))
            return
        chans = self._text_channels()
        for i, a in enumerate(autos):
            fr = QFrame()
            fr.setObjectName("inset")
            r = QHBoxLayout(fr)
            r.setContentsMargins(10, 7, 8, 7)
            r.setSpacing(8)
            trig = QLineEdit(a.get("trigger", ""))
            trig.setPlaceholderText("Déclencheur (ex. ip, horaires, règlement)")
            trig.setMaxLength(100)
            trig.textEdited.connect(lambda t, idx=i: self._set_auto(idx, "trigger", t))
            r.addWidget(trig, 2)
            resp = QLineEdit(a.get("response", ""))
            resp.setPlaceholderText("Réponse du bot")
            resp.setMaxLength(1500)
            resp.textEdited.connect(lambda t, idx=i: self._set_auto(idx, "response", t))
            r.addWidget(resp, 4)
            match = QComboBox()
            match.addItem("Contient", "contains")
            match.addItem("Exact", "exact")
            match.setCurrentIndex(max(0, match.findData(a.get("match", "contains"))))
            match.currentIndexChanged.connect(lambda _i, idx=i, c=match: self._set_auto(idx, "match", c.currentData()))
            r.addWidget(match)
            chc = QComboBox()
            chc.addItem("Tous les salons", None)
            for ch in chans:
                chc.addItem(f"# {ch['name']}", ch["key"])
            cur = (a.get("channel_keys") or [None])[0]
            idxc = chc.findData(cur)
            chc.setCurrentIndex(idxc if idxc >= 0 else 0)
            chc.currentIndexChanged.connect(lambda _i, idx=i, c=chc: self._set_auto(idx, "channel_keys", [c.currentData()] if c.currentData() else []))
            r.addWidget(chc, 2)
            r.addWidget(icon_button("trash", "Retirer la réponse", size=28, icon_size=14, color="#FF858A",
                                    on_click=lambda checked=False, idx=i: self._remove_auto(idx)))
            self.autos_box.addWidget(fr)

    def _set_auto(self, idx: int, field: str, value: Any) -> None:
        if self._loading or self.plan is None:
            return
        autos = self.plan.get("auto_messages", [])
        if 0 <= idx < len(autos):
            autos[idx][field] = value
            if field in ("trigger", "response"):
                autos[idx][field] = str(value or "").strip()[:100 if field == "trigger" else 1500]
            self._touch()

    def _add_auto(self) -> None:
        if self.plan is None:
            return
        autos = self.plan.setdefault("auto_messages", [])
        if len(autos) >= 40:
            self.main.toast("Limite de 40 réponses automatiques atteinte.", "warning")
            return
        from core.plan import new_key
        autos.append({"key": new_key(self.plan, "auto"), "trigger": "", "response": "", "match": "contains", "channel_keys": []})
        self._loading = True
        self._rebuild_autos()
        self._loading = False
        self._touch()

    def _remove_auto(self, idx: int) -> None:
        autos = self.plan.get("auto_messages", [])
        if 0 <= idx < len(autos):
            autos.pop(idx)
        self._loading = True
        self._rebuild_autos()
        self._loading = False
        self._touch()

    # ============================================================ APERÇU
    def _build_preview_tab(self, parent_lay: QVBoxLayout) -> None:
        card = Card(padding=16, spacing=10)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(h3("Aperçu du serveur"))
        self.preview_info = label("", name="small", wrap=False)
        head.addWidget(self.preview_info)
        head.addStretch(1)
        head.addWidget(btn("Actualiser", "refresh", "ghost", size="sm", on_click=lambda: self._switch_tab("preview")))
        card.lay.addLayout(head)
        self.preview_w = ServerPreview()
        card.lay.addWidget(self.preview_w, 1)
        parent_lay.addWidget(card, 1)

    def _preview_summary(self) -> str:
        if not self.plan:
            return ""
        from core.plan import count_stats
        st = count_stats(self.plan)
        return f"{st['roles']} rôles · {st['categories']} catégories · {st['text']} salons texte · {st['voice']} vocaux · {st['contents']} message(s)"

    # ================================================================== HOOKS
    def on_show(self, **kwargs: Any) -> None:
        srv = self.ctx.active_server()
        new_id = srv["id"] if srv else None
        if new_id != self.server_id:
            self._autosave.stop()
            self._refresh_page()
        elif self.plan is not None and not self.dirty:
            # Le plan a pu changer ailleurs (IA, permissions, tickets, sauvegarde…) : recharger s'il diffère
            # pour ne pas écraser ces modifications au prochain enregistrement automatique.
            if srv and srv.get("plan") and srv.get("updated_at") != self._loaded_updated_at:
                self._refresh_page()
        if self.plan is not None and self._tab == "preview":
            self._switch_tab("preview", refresh=True)

    def on_topic(self, topic: str) -> None:
        if self._saving:
            return
        if topic in ("active_server", "servers"):
            srv = self.ctx.active_server()
            new_id = srv["id"] if srv else None
            if new_id != self.server_id:
                self._autosave.stop()
                self._refresh_page()
        elif topic.startswith("server:"):
            return

    def on_close(self) -> None:
        self._autosave.stop()
        if self.dirty:
            self._do_autosave()
