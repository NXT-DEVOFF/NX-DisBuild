"""Page Tableau de bord : vue d'ensemble, démarrage rapide, activité récente, serveurs."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.permissions import detect_conflicts
from core.plan import count_stats, validate_plan
from core.utils import human_datetime, relative_time
from ui.components import (
    Card, ElidedLabel, EmptyState, PageHeader, Pill, ScrollArea, StatCard, btn, clear_layout, h2, h3, icon_button,
    label, muted, row, section_label, small,
)
from ui.icons import logo_pixmap, pixmap
from ui.theme import COLORS

_CAT_ICONS = {"serveur": "server", "ia": "sparkles", "discord": "rocket", "bot": "bot", "sauvegarde": "archive", "system": "settings", "securite": "shield"}
_CAT_COLORS = {"success": COLORS["green"], "info": COLORS["accent"], "warning": COLORS["amber"], "error": COLORS["red"]}


class DashboardPage(QWidget):
    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self._refreshing = False
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(12)
        self.header = PageHeader("Tableau de bord", "Vue d'ensemble de votre espace NX-DisBuild.")
        self.header.add_action(btn("Modèles", "layers", "ghost", on_click=lambda: self.main.navigate("templates")))
        self.header.add_action(btn("Studio IA", "sparkles", "soft", on_click=lambda: self.main.navigate("studio")))
        self.header.add_action(btn("Déployer", "rocket", "primary", on_click=lambda: self.main.navigate("deploy")))
        root.addWidget(self.header)
        self.scroll = ScrollArea(spacing=12)
        root.addWidget(self.scroll, 1)
        self.refresh()

    # ------------------------------------------------------------------ rendu
    def refresh(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            self.scroll.clear()
            servers = self.ctx.list_servers()
            active = self.ctx.active_server()
            if not servers or active is None:
                self._build_welcome()
            else:
                self._build_dashboard(servers, active)
        finally:
            self._refreshing = False

    def _build_welcome(self) -> None:
        hero = QFrame()
        hero.setObjectName("hero")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(30, 28, 30, 28)
        hl.setSpacing(26)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(label("BIENVENUE SUR NX-DISBUILD", name="section", color="#9BA6FF", wrap=False))
        title = label("Concevez votre serveur Discord\navec l'intelligence artificielle NVIDIA.", size=25, weight=700, wrap=True)
        left.addWidget(title)
        left.addWidget(muted(
            "Décrivez le serveur que vous voulez. L'IA NVIDIA rédige un plan complet : rôles, catégories, salons, permissions, "
            "messages, tickets et modération. Vous le personnalisez, puis votre bot Discord le déploie en quelques clics."
        ))
        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addWidget(btn("Générer avec l'IA", "sparkles", "primary", size="lg", on_click=lambda: self.main.navigate("studio")))
        btns.addWidget(btn("Choisir un modèle", "layers", size="lg", on_click=lambda: self.main.navigate("templates")))
        btns.addWidget(btn("Configurer NVIDIA", "key", "ghost", size="lg", on_click=lambda: self.main.navigate("settings", section="ai")))
        btns.addStretch(1)
        left.addSpacing(4)
        left.addLayout(btns)
        hl.addLayout(left, 1)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(132))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)
        self.scroll.add(hero)

        self.scroll.add(self._quick_start_card())

        grid = QGridLayout()
        grid.setSpacing(12)
        steps = [
            ("sparkles", "1. Décrivez ou choisissez un modèle", "L'IA NVIDIA ou l'un des 10 modèles prêts à l'emploi produit un plan complet et cohérent.", COLORS["accent"]),
            ("sliders", "2. Personnalisez chaque détail", "Éditeur de structure, gestionnaire de permissions avec détection de conflits, messages, tickets et visuels.", COLORS["cyan"]),
            ("rocket", "3. Déployez avec votre bot", "Le bot officiel Discord crée rôles, catégories, salons, messages et panneaux de tickets — sans jamais supprimer l'existant.", COLORS["amber"]),
            ("archive", "4. Sauvegardez et pilotez", "Sauvegardes JSON restaurables, journal d'activité, modération automatique, bienvenue et messages automatiques.", COLORS["green"]),
        ]
        for i, (ic, title, text, color) in enumerate(steps):
            card = Card(padding=18, spacing=8)
            tile_row = QHBoxLayout()
            from ui.components import IconTile
            tile_row.addWidget(IconTile(ic, color, 38, 18))
            tile_row.addStretch(1)
            card.lay.addLayout(tile_row)
            card.add(h3(title))
            card.add(muted(text))
            grid.addWidget(card, i // 2, i % 2)
        self.scroll.add(grid)

    def _quick_start_card(self) -> Card:
        card = Card(padding=16, spacing=8)
        card.add_title("Démarrage rapide", "bolt")
        actions = [
            ("Générer un plan de serveur avec l'IA", "sparkles", lambda: self.main.navigate("studio")),
            ("Explorer les 10 modèles de serveurs", "layers", lambda: self.main.navigate("templates")),
            ("Configurer la clé API NVIDIA", "key", lambda: self.main.navigate("settings", section="ai")),
            ("Ajouter un bot Discord", "bot", lambda: self.main.navigate("bots")),
            ("Générer un logo ou une bannière", "image", lambda: self.main.navigate("graphics")),
        ]
        grid = QGridLayout()
        grid.setSpacing(8)
        for i, (text, ic, fn) in enumerate(actions):
            b = QPushButton("  " + text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumHeight(38)
            b.setStyleSheet("text-align: left; padding: 8px 12px;")
            from ui.icons import icon
            b.setIcon(icon(ic, COLORS["accent"], 15))
            b.clicked.connect(fn)
            grid.addWidget(b, i // 3, i % 3)
        card.lay.addLayout(grid)
        return card

    def _build_dashboard(self, servers: list[dict[str, Any]], active: dict[str, Any]) -> None:
        stats = self.ctx.db.stats()
        deployed = len([s for s in servers if s.get("guild_id")])
        gen_ok = self.ctx.db.count_generations(None, "success")
        plan = active["plan"]
        st = active["stats"]
        errors, warnings = validate_plan(plan)
        conflicts = detect_conflicts(plan)
        c_danger = len([c for c in conflicts if c["severity"] == "danger"])
        c_warn = len([c for c in conflicts if c["severity"] == "warning"])

        # --- Statistiques
        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        stats_row.addWidget(StatCard("server", "Serveurs configurés", str(len(servers)), f"{deployed} déployé(s) sur Discord", COLORS["accent"]))
        stats_row.addWidget(StatCard("layers", "Éléments du serveur actif", str(st["channels"] + st["roles"]), f"{st['roles']} rôles · {st['categories']} catégories · {st['channels']} salons", COLORS["cyan"]))
        stats_row.addWidget(StatCard("sparkles", "Générations IA réussies", str(gen_ok), f"{stats['images']} image(s) · {stats['generations']} génération(s) au total", COLORS["purple"]))
        stats_row.addWidget(StatCard("archive", "Sauvegardes", str(stats["backups"]), f"{stats['operations']} opération(s) journalisée(s)", COLORS["green"]))
        self.scroll.add(stats_row)

        mid = QHBoxLayout()
        mid.setSpacing(12)

        # --- Serveur actif
        left = Card(padding=18, spacing=10)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(h2(active["name"]))
        if active.get("guild_id"):
            head.addWidget(Pill("Déployé", "ok", "check"))
        else:
            head.addWidget(Pill("Brouillon — non déployé", "muted", "edit"))
        if active.get("template"):
            head.addWidget(Pill(str(active["template"]), "accent", "layers"))
        head.addStretch(1)
        left.lay.addLayout(head)
        left.add(muted(active.get("description") or "Aucune description. Ajoutez-en une dans l'éditeur de serveur."))

        chips_wrap = QWidget()
        from ui.components import FlowLayout
        pills_flow = FlowLayout(chips_wrap, h_spacing=6, v_spacing=6)
        for txt, ic in (
            (f"{st['roles']} rôles", "shield"), (f"{st['categories']} catégories", "folder"), (f"{st['text']} salons texte", "hash"),
            (f"{st['voice']} vocaux", "volume"), (f"{st['contents']} messages", "message"),
            (f"{st['ticket_systems']} système(s) de tickets", "ticket"), (f"{st['auto_messages']} réponses auto", "bot"),
        ):
            from ui.icons import icon as _icon
            b = QPushButton("  " + txt)
            b.setProperty("variant", "chip")
            b.setEnabled(False)
            b.setStyleSheet("padding: 4px 10px; color: #B9C1D0;")
            b.setIcon(_icon(ic, COLORS["text2"], 13))
            b.setFixedHeight(28)
            pills_flow.addWidget(b)
        left.lay.addWidget(chips_wrap)

        # Santé du plan
        health = Card(padding=12, spacing=6, variant="inset")
        hrow = QHBoxLayout()
        hrow.setSpacing(8)
        hrow.addWidget(Pill(f"{len(errors)} erreur(s)", "err" if errors else "ok", "x" if errors else "check"))
        hrow.addWidget(Pill(f"{len(warnings)} avertissement(s)", "warn" if warnings else "ok", "warning" if warnings else "check"))
        hrow.addWidget(Pill(f"{c_danger + c_warn} conflit(s) de permissions", "err" if c_danger else ("warn" if c_warn else "ok"), "shield"))
        hrow.addStretch(1)
        hrow.addWidget(btn("Voir les permissions", "shield", "ghost", size="sm", on_click=lambda: self.main.open_server(active["id"], "permissions")))
        health.lay.addLayout(hrow)
        if errors:
            health.lay.addWidget(small("• " + errors[0] + (f" (+{len(errors) - 1} autre(s))" if len(errors) > 1 else "")))
        elif not warnings and not conflicts:
            health.lay.addWidget(small("Le plan ne présente ni erreur, ni avertissement, ni conflit de permissions."))
        left.lay.addWidget(health)

        meta_bits = [f"Modifié : {relative_time(active.get('updated_at'))}"]
        if active.get("last_deployed_at"):
            meta_bits.append(f"Dernier déploiement : {human_datetime(active['last_deployed_at'])}")
        else:
            meta_bits.append("Jamais déployé sur Discord")
        left.add(small("  ·  ".join(meta_bits)))

        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(btn("Ouvrir l'éditeur", "edit", "primary", on_click=lambda: self.main.open_server(active["id"], "editor")))
        actions.addWidget(btn("Permissions", "shield", on_click=lambda: self.main.open_server(active["id"], "permissions")))
        actions.addWidget(btn("Tickets", "ticket", on_click=lambda: self.main.open_server(active["id"], "tickets")))
        actions.addWidget(btn("Déployer", "rocket", "soft", on_click=lambda: self.main.open_server(active["id"], "deploy")))
        actions.addStretch(1)
        left.lay.addLayout(actions)
        mid.addWidget(left, 3)

        # --- Colonne droite : activité récente
        right = Card(padding=16, spacing=8)
        right.setFixedWidth(330)
        right.add_title("Activité récente", "activity")
        ops = self.ctx.db.list_operations(limit=7)
        if not ops:
            right.add(small("Aucune opération enregistrée pour le moment."))
        for op in ops:
            r = QHBoxLayout()
            r.setSpacing(8)
            ic = QLabel()
            ic.setPixmap(pixmap(_CAT_ICONS.get(op.get("category", ""), "info"), _CAT_COLORS.get(op.get("status", ""), COLORS["text2"]), 14))
            ic.setFixedSize(16, 16)
            r.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
            txt = QVBoxLayout()
            txt.setSpacing(0)
            txt.addWidget(ElidedLabel(op.get("action", ""), size=12.5, weight=600))
            meta = " · ".join([b for b in [op.get("target") or "", relative_time(op.get("created_at"))] if b])
            txt.addWidget(ElidedLabel(meta, name="small"))
            r.addLayout(txt, 1)
            right.lay.addLayout(r)
        right.lay.addStretch(1)
        rl = QHBoxLayout()
        rl.addWidget(btn("Journal complet", "list", "ghost", size="sm", on_click=lambda: self.main.navigate("moderation")))
        rl.addStretch(1)
        right.lay.addLayout(rl)
        mid.addWidget(right, 1)
        self.scroll.addLayout(mid)

        # --- Mes serveurs
        card = Card(padding=16, spacing=8)
        card.add_title("Mes serveurs", "server", hint=f"{len(servers)} configuration(s) enregistrée(s)")
        for srv in servers[:8]:
            s = srv["stats"]
            line = Card(padding=10, spacing=4, variant="insetCard")
            lr = QHBoxLayout()
            lr.setSpacing(10)
            is_active = srv["id"] == active["id"]
            name_col = QVBoxLayout()
            name_col.setSpacing(1)
            nl = QHBoxLayout()
            nl.setSpacing(6)
            if is_active:
                nl.addWidget(Pill("Actif", "accent", "target"))
            nl.addWidget(label(srv["name"], size=13.5, weight=700, wrap=False))
            if srv.get("guild_id"):
                nl.addWidget(Pill("Déployé", "ok", "check"))
            nl.addStretch(1)
            name_col.addLayout(nl)
            name_col.addWidget(small(f"{s['roles']} rôles · {s['categories']} catégories · {s['channels']} salons · modifié {relative_time(srv.get('updated_at'))}", wrap=False))
            lr.addLayout(name_col, 1)
            if not is_active:
                lr.addWidget(btn("Activer", "check", "ghost", size="sm", on_click=lambda checked=False, sid=srv["id"]: self._activate(sid)))
            lr.addWidget(btn("Ouvrir", "arrow-right", "soft", size="sm", on_click=lambda checked=False, sid=srv["id"]: self.main.open_server(sid, "editor")))
            lr.addWidget(icon_button("rocket", "Déployer ce serveur", size=28, icon_size=14, on_click=lambda checked=False, sid=srv["id"]: self.main.open_server(sid, "deploy")))
            line.lay.addLayout(lr)
            card.add(line)
        self.scroll.add(card)
        self.scroll.add(None)

    def _activate(self, server_id: int) -> None:
        self.ctx.set_active_server(server_id)
        self.main.toast("Serveur actif changé.", "success")

    # ------------------------------------------------------------------ hooks
    def on_show(self, **kwargs: Any) -> None:
        self.refresh()

    def on_topic(self, topic: str) -> None:
        if topic in ("servers", "active_server", "operations", "generations", "backups", "nvidia", "vault", "images", "tickets") or topic.startswith("server:"):
            self.refresh()
