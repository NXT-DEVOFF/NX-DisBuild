"""Page Tickets : systèmes de tickets du serveur actif, aperçu du panneau, publication via un bot."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView, QAbstractItemView,
)

from core import vps as vps_core
from core.permissions import EVERYONE
from core.plan import (
    TICKET_TYPE_EMOJI, TICKET_TYPE_LABELS, TICKET_TYPES, clone_plan, default_ticket_system, find_role,
    new_key, ordered_roles,
)
from core.utils import human_datetime, relative_time, truncate
from generators.content import ticket_panel_message
from ui.components import (
    Card, ColorButton, EmptyState, PageHeader, Pill, ScrollArea, SearchBar, btn, confirm, confirm_option, h3,
    icon_button, label, muted, row, section_label, small, alert,
)
from ui.icons import pixmap
from ui.theme import COLORS, refresh_style
from ui.widgets_plan import TicketPanelPreview
from ui.workers import FnWorker, fetch_text_channels_task, post_ticket_panel_task


class TicketsPage(QWidget):
    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self.server_id: int | None = None
        self.plan: dict[str, Any] | None = None
        self.dirty = False
        self._loading = False
        self._workers: list[FnWorker] = []
        self._channels: list[dict[str, Any]] = []
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(220)
        self._preview_timer.timeout.connect(self._update_preview)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(12)
        self.header = PageHeader("Tickets", "Créez des systèmes de tickets, prévisualisez les panneaux et publiez-les sur Discord avec votre bot.")
        self.sync_btn = btn("Synchroniser le VPS", "server",
                            tooltip="Lire les tickets, avertissements et sanctions enregistrés par les bots hébergés sur le VPS",
                            on_click=lambda: self.main.sync_vps_activity(manual=True))
        self.header.add_action(self.sync_btn)
        self.save_btn = btn("Enregistrer", "save", "primary", on_click=self._save)
        self.header.add_action(self.save_btn)
        self.dirty_pill = Pill("Enregistré", "muted", "check")
        self.header.add_action(self.dirty_pill)
        root.addWidget(self.header)

        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 0, 0)
        self.body_lay.setSpacing(10)
        root.addWidget(self.body, 1)
        self._build_body()

    # ------------------------------------------------------------ construction
    def _build_body(self) -> None:
        from ui.components import clear_layout
        clear_layout(self.body_lay)
        self.system_buttons: dict[str, QPushButton] = {}
        self._channels = []
        if self.ctx.active_server() is None:
            self.body_lay.addWidget(EmptyState(
                "ticket", "Aucun serveur actif",
                "Créez ou sélectionnez un serveur pour configurer ses systèmes de tickets.",
                btn("Ouvrir le Studio IA", "sparkles", "primary", on_click=lambda: self.main.navigate("studio")),
            ))
            self.save_btn.setEnabled(False)
            self._set_dirty(False)
            return

        split = QHBoxLayout()
        split.setSpacing(12)
        self.body_lay.addLayout(split, 1)

        # -------- Colonne gauche : liste des systèmes
        left = Card(padding=14, spacing=10)
        left.setFixedWidth(286)
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(h3("Systèmes"))
        head.addStretch(1)
        self.add_btn = btn("Nouveau", "plus", "soft", size="sm")
        menu = QMenu(self.add_btn)
        for ttype in TICKET_TYPES:
            act = menu.addAction(f"{TICKET_TYPE_EMOJI.get(ttype, '🎫')}  {TICKET_TYPE_LABELS.get(ttype, ttype)}")
            act.triggered.connect(lambda checked=False, t=ttype: self._add_system(t))
        self.add_btn.setMenu(menu)
        head.addWidget(self.add_btn)
        left.lay.addLayout(head)
        self.list_scroll = ScrollArea(spacing=4, margins=(0, 0, 4, 0))
        left.lay.addWidget(self.list_scroll, 1)
        left.lay.addWidget(small("Chaque système crée un panneau avec un bouton d'ouverture et un salon privé par ticket."))
        split.addWidget(left)

        # -------- Colonne droite : éditeur
        self.detail = ScrollArea(spacing=12)
        split.addWidget(self.detail, 1)

        self._build_detail()
        self._refresh_list()

    def _build_detail(self) -> None:
        self.detail.clear()
        plan = self.plan
        srv = self.ctx.active_server()
        if plan is None or srv is None:
            return
        systems = plan.get("ticket_systems", [])
        if not systems:
            self.detail.add(EmptyState(
                "ticket", "Aucun système de tickets",
                "Créez un premier système avec le bouton « Nouveau » (Support, Recrutement, Candidature…).",
                btn("Créer un système de support", "plus", "primary", on_click=lambda: self._add_system("support")),
            ))
            self.current_key = None
            return
        if not getattr(self, "current_key", None) or not any(t["key"] == self.current_key for t in systems):
            self.current_key = systems[0]["key"]
        ts = self._current()
        if ts is None:
            return

        # --- Aperçu du panneau
        prev_card = Card(padding=16, spacing=10)
        prev_card.add_title("Aperçu du panneau", "eye", hint="Rendu approximatif tel qu'il apparaîtra dans Discord")
        self.preview_holder = QWidget()
        ph = QHBoxLayout(self.preview_holder)
        ph.setContentsMargins(0, 0, 0, 0)
        ph.addWidget(TicketPanelPreview(ts, srv["name"]))
        ph.addStretch(1)
        prev_card.add(self.preview_holder)
        self.detail.add(prev_card)

        # --- Configuration
        cfg = Card(padding=16, spacing=10)
        cfg.add_title("Configuration du système", "sliders")
        grid = QHBoxLayout()
        grid.setSpacing(10)
        c1 = QVBoxLayout()
        c1.setSpacing(4)
        c1.addWidget(label("Nom du système", size=12, weight=600, color=COLORS["text2"]))
        self.f_name = QLineEdit(ts["name"])
        self.f_name.setMaxLength(80)
        c1.addWidget(self.f_name)
        c2 = QVBoxLayout()
        c2.setSpacing(4)
        c2.addWidget(label("Type", size=12, weight=600, color=COLORS["text2"]))
        self.f_type = QComboBox()
        for ttype in TICKET_TYPES:
            self.f_type.addItem(f"{TICKET_TYPE_EMOJI.get(ttype, '🎫')}  {TICKET_TYPE_LABELS.get(ttype, ttype)}", ttype)
        idx = self.f_type.findData(ts.get("type", "support"))
        self.f_type.setCurrentIndex(max(0, idx))
        c2.addWidget(self.f_type)
        grid.addLayout(c1, 3)
        grid.addLayout(c2, 2)
        cfg.lay.addLayout(grid)

        cfg.lay.addWidget(label("Titre de l'embed", size=12, weight=600, color=COLORS["text2"]))
        self.f_title = QLineEdit(ts.get("title", ""))
        cfg.lay.addWidget(self.f_title)

        cfg.lay.addWidget(label("Description", size=12, weight=600, color=COLORS["text2"]))
        self.f_desc = QPlainTextEdit(ts.get("description", ""))
        self.f_desc.setFixedHeight(76)
        cfg.lay.addWidget(self.f_desc)

        row_btn = QHBoxLayout()
        row_btn.setSpacing(10)
        bc1 = QVBoxLayout()
        bc1.setSpacing(4)
        bc1.addWidget(label("Texte du bouton", size=12, weight=600, color=COLORS["text2"]))
        self.f_button = QLineEdit(ts.get("button_label", "Ouvrir un ticket"))
        self.f_button.setMaxLength(80)
        bc1.addWidget(self.f_button)
        bc2 = QVBoxLayout()
        bc2.setSpacing(4)
        bc2.addWidget(label("Emoji", size=12, weight=600, color=COLORS["text2"]))
        self.f_emoji = QLineEdit(ts.get("button_emoji", "🎫"))
        self.f_emoji.setMaxLength(8)
        self.f_emoji.setFixedWidth(78)
        bc2.addWidget(self.f_emoji)
        bc3 = QVBoxLayout()
        bc3.setSpacing(4)
        bc3.addWidget(label("Couleur", size=12, weight=600, color=COLORS["text2"]))
        self.f_color = ColorButton(ts.get("color", "#5865F2"))
        bc3.addWidget(self.f_color)
        row_btn.addLayout(bc1, 3)
        row_btn.addLayout(bc2, 0)
        row_btn.addLayout(bc3, 2)
        cfg.lay.addLayout(row_btn)

        row_cat = QHBoxLayout()
        row_cat.setSpacing(10)
        cc1 = QVBoxLayout()
        cc1.setSpacing(4)
        cc1.addWidget(label("Catégorie Discord des tickets", size=12, weight=600, color=COLORS["text2"]))
        self.f_cat = QLineEdit(ts.get("category_name", "TICKETS"))
        self.f_cat.setMaxLength(100)
        cc1.addWidget(self.f_cat)
        row_cat.addLayout(cc1, 1)
        cfg.lay.addLayout(row_cat)

        cfg.lay.addWidget(label("Rôles du staff autorisés à voir et gérer les tickets", size=12, weight=600, color=COLORS["text2"]))
        roles_wrap = QWidget()
        from ui.components import FlowLayout
        roles_lay = FlowLayout(roles_wrap, h_spacing=6, v_spacing=6)
        self.role_chips: dict[str, QPushButton] = {}
        support_keys = set(ts.get("support_role_keys", []))
        for r in reversed(ordered_roles(plan)):
            if r.get("everyone"):
                continue
            chip = btn("  " + r["name"], None, "chip", size="sm", checkable=True, icon_color=None)
            chip.setChecked(r["key"] in support_keys)
            chip.clicked.connect(self._schedule_preview)
            self.role_chips[r["key"]] = chip
            roles_lay.addWidget(chip)
        if not self.role_chips:
            roles_lay.addWidget(small("Aucun rôle personnalisé dans le plan : les tickets seront visibles par les administrateurs du serveur."))
        cfg.lay.addWidget(roles_wrap)

        cfg.lay.addWidget(label("Message d'accueil dans le salon du ticket (optionnel)", size=12, weight=600, color=COLORS["text2"]))
        self.f_welcome = QPlainTextEdit(ts.get("welcome_message", ""))
        self.f_welcome.setFixedHeight(64)
        self.f_welcome.setPlaceholderText("Laissez vide pour utiliser le message par défaut.")
        cfg.lay.addWidget(self.f_welcome)

        qhead = QHBoxLayout()
        qhead.addWidget(label("Questions posées à l'ouverture (optionnel, max 5)", size=12, weight=600, color=COLORS["text2"]))
        qhead.addStretch(1)
        self.q_add_btn = btn("Ajouter une question", "plus", size="xs", on_click=self._add_question)
        qhead.addWidget(self.q_add_btn)
        cfg.lay.addLayout(qhead)
        self.questions_box = QVBoxLayout()
        self.questions_box.setSpacing(6)
        cfg.lay.addLayout(self.questions_box)
        self._rebuild_questions(ts.get("questions", []))
        self.detail.add(cfg)

        # --- Publication Discord
        self._build_publish_card(ts, srv)

        # --- Historique des tickets
        self.detail.add(self._build_tickets_card(srv))

        # Liaisons des champs
        self.f_name.textEdited.connect(lambda t: self._apply_fields(ts, name=t))
        self.f_type.currentIndexChanged.connect(lambda i: self._apply_fields(ts, ttype=self.f_type.currentData()))
        self.f_title.textEdited.connect(lambda t: self._apply_fields(ts, title=t))
        self.f_desc.textChanged.connect(lambda: self._apply_fields(ts, description=self.f_desc.toPlainText()))
        self.f_button.textEdited.connect(lambda t: self._apply_fields(ts, button_label=t))
        self.f_emoji.textEdited.connect(lambda t: self._apply_fields(ts, button_emoji=t))
        self.f_color.colorChanged.connect(lambda c: self._apply_fields(ts, color=c))
        self.f_cat.textEdited.connect(lambda t: self._apply_fields(ts, category_name=t))
        self.f_welcome.textChanged.connect(lambda: self._apply_fields(ts, welcome_message=self.f_welcome.toPlainText()))

    def _build_publish_card(self, ts: dict[str, Any], srv: dict[str, Any]) -> None:
        card = Card(padding=16, spacing=10)
        card.add_title("Publication du panneau sur Discord", "send", hint="Le panneau est publié par un bot, dans un salon textuel du serveur déployé")
        self.bot_combo = None
        self.channel_combo = None
        self.channel_edit = None
        self.publish_btn = None
        self.unpublish_btn = None

        rows = {r["key"]: r for r in self.ctx.db.list_ticket_systems(self.server_id)}
        db_row = next((r for r in rows.values() if r["key"] == ts["key"]), None)
        published = bool(db_row and db_row.get("panel_message_id"))

        if not srv.get("guild_id"):
            info = row(
                QLabel(), small("Ce serveur n'a pas encore été déployé sur Discord. Déployez d'abord la structure pour obtenir un identifiant de serveur."),
                btn("Aller au déploiement", "rocket", "soft", size="sm", on_click=lambda: self.main.open_server(self.server_id, "deploy")),
                spacing=10,
            )
            info.findChildren(QLabel)[0].setPixmap(pixmap("info", COLORS["amber"], 16))
            card.lay.addWidget(info)
            self.detail.add(card)
            return

        bots = [b for b in self.ctx.db.list_bots() if b.get("token_ref") and self.ctx.vault.has_secret(b["token_ref"])]
        if not bots:
            info = row(
                QLabel(), small("Aucun bot avec un jeton enregistré. Ajoutez un bot Discord pour publier les panneaux et gérer les tickets."),
                btn("Ouvrir la page Bots", "bot", "soft", size="sm", on_click=lambda: self.main.navigate("bots")),
                spacing=10,
            )
            info.findChildren(QLabel)[0].setPixmap(pixmap("info", COLORS["amber"], 16))
            card.lay.addWidget(info)
            self.detail.add(card)
            return

        guild_id = str(srv["guild_id"])
        if published:
            card.lay.addWidget(row(Pill("Panneau publié", "ok", "check"), small(f"Message ID : {db_row['panel_message_id']} · salon : {db_row.get('panel_channel_id') or '—'}"), spacing=8))

        line1 = QHBoxLayout()
        line1.setSpacing(10)
        v1 = QVBoxLayout()
        v1.setSpacing(4)
        v1.addWidget(label("Bot", size=12, weight=600, color=COLORS["text2"]))
        self.bot_combo = QComboBox()
        for b in bots:
            self.bot_combo.addItem(f"{b['name']}" + (f" (@{b['username']})" if b.get("username") else ""), b["id"])
        v1.addWidget(self.bot_combo)
        line1.addLayout(v1, 2)
        v2 = QVBoxLayout()
        v2.setSpacing(4)
        v2.addWidget(label("Identifiant du serveur Discord", size=12, weight=600, color=COLORS["text2"]))
        gid = QLineEdit(guild_id)
        gid.setReadOnly(True)
        v2.addWidget(gid)
        line1.addLayout(v2, 2)
        card.lay.addLayout(line1)

        v3 = QVBoxLayout()
        v3.setSpacing(4)
        ch_head = QHBoxLayout()
        ch_head.addWidget(label("Salon textuel de publication", size=12, weight=600, color=COLORS["text2"]))
        ch_head.addStretch(1)
        self.load_channels_btn = btn("Charger les salons du serveur", "refresh", size="xs", on_click=self._load_channels)
        ch_head.addWidget(self.load_channels_btn)
        v3.addLayout(ch_head)
        self.channel_combo = QComboBox()
        self.channel_combo.setEditable(True)
        self.channel_combo.lineEdit().setPlaceholderText("Chargez les salons ou saisissez l'identifiant d'un salon")
        if db_row and db_row.get("panel_channel_id"):
            self.channel_combo.addItem(f"Salon actuel ({db_row['panel_channel_id']})", str(db_row["panel_channel_id"]))
        self.channel_combo.addItem("", "")
        v3.addWidget(self.channel_combo)
        card.lay.addLayout(v3)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.publish_btn = btn("Republier le panneau" if published else "Publier le panneau", "send", "primary", on_click=self._publish)
        actions.addWidget(self.publish_btn)
        if published:
            self.unpublish_btn = btn("Retirer la publication", "x", "danger", on_click=self._unpublish)
            actions.addWidget(self.unpublish_btn)
        actions.addStretch(1)
        card.lay.addLayout(actions)
        card.lay.addWidget(small("L'enregistrement du système est automatique avant la publication. L'ancien panneau est supprimé puis republié."))
        self.detail.add(card)

    def _build_tickets_card(self, srv: dict[str, Any]) -> Card:
        card = Card(padding=16, spacing=10)
        card.add_title("Tickets du serveur", "inbox", hint="Historique des tickets ouverts via vos panneaux")
        tickets = [t for t in self.ctx.db.list_tickets(limit=400) if t.get("server_id") == self.server_id]
        if not tickets:
            card.add(small("Aucun ticket pour l'instant. Les tickets ouverts via un panneau publié par votre bot apparaîtront ici."))
            return card
        table = QTableWidget(len(tickets), 6)
        table.setHorizontalHeaderLabels(["Date", "Type", "Sujet", "Ouvreur", "Statut", "Origine"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setShowGrid(False)
        table.verticalHeader().setDefaultSectionSize(34)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        try:
            bots = {int(b["id"]): b for b in self.ctx.db.list_bots()}
        except Exception:
            bots = {}
        for i, t in enumerate(tickets[:60]):
            table.setItem(i, 0, QTableWidgetItem(human_datetime(t.get("created_at"))))
            table.setItem(i, 1, QTableWidgetItem(f"{TICKET_TYPE_EMOJI.get(t.get('type', 'support'), '🎫')} {TICKET_TYPE_LABELS.get(t.get('type', 'support'), t.get('type', ''))}"))
            table.setItem(i, 2, QTableWidgetItem(truncate(t.get("subject") or "—", 60)))
            table.setItem(i, 3, QTableWidgetItem(t.get("opener_name") or t.get("opener_id") or "—"))
            status = QTableWidgetItem("Ouvert" if t.get("status") == "open" else "Fermé")
            status.setForeground(__import__("PySide6.QtGui", fromlist=["QColor"]).QColor("#74E08E" if t.get("status") == "open" else COLORS["text3"]))
            table.setItem(i, 4, status)
            origin = QTableWidgetItem(vps_core.activity_origin_label(self.ctx, t, bots))
            origin.setForeground(__import__("PySide6.QtGui", fromlist=["QColor"]).QColor(COLORS["accent"] if t.get("source_bot_id") else COLORS["text3"]))
            table.setItem(i, 5, origin)
        table.setFixedHeight(min(60, len(tickets)) * 34 + 44)
        card.add(table)
        return card

    # -------------------------------------------------------------- données
    def _current(self) -> dict[str, Any] | None:
        if not self.plan or not getattr(self, "current_key", None):
            return None
        return next((t for t in self.plan.get("ticket_systems", []) if t["key"] == self.current_key), None)

    def _load_server(self) -> None:
        srv = self.ctx.active_server()
        self.server_id = srv["id"] if srv else None
        self.plan = clone_plan(srv["plan"]) if srv and srv.get("plan") else None
        self.current_key = None
        self.dirty = False
        self._set_dirty(False)

    def _refresh_list(self) -> None:
        self.list_scroll.clear()
        self.system_buttons = {}
        if not self.plan:
            return
        db_rows = {r["key"]: r for r in self.ctx.db.list_ticket_systems(self.server_id)} if self.server_id else {}
        systems = self.plan.get("ticket_systems", [])
        if not systems:
            self.list_scroll.add(small("Aucun système pour ce serveur."))
            return
        for ts in systems:
            selected = ts["key"] == getattr(self, "current_key", None)
            b = QPushButton()
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(46)
            b.setStyleSheet(
                "QPushButton { text-align: left; padding: 4px 10px; border-radius: 9px; background: %s; border: 1px solid %s; color: %s; font-weight: 600; }"
                "QPushButton:hover { background: #1D2532; border-color: #3A4458; }"
                % ("rgba(109,124,255,0.16)" if selected else "transparent", COLORS["accent"] if selected else "transparent", "#FFFFFF" if selected else "#C9D0DC")
            )
            emoji = ts.get("button_emoji") or TICKET_TYPE_EMOJI.get(ts.get("type", "support"), "🎫")
            name = ts.get("name", "Système")
            pub = "  · publié" if (db_rows.get(ts["key"]) or {}).get("panel_message_id") else ""
            b.setText(f"{emoji}  {name}{pub}\n     {TICKET_TYPE_LABELS.get(ts.get('type', 'support'), ts.get('type', ''))}{pub and ''}")
            b.setIcon(pixmap("check", COLORS["green"], 13) if pub else pixmap("ticket", COLORS["text3"], 13))
            b.setToolTip("Panneau publié" if pub else "Panneau non publié")
            b.clicked.connect(lambda checked=False, k=ts["key"]: self._select(k))
            self.list_scroll.add(b)
            self.system_buttons[ts["key"]] = b

    def _select(self, key: str) -> None:
        self.current_key = key
        self._refresh_list()
        self._build_detail()

    def _set_dirty(self, dirty: bool) -> None:
        self.dirty = dirty
        self.save_btn.setEnabled(dirty)
        if dirty:
            self.dirty_pill.set("Modifications non enregistrées", "warn", "edit")
        else:
            self.dirty_pill.set("Enregistré", "muted", "check")

    def _apply_fields(self, ts: dict[str, Any], **fields: Any) -> None:
        if self._loading:
            return
        for k, v in fields.items():
            if k == "ttype":
                ts["type"] = v or "support"
            elif k in ("name", "title", "button_label", "button_emoji", "category_name"):
                ts[k] = str(v or "").strip() if k != "button_emoji" else str(v or "🎫")
            elif k in ("description", "welcome_message", "color"):
                ts[k] = v
        if "name" in fields:
            ts["name"] = ts["name"] or "Système"
            if ts["key"] in self.system_buttons:
                self._refresh_list()
        self._set_dirty(True)
        self._schedule_preview()

    def _schedule_preview(self) -> None:
        self._preview_timer.start()

    def _update_preview(self) -> None:
        ts = self._current()
        srv = self.ctx.active_server()
        if ts is None or srv is None or not hasattr(self, "preview_holder"):
            return
        try:
            ph = self.preview_holder.layout()
            while ph.count():
                it = ph.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
            ph.addWidget(TicketPanelPreview(ts, srv["name"]))
            ph.addStretch(1)
        except RuntimeError:
            pass

    # -------------------------------------------------------------- questions
    def _rebuild_questions(self, questions: list[str]) -> None:
        from ui.components import clear_layout
        clear_layout(self.questions_box)
        ts = self._current()
        if ts is None:
            return
        ts["questions"] = list(questions)
        if not questions:
            self.questions_box.addWidget(small("Aucune question : le membre décrit librement sa demande."))
        for i, q in enumerate(questions):
            line = QHBoxLayout()
            line.setSpacing(6)
            edit = QLineEdit(q)
            edit.setPlaceholderText(f"Question {i + 1} (ex. « Votre pseudo en jeu ? »)")
            edit.setMaxLength(200)
            edit.textEdited.connect(lambda t, idx=i: self._set_question(idx, t))
            line.addWidget(edit, 1)
            line.addWidget(icon_button("trash", "Retirer la question", size=28, icon_size=14, color="#FF858A",
                                       on_click=lambda checked=False, idx=i: self._remove_question(idx)))
            self.questions_box.addLayout(line)

    def _set_question(self, idx: int, text: str) -> None:
        ts = self._current()
        if ts is None or idx >= len(ts.get("questions", [])):
            return
        ts["questions"][idx] = text.strip()[:200]
        self._set_dirty(True)

    def _add_question(self) -> None:
        ts = self._current()
        if ts is None:
            return
        if len(ts.get("questions", [])) >= 5:
            self.main.toast("Limite de 5 questions atteinte.", "warning")
            return
        ts.setdefault("questions", []).append("")
        self._rebuild_questions(ts["questions"])
        self._set_dirty(True)
        lay = self.questions_box.itemAt(self.questions_box.count() - 1)
        if lay and lay.layout() and lay.layout().count():
            w = lay.layout().itemAt(0).widget()
            if w is not None:
                w.setFocus()

    def _remove_question(self, idx: int) -> None:
        ts = self._current()
        if ts is None:
            return
        qs = ts.get("questions", [])
        if idx < len(qs):
            qs.pop(idx)
        self._rebuild_questions(qs)
        self._set_dirty(True)

    # -------------------------------------------------------------- systèmes
    def _add_system(self, ttype: str) -> None:
        if not self.plan:
            return
        systems = self.plan.setdefault("ticket_systems", [])
        base = f"ticket_{ttype}"
        key = base
        i = 2
        used = {t["key"] for t in systems}
        while key in used:
            key = f"{base}_{i}"
            i += 1
        label_name = TICKET_TYPE_LABELS.get(ttype, "Support")
        existing_names = {t["name"].lower() for t in systems}
        name = label_name
        j = 2
        while name.lower() in existing_names:
            name = f"{label_name} {j}"
            j += 1
        ts = default_ticket_system(key, ttype, name)
        systems.append(ts)
        self.current_key = key
        self._set_dirty(True)
        self._refresh_list()
        self._build_detail()

    # -------------------------------------------------------------- sauvegarde
    def _save(self, silent: bool = False) -> bool:
        if not self.server_id or not self.plan:
            return False
        if not self.plan.get("ticket_systems"):
            self.main.toast("Le plan ne contient aucun système de tickets.", "warning")
        try:
            plan_copy = clone_plan(self.plan)
            res = self.ctx.save_server_plan(self.server_id, plan_copy, log_action="Systèmes de tickets enregistrés")
        except Exception as exc:
            alert(self, "Enregistrement impossible", str(exc), kind="error")
            return False
        self.plan = res["plan"]
        self._set_dirty(False)
        if not silent:
            self.main.toast("Systèmes de tickets enregistrés.", "success")
            self._refresh_list()
            self._build_detail()
        return True

    # -------------------------------------------------------------- publication
    def _load_channels(self) -> None:
        if not self.bot_combo or not self.plan:
            return
        bot_id = self.bot_combo.currentData()
        bot = self.ctx.db.get_bot(bot_id)
        srv = self.ctx.active_server()
        if not bot or not srv or not srv.get("guild_id"):
            return
        token = self.ctx.vault.get_secret(bot.get("token_ref") or "")
        if not token:
            self.main.toast("Jeton du bot introuvable dans le coffre Windows.", "error")
            return
        self.load_channels_btn.setEnabled(False)
        self.load_channels_btn.setText("Chargement…")
        w = FnWorker(fetch_text_channels_task, token, str(srv["guild_id"]))
        w.done.connect(lambda channels: self._on_channels_loaded(channels))
        w.failed.connect(lambda msg: self._on_channels_failed(msg))
        self._workers.append(w)
        w.start()

    def _on_channels_loaded(self, channels: list[dict[str, Any]]) -> None:
        self.load_channels_btn.setEnabled(True)
        self.load_channels_btn.setText("Charger les salons du serveur")
        self._channels = channels or []
        if not self.channel_combo:
            return
        current = self.channel_combo.currentData()
        self.channel_combo.clear()
        for ch in self._channels:
            self.channel_combo.addItem(f"# {ch['name']}  ·  {ch.get('category', '—')}", str(ch["id"]))
        if not self._channels:
            self.channel_combo.addItem("", "")
            self.main.toast("Aucun salon textuel trouvé sur ce serveur.", "warning")
        elif current and self.channel_combo.findData(current) >= 0:
            self.channel_combo.setCurrentIndex(self.channel_combo.findData(current))
        self.main.toast(f"{len(self._channels)} salon(s) textuel(s) chargé(s).", "success")

    def _on_channels_failed(self, msg: str) -> None:
        self.load_channels_btn.setEnabled(True)
        self.load_channels_btn.setText("Charger les salons du serveur")
        alert(self, "Impossible de charger les salons", msg, kind="error")

    def _publish(self) -> None:
        ts = self._current()
        srv = self.ctx.active_server()
        if ts is None or srv is None or not self.plan:
            return
        if not self._save(silent=True):
            return
        ts = self._current()
        if ts is None:
            return
        bot_id = self.bot_combo.currentData() if self.bot_combo else None
        bot = self.ctx.db.get_bot(bot_id)
        if not bot or not bot.get("token_ref"):
            self.main.toast("Sélectionnez un bot avec un jeton enregistré.", "warning")
            return
        token = self.ctx.vault.get_secret(bot["token_ref"])
        if not token:
            self.main.toast("Jeton du bot introuvable dans le coffre Windows.", "error")
            return
        channel_id = str(self.channel_combo.currentData() or self.channel_combo.currentText() or "").strip()
        if not channel_id.isdigit():
            self.main.toast("Choisissez un salon textuel (ou saisissez son identifiant numérique).", "warning")
            return
        guild_id = str(srv.get("guild_id") or "")
        rows = {r["key"]: r for r in self.ctx.db.list_ticket_systems(self.server_id)}
        db_row = rows.get(ts["key"])
        old_msg = db_row.get("panel_message_id") if db_row else None
        if not confirm(self, "Publier le panneau de tickets",
                       f"Publier le panneau « {ts['name']} » dans le salon #{channel_id} avec le bot « {bot['name']} » ?"
                       + ("\n\nL'ancien panneau publié sera supprimé et remplacé." if old_msg else ""),
                       confirm_label="Publier", icon_name="send"):
            return
        self.publish_btn.setEnabled(False)
        self.publish_btn.setText("Publication…")
        w = FnWorker(post_ticket_panel_task, token, channel_id, dict(ts), srv["name"], old_msg)
        w.done.connect(lambda res: self._on_published(ts["key"], guild_id, res))
        w.failed.connect(lambda msg: self._on_publish_failed(msg))
        self._workers.append(w)
        w.start()

    def _on_published(self, key: str, guild_id: str, res: dict[str, Any]) -> None:
        rows = {r["key"]: r for r in self.ctx.db.list_ticket_systems(self.server_id)}
        db_row = rows.get(key)
        if db_row:
            self.ctx.db.update_ticket_panel(db_row["id"], guild_id, str(res.get("channel_id")), str(res.get("message_id")))
        self.ctx.log("discord", f"Panneau de tickets publié — {key}", f"message {res.get('message_id')}", "success",
                     {"salon": res.get("channel_id"), "message": res.get("message_id")})
        self.main.toast("Panneau publié. Les membres peuvent ouvrir des tickets avec le bouton.", "success")
        self.ctx.notify("tickets")
        self._refresh_list()
        self._build_detail()

    def _on_publish_failed(self, msg: str) -> None:
        alert(self, "Publication impossible", msg, kind="error")
        self._build_detail()

    def _unpublish(self) -> None:
        ts = self._current()
        if ts is None or not self.server_id:
            return
        if not confirm(self, "Retirer la publication",
                       "Le panneau ne sera plus affiché dans Discord et les membres ne pourront plus ouvrir de tickets avec ce bouton. "
                       "Les tickets déjà ouverts ne sont pas supprimés. Retirer la publication ?",
                       confirm_label="Retirer", danger=True, icon_name="warning"):
            return
        rows = {r["key"]: r for r in self.ctx.db.list_ticket_systems(self.server_id)}
        db_row = rows.get(ts["key"])
        if db_row:
            old_msg = db_row.get("panel_message_id")
            self.ctx.db.update_ticket_panel(db_row["id"], None, None, None)
            self.ctx.log("discord", f"Panneau de tickets retiré — {ts['name']}", str(old_msg or ""), "warning")
        self.main.toast("Publication retirée. Pensez à supprimer le message dans Discord si nécessaire.", "info")
        self._refresh_list()
        self._build_detail()

    # -------------------------------------------------------------- hooks
    def on_show(self, **kwargs: Any) -> None:
        srv = self.ctx.active_server()
        new_id = srv["id"] if srv else None
        if new_id != self.server_id or self.plan is None or not self.dirty:
            if new_id != self.server_id and self.dirty:
                self.main.toast("Serveur changé : modifications non enregistrées ignorées.", "warning")
            self._load_server()
            self._build_body()
        try:
            self.main.sync_vps_activity()  # synchronisation automatique (limitée à une toutes les 15 s)
        except Exception:
            pass

    def on_topic(self, topic: str) -> None:
        if self.dirty:
            return
        if topic in ("active_server", "server:%s" % self.server_id, "servers", "tickets"):
            if topic == "server:%s" % self.server_id:
                return  # nos propres sauvegardes
            srv = self.ctx.active_server()
            new_id = srv["id"] if srv else None
            if topic == "tickets" and new_id == self.server_id and self.plan is not None:
                self._refresh_list()
                self._build_detail()  # l'historique « Tickets du serveur » affiche les tickets synchronisés
                return
            if new_id != self.server_id or topic == "active_server":
                self._load_server()
                self._build_body()
