"""Page Modèles : bibliothèque des 10 modèles de serveurs prêts à l'emploi."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from core.permissions import detect_conflicts
from templates.library import build_template_plan, get_template, list_templates, template_stats
from ui.components import (
    AppDialog, EmptyState, HLine, IconTile, PageHeader, Pill, ScrollArea, btn, label, muted, row, section_label, small,
)
from ui.icons import pixmap
from ui.theme import COLORS
from ui.widgets_plan import build_plan_tree


class TemplatePreviewDialog(AppDialog):
    """Aperçu détaillé d'un modèle : description, statistiques, conflits et arborescence."""

    def __init__(self, parent: QWidget | None, template: dict[str, Any], plan: dict[str, Any],
                 stats: dict[str, int], conflicts: list[dict[str, Any]]):
        super().__init__(parent, f"Aperçu — {template['name']}", icon_name=template.get("icon", "layers"),
                         width=760, icon_color=template.get("accent", COLORS["accent"]))
        self.use_requested = False

        # En-tête : icône + description
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(IconTile(template.get("icon", "layers"), template.get("accent", COLORS["accent"]), 52, 26), 0, Qt.AlignmentFlag.AlignTop)
        head_col = QVBoxLayout()
        head_col.setSpacing(6)
        pill_row = QHBoxLayout()
        pill_row.setSpacing(6)
        pill_row.addWidget(Pill(template.get("category", "Modèle"), "accent", "layers"))
        pill_row.addWidget(Pill(f"{stats.get('roles', 0)} rôles", "muted", "users"))
        pill_row.addWidget(Pill(f"{stats.get('categories', 0)} catégories", "muted", "folder"))
        pill_row.addWidget(Pill(f"{stats.get('channels', 0)} salons", "muted", "hash"))
        pill_row.addWidget(Pill(f"{stats.get('ticket_systems', 0)} tickets", "muted", "ticket"))
        pill_row.addWidget(Pill(f"{stats.get('auto_messages', 0)} messages auto", "muted", "message"))
        pill_row.addStretch(1)
        head_col.addLayout(pill_row)
        desc = label(template.get("description") or template.get("tagline", ""), wrap=True, size=13, color=COLORS["text2"])
        head_col.addWidget(desc)
        head.addLayout(head_col, 1)
        self.body.addLayout(head)

        # Points forts
        if template.get("features"):
            feats = QHBoxLayout()
            feats.setSpacing(6)
            for feat in template["features"]:
                feats.addWidget(Pill(str(feat), "cyan", "check"))
            feats.addStretch(1)
            self.body.addLayout(feats)

        # Conflits / points d'attention détectés
        dangers = sum(1 for c in conflicts if c.get("severity") == "danger")
        warnings = sum(1 for c in conflicts if c.get("severity") == "warning")
        infos = sum(1 for c in conflicts if c.get("severity") not in ("danger", "warning"))
        conflict_row = QHBoxLayout()
        conflict_row.setSpacing(8)
        if dangers == 0 and warnings == 0:
            conflict_row.addWidget(Pill("Aucun conflit de permissions détecté", "ok", "check"))
        else:
            if dangers:
                conflict_row.addWidget(Pill(f"{dangers} conflit{'s' if dangers > 1 else ''} critique{'s' if dangers > 1 else ''}", "err", "warning"))
            if warnings:
                conflict_row.addWidget(Pill(f"{warnings} avertissement{'s' if warnings > 1 else ''}", "warn", "warning"))
            if infos:
                conflict_row.addWidget(Pill(f"{infos} point{'s' if infos > 1 else ''} d'attention", "muted", "info"))
            note = small("Vous pourrez corriger ces points dans l'éditeur ou la page Permissions après la création.")
            conflict_row.addWidget(note, 1)
        conflict_row.addStretch(1)
        self.body.addLayout(conflict_row)

        # Arborescence du plan
        self.body.addWidget(section_label("Structure du serveur"))
        tree_box = QFrame()
        tree_box.setObjectName("inset")
        tb_lay = QVBoxLayout(tree_box)
        tb_lay.setContentsMargins(8, 8, 8, 8)
        tree = build_plan_tree(plan)
        tree.setMinimumHeight(290)
        tree.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        tb_lay.addWidget(tree)
        self.body.addWidget(tree_box, 1)

        self.add_footer("Fermer", "ghost", close_after=False, on_click=self.reject)
        self.add_footer("Utiliser ce modèle", "primary", icon_name="check", default=True, on_click=self._use)
        self.finish()

    def _use(self) -> None:
        self.use_requested = True


class TemplatesPage(QWidget):
    """Galerie des modèles de serveurs : filtres par catégorie, aperçu et création."""

    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self._category = "Tous"
        self._cards: dict[str, QFrame] = {}
        self._templates: list[dict[str, Any]] = list_templates()
        self._stats_cache: dict[str, dict[str, int]] = {}
        self._conflicts_cache: dict[str, list[dict[str, Any]]] = {}
        self._chip_buttons: dict[str, QPushButton] = {}
        self._columns = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(12)

        header = PageHeader(
            "Modèles de serveurs",
            "10 modèles prêts à l'emploi : choisissez une base, prévisualisez-la, puis personnalisez-la.",
            [btn("Studio IA", "sparkles", "soft", on_click=lambda: self.main.navigate("studio"))],
        )
        root.addWidget(header)

        # Filtres par catégorie
        self.filters_row = QHBoxLayout()
        self.filters_row.setSpacing(8)
        cats: list[str] = ["Tous"]
        for t in self._templates:
            c = t.get("category") or "Autres"
            if c not in cats:
                cats.append(c)
        self._chip_group = QButtonGroup(self)
        self._chip_group.setExclusive(True)
        for cat in cats:
            b = btn(cat, None, "chip", checkable=True, size="sm")
            b.clicked.connect(lambda checked=False, c=cat: self._set_category(c))
            self._chip_group.addButton(b)
            self._chip_buttons[cat] = b
            self.filters_row.addWidget(b)
        self.filters_row.addStretch(1)
        self.count_lbl = small("", wrap=False)
        self.filters_row.addWidget(self.count_lbl)
        root.addLayout(self.filters_row)
        self._chip_buttons["Tous"].setChecked(True)

        # Grille des modèles
        self.scroll = ScrollArea(spacing=0)
        self._grid_host = QWidget()
        self._grid_host.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._grid_outer = QVBoxLayout(self._grid_host)
        self._grid_outer.setContentsMargins(0, 4, 6, 8)
        self._grid_outer.setSpacing(0)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(14)
        self._grid_outer.addLayout(self.grid)
        self._grid_outer.addStretch(1)
        self.scroll.add(self._grid_host)
        root.addWidget(self.scroll, 1)

        self._rebuild()
        self._apply_filter()

    # ------------------------------------------------------------------ données
    def _stats(self, template_id: str) -> dict[str, int]:
        if template_id not in self._stats_cache:
            try:
                self._stats_cache[template_id] = template_stats(template_id)
            except Exception:
                self._stats_cache[template_id] = {}
        return self._stats_cache[template_id]

    def _conflicts(self, template_id: str) -> list[dict[str, Any]]:
        if template_id not in self._conflicts_cache:
            try:
                self._conflicts_cache[template_id] = detect_conflicts(build_template_plan(template_id))
            except Exception:
                self._conflicts_cache[template_id] = []
        return self._conflicts_cache[template_id]

    # ---------------------------------------------------------------- cartes
    def _make_card(self, tpl: dict[str, Any]) -> QFrame:
        tid = tpl["id"]
        accent = tpl.get("accent", COLORS["accent"])
        stats = self._stats(tid)
        card = QFrame()
        card.setObjectName("card")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)

        # En-tête : icône + nom + catégorie
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(IconTile(tpl.get("icon", "layers"), accent, 44, 22), 0, Qt.AlignmentFlag.AlignTop)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        name_lbl = label(tpl["name"], name="h3", wrap=False)
        title_col.addWidget(name_lbl)
        title_col.addWidget(small("Prêt à configurer · 100 % personnalisable", wrap=False))
        head.addLayout(title_col, 1)
        cat_pill = Pill(tpl.get("category", "Modèle"), "accent")
        head.addWidget(cat_pill, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)

        # Accroche
        tag = label(tpl.get("tagline", ""), wrap=True, size=12.5, color=COLORS["text2"])
        tag.setMinimumHeight(36)
        lay.addWidget(tag)

        lay.addWidget(HLine())

        # Statistiques clés
        stat_row = QHBoxLayout()
        stat_row.setSpacing(6)
        for icon_name, value, text in (
            ("users", stats.get("roles", 0), "rôles"),
            ("folder", stats.get("categories", 0), "catégories"),
            ("hash", stats.get("channels", 0), "salons"),
            ("ticket", stats.get("ticket_systems", 0), "tickets"),
        ):
            stat_row.addWidget(self._stat_chip(icon_name, f"{value} {text}"))
        stat_row.addStretch(1)
        lay.addLayout(stat_row)

        # Actions
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(btn("Aperçu", "eye", "ghost", size="sm", tooltip="Voir la structure complète du modèle",
                              on_click=lambda checked=False, t=tpl: self._preview(t)))
        actions.addStretch(1)
        actions.addWidget(btn("Utiliser ce modèle", "plus", "primary", size="sm",
                              tooltip="Créer un serveur configuré à partir de ce modèle",
                              on_click=lambda checked=False, t=tpl: self._use_template(t)))
        lay.addLayout(actions)
        return card

    def _stat_chip(self, icon_name: str, text: str) -> QWidget:
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(4)
        ic = QLabel()
        ic.setPixmap(pixmap(icon_name, COLORS["text3"], 13))
        ic.setFixedSize(15, 15)
        hl.addWidget(ic)
        hl.addWidget(small(text, wrap=False))
        return w

    def _rebuild(self) -> None:
        """(Re)construit les cartes de tous les modèles."""
        for tpl in self._templates:
            if tpl["id"] not in self._cards:
                self._cards[tpl["id"]] = self._make_card(tpl)

    # --------------------------------------------------------------- filtres
    def _set_category(self, category: str) -> None:
        self._category = category
        self._apply_filter()

    def _filtered(self) -> list[dict[str, Any]]:
        if self._category == "Tous":
            return list(self._templates)
        return [t for t in self._templates if (t.get("category") or "Autres") == self._category]

    def _apply_filter(self) -> None:
        # Vide la grille sans détruire les cartes (elles sont réutilisées)
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
        items = self._filtered()
        cols = self._compute_columns()
        self._columns = cols
        for i, tpl in enumerate(items):
            card = self._cards[tpl["id"]]
            self.grid.addWidget(card, i // cols, i % cols)
            card.show()
        for c in range(self.grid.columnCount()):
            self.grid.setColumnStretch(c, 0)
        for c in range(cols):
            self.grid.setColumnStretch(c, 1)
        self.count_lbl.setText(f"{len(items)} modèle{'s' if len(items) > 1 else ''}")

    def _compute_columns(self) -> int:
        w = self.scroll.viewport().width() if self.scroll is not None else 900
        if w >= 1500:
            return 3
        if w >= 640:
            return 2
        return 1

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if hasattr(self, "grid"):
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self._relayout_if_needed)

    def _relayout_if_needed(self) -> None:
        if hasattr(self, "grid") and self._compute_columns() != self._columns:
            self._apply_filter()

    # --------------------------------------------------------------- actions
    def _preview(self, tpl: dict[str, Any]) -> None:
        tid = tpl["id"]
        try:
            plan = build_template_plan(tid)
        except Exception as exc:
            self.main.toast(f"Aperçu impossible : {exc}", "error")
            return
        stats = self._stats(tid)
        dlg = TemplatePreviewDialog(self.window(), tpl, plan, stats, self._conflicts(tid))
        dlg.exec()
        if dlg.use_requested:
            self._use_template(tpl)

    def _use_template(self, tpl: dict[str, Any]) -> None:
        from ui.components import prompt_text

        tid = tpl["id"]
        name = prompt_text(
            self.window(),
            "Créer un serveur depuis ce modèle",
            f"Choisissez le nom du nouveau serveur (modèle « {tpl['name']} »). Vous pourrez tout modifier ensuite dans l'éditeur.",
            default=tpl["name"], placeholder="Nom du serveur", confirm_label="Créer le serveur", icon_name="layers",
        )
        if name is None:
            return
        name = name.strip() or tpl["name"]
        try:
            plan = build_template_plan(tid)
            plan["server"]["name"] = name[:100]
            if not plan["server"].get("description"):
                plan["server"]["description"] = tpl.get("tagline", "")
            plan.setdefault("meta", {})
            plan["meta"]["generator"] = "template"
            server_id = self.ctx.create_server(
                plan, template=tid, source="template", make_active=True,
                log_action=f"Serveur créé depuis le modèle « {tpl['name']} »",
            )
        except Exception as exc:
            self.main.toast(f"Création impossible : {exc}", "error")
            return
        self.main.toast(f"Serveur « {name} » créé depuis le modèle {tpl['name']}.", "success")
        try:
            self.main.open_server(server_id, page="editor")
        except Exception:
            self.main.navigate("editor")

    # ----------------------------------------------------------------- hooks
    def on_topic(self, topic: str) -> None:
        # La bibliothèque de modèles est statique : rien à rafraîchir.
        return

    def on_show(self, **kwargs: Any) -> None:
        self._relayout_if_needed()
        return
