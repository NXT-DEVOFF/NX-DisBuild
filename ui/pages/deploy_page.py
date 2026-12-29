"""Page Déploiement : préparation, vérification et déploiement du plan sur un serveur Discord via un bot."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QProgressBar, QVBoxLayout, QWidget

from core.plan import count_stats, validate_plan
from core.utils import human_datetime, truncate
from ui.components import (
    Card, EmptyState, PageHeader, Pill, ScrollArea, Switch, btn, clear_layout, confirm, h3, label, muted, row, small, alert,
)
from ui.icons import icon, pixmap
from ui.theme import COLORS, font, refresh_style
from ui.workers import FnWorker, deploy_task, fetch_guilds_task, format_deploy_report, preflight_task

_LEVEL_PREFIX = {"info": "INFO ", "plan": "PLAN ", "ok": "OK   ", "warn": "ATTN ", "error": "ERREUR"}


class DeployPage(QWidget):
    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self.server_id: int | None = None
        self.worker: FnWorker | None = None
        self._workers: list[FnWorker] = []
        self._running = False
        self._last_report: dict[str, Any] | None = None
        self._guilds: list[dict[str, Any]] = []
        self._preflight: dict[str, Any] | None = None
        self._body_built = False

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(12)
        self.header = PageHeader("Déploiement", "Créez et mettez à jour rôles, catégories, salons, messages et panneaux de tickets sur Discord avec votre bot.")
        self.header.add_action(btn("Bots Discord", "bot", "ghost", on_click=lambda: self.main.navigate("bots")))
        self.header.add_action(btn("Sauvegarder avant", "archive", "ghost", on_click=self._backup_first))
        root.addWidget(self.header)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 0, 0)
        self.body_lay.setSpacing(0)
        root.addWidget(self.body, 1)
        self._refresh_page()

    # ------------------------------------------------------------ chargement
    def _refresh_page(self) -> None:
        clear_layout(self.body_lay)
        self._body_built = False
        srv = self.ctx.active_server()
        if srv is None or not srv.get("plan"):
            self.server_id = None
            self.body_lay.addWidget(EmptyState(
                "rocket", "Aucun serveur actif",
                "Créez un serveur avec l'IA ou un modèle avant de le déployer sur Discord.",
                btn("Ouvrir le Studio IA", "sparkles", "primary", on_click=lambda: self.main.navigate("studio")),
            ))
            return
        self.server_id = srv["id"]
        self._preflight = None
        self._guilds = []
        self._build_body()

    def _build_body(self) -> None:
        if self._body_built:
            return
        self._body_built = True
        srv = self.ctx.active_server()
        plan = srv["plan"]
        split = QHBoxLayout()
        split.setSpacing(12)
        self.body_lay.addLayout(split, 1)

        # ---------------------------------------------------------- colonne gauche
        left_card = Card(padding=0, spacing=0)
        left_card.setFixedWidth(470)
        left_scroll = ScrollArea(spacing=12, margins=(16, 14, 14, 16))
        left_card.lay.addWidget(left_scroll)
        split.addWidget(left_card)

        # 1. Cible
        self.target_card = Card(padding=14, spacing=8, variant="insetCard")
        th = QHBoxLayout()
        th.setSpacing(8)
        th.addWidget(h3("1. Plan à déployer"))
        th.addStretch(1)
        th.addWidget(Pill("Déployé" if srv.get("guild_id") else "Jamais déployé", "ok" if srv.get("guild_id") else "muted", "check" if srv.get("guild_id") else "edit"))
        self.target_card.lay.addLayout(th)
        st = count_stats(plan)
        self.target_card.lay.addWidget(label(srv["name"], size=14, weight=700, wrap=True))
        self.target_card.lay.addWidget(small(
            f"{st['roles']} rôles · {st['categories']} catégories · {st['text']} salons texte · {st['voice']} vocaux · "
            f"{st['contents']} message(s) · {st['ticket_systems']} système(s) de tickets"
        ))
        errors, warnings = validate_plan(plan)
        self.errors_box = QVBoxLayout()
        self.errors_box.setSpacing(4)
        self.target_card.lay.addLayout(self.errors_box)
        clear_layout(self.errors_box)
        if errors:
            for e in errors[:4]:
                r = QHBoxLayout()
                ic = QLabel()
                ic.setPixmap(pixmap("x", "#FF858A", 13))
                r.addWidget(ic)
                r.addWidget(label(e, size=12, color="#FF858A", wrap=True), 1)
                self.errors_box.addLayout(r)
            if len(errors) > 4:
                self.errors_box.addWidget(small(f"… et {len(errors) - 4} autre(s) erreur(s) bloquante(s)."))
        else:
            ok_row = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(pixmap("check", COLORS["green"], 13))
            ok_row.addWidget(ic)
            ok_row.addWidget(label("Le plan est valide et prêt à être déployé.", size=12, color="#74E08E", wrap=False), 1)
            self.errors_box.addLayout(ok_row)
            if warnings:
                self.errors_box.addWidget(small(f"{len(warnings)} avertissement(s) : " + " ; ".join(warnings[:2]) + ("…" if len(warnings) > 2 else "")))
        tr = QHBoxLayout()
        tr.addWidget(btn("Modifier le plan", "edit", "ghost", size="sm", on_click=lambda: self.main.open_server(self.server_id, "editor")))
        tr.addWidget(btn("Vérifier les permissions", "shield", "ghost", size="sm", on_click=lambda: self.main.open_server(self.server_id, "permissions")))
        tr.addStretch(1)
        self.target_card.lay.addLayout(tr)
        left_scroll.add(self.target_card)

        # 2. Bot
        bot_card = Card(padding=14, spacing=8, variant="insetCard")
        bot_card.add_title("2. Bot Discord", "bot")
        self.bots = [b for b in self.ctx.db.list_bots() if b.get("token_ref") and self.ctx.vault.has_secret(b["token_ref"])]
        if not self.bots:
            bot_card.lay.addWidget(small("Aucun bot avec un jeton enregistré dans le coffre Windows. Ajoutez un bot (jeton de bot uniquement) et invitez-le sur votre serveur Discord."))
            bot_card.lay.addWidget(btn("Ajouter un bot", "plus", "soft", size="sm", on_click=lambda: self.main.navigate("bots")), 0, Qt.AlignmentFlag.AlignLeft)
            self.bot_combo = None
        else:
            self.bot_combo = QComboBox()
            for b in self.bots:
                self.bot_combo.addItem(f"{b['name']}" + (f" (@{b['username']})" if b.get("username") else ""), b["id"])
            last = self.ctx.settings.get("last_deploy_bot_id")
            idx = self.bot_combo.findData(last)
            if idx >= 0:
                self.bot_combo.setCurrentIndex(idx)
            self.bot_combo.currentIndexChanged.connect(self._on_bot_changed)
            bot_card.lay.addWidget(self.bot_combo)
            bot_card.lay.addWidget(small("Le bot doit être invité sur le serveur cible avec les permissions requises (ou Administrateur)."))
        left_scroll.add(bot_card)

        # 3. Serveur cible
        guild_card = Card(padding=14, spacing=8, variant="insetCard")
        guild_card.add_title("3. Serveur Discord cible", "globe")
        g_grid = QHBoxLayout()
        g_grid.setSpacing(10)
        grow = QVBoxLayout()
        grow.setSpacing(4)
        grow.addWidget(label("Identifiant du serveur (guild ID)", size=12, weight=600, color=COLORS["text2"]))
        self.guild_edit = QLineEdit(str(srv.get("guild_id") or ""))
        self.guild_edit.setPlaceholderText("Ex. : 123456789012345678")
        self.guild_edit.textChanged.connect(self._on_guild_edited)
        grow.addWidget(self.guild_edit)
        g_grid.addLayout(grow, 1)
        guild_card.lay.addLayout(g_grid)
        g_btns = QHBoxLayout()
        g_btns.setSpacing(6)
        self.guild_combo = QComboBox()
        self.guild_combo.setVisible(False)
        self.guild_combo.currentIndexChanged.connect(self._on_guild_combo)
        g_btns.addWidget(self.guild_combo, 1)
        self.load_guilds_btn = btn("Lister mes serveurs", "refresh", size="sm", on_click=self._load_guilds)
        g_btns.addWidget(self.load_guilds_btn)
        self.preflight_btn = btn("Vérifier l'accès", "shield", size="sm", on_click=self._run_preflight, tooltip="Vérifie que le bot est sur le serveur et possède les permissions requises")
        g_btns.addWidget(self.preflight_btn)
        guild_card.lay.addLayout(g_btns)
        self.preflight_box = QVBoxLayout()
        self.preflight_box.setSpacing(4)
        guild_card.lay.addLayout(self.preflight_box)
        left_scroll.add(guild_card)

        # 4. Options
        opt_card = Card(padding=14, spacing=8, variant="insetCard")
        opt_card.add_title("4. Options", "sliders")
        self.o_messages = Switch(bool(self.ctx.settings.get("deploy_post_messages", True)))
        self.o_update = Switch(bool(self.ctx.settings.get("deploy_update_existing", True)))
        self.o_rename = Switch(False)
        self.o_icon = Switch(False)
        has_icon = bool((plan.get("server") or {}).get("icon_file"))
        for sw, title, desc, enabled in (
            (self.o_messages, "Publier les messages et panneaux", "Règlements, annonces, bienvenue et panneaux de tickets.", True),
            (self.o_update, "Mettre à jour les messages existants", "Réutilise les messages publiés précédemment au lieu de les dupliquer.", True),
            (self.o_rename, "Renommer le serveur Discord", "Applique le nom du plan au serveur (« Gérer le serveur » requis).", True),
            (self.o_icon, "Mettre à jour l'icône du serveur", "Utilise l'image définie comme icône dans le plan." if has_icon else "Aucune icône définie dans le plan (page Graphismes).", has_icon),
        ):
            r = QHBoxLayout()
            r.setSpacing(10)
            r.addWidget(sw)
            tv = QVBoxLayout()
            tv.setSpacing(0)
            tv.addWidget(label(title, size=12.5, weight=600))
            tv.addWidget(small(desc, wrap=True))
            r.addLayout(tv, 1)
            opt_card.lay.addLayout(r)
            if not enabled:
                sw.setEnabled(False)
        self.o_update.setEnabled(self.o_messages.isChecked())
        self.o_messages.toggled.connect(lambda v: self.o_update.setEnabled(v))
        opt_card.lay.addWidget(small("Le déploiement crée les éléments manquants et met à jour l'existant. Il ne supprime jamais de rôle, de salon ni de message."))
        left_scroll.add(opt_card)

        # Actions
        self.sim_btn = btn("Simulation", "eye", "soft", size="lg", tooltip="Affiche ce qui serait créé ou mis à jour, sans rien modifier sur Discord", on_click=lambda: self._start(dry_run=True))
        self.deploy_btn = btn("Déployer sur Discord", "rocket", "primary", size="lg", on_click=lambda: self._start(dry_run=False))
        self.cancel_btn = btn("Annuler", "stop", "danger", size="lg", on_click=self._cancel)
        self.cancel_btn.setVisible(False)
        act = QHBoxLayout()
        act.setSpacing(8)
        act.addWidget(self.sim_btn)
        act.addWidget(self.deploy_btn, 1)
        act.addWidget(self.cancel_btn)
        left_scroll.addLayout(act)
        self.state_lbl = small("Prêt. Lancez une simulation pour vérifier, puis déployez.")
        left_scroll.add(self.state_lbl)
        left_scroll.addStretch(1)

        # ---------------------------------------------------------- colonne droite
        right = Card(padding=16, spacing=10)
        split.addWidget(right, 1)
        rh = QHBoxLayout()
        rh.setSpacing(8)
        rh.addWidget(h3("Journal du déploiement"))
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.progress.setFixedWidth(150)
        self.progress.setVisible(False)
        rh.addWidget(self.progress)
        rh.addStretch(1)
        self.clear_log_btn = btn("Effacer", "trash", "ghost", size="sm", on_click=self._clear_log)
        rh.addWidget(self.clear_log_btn)
        right.lay.addLayout(rh)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(font(12, 400, mono=True))
        self.log.setPlaceholderText("Le détail des opérations (connexion, rôles, salons, messages, erreurs) s'affichera ici pendant la simulation ou le déploiement.")
        self.log.setStyleSheet("QPlainTextEdit { background: #0B0E13; border: 1px solid #1D232E; border-radius: 10px; padding: 10px; color: #C9D1DE; }")
        right.lay.addWidget(self.log, 1)
        self.report_holder = QWidget()
        self.report_lay = QVBoxLayout(self.report_holder)
        self.report_lay.setContentsMargins(0, 0, 0, 0)
        self.report_lay.setSpacing(6)
        right.lay.addWidget(self.report_holder)
        self._update_buttons()

    # ------------------------------------------------------------ helping
    def _any_bot_token(self) -> tuple[str | None, str | None]:
        if not self.bots:
            return None, None
        bot = None
        if self.bot_combo is not None:
            bot = next((b for b in self.bots if b["id"] == self.bot_combo.currentData()), None)
        bot = bot or self.bots[0]
        token = self.ctx.vault.get_secret(bot.get("token_ref") or "")
        return (token, bot["name"]) if token else (None, None)

    def _on_bot_changed(self, _i: int) -> None:
        if self.bot_combo is not None:
            self.ctx.settings.set("last_deploy_bot_id", self.bot_combo.currentData())
        self._hide_guilds()
        self._set_preflight(None)

    def _on_guild_edited(self, _t: str) -> None:
        if self._preflight is not None and (self.guild_edit.text().strip() != str((self._preflight or {}).get("guild_id") or "")):
            self._set_preflight(None)

    def _on_guild_combo(self, i: int) -> None:
        gid = self.guild_combo.itemData(i)
        if gid:
            self.guild_edit.setText(str(gid))
            self._hide_guilds()

    def _hide_guilds(self) -> None:
        if hasattr(self, "guild_combo"):
            self.guild_combo.setVisible(False)
            self.guild_combo.blockSignals(True)
            self.guild_combo.clear()
            self.guild_combo.blockSignals(False)

    def _update_buttons(self) -> None:
        if not hasattr(self, "deploy_btn"):
            return
        running = self._running
        has_bot = bool(getattr(self, "bots", []))
        self.sim_btn.setEnabled(not running and has_bot)
        self.deploy_btn.setEnabled(not running and has_bot)
        self.cancel_btn.setVisible(running)
        self.sim_btn.setText("Simulation en cours…" if running and self._dry else "Simulation")
        self.deploy_btn.setText("Déploiement en cours…" if running and not self._dry else "Déployer sur Discord")
        self.load_guilds_btn.setEnabled(not running and has_bot)
        self.preflight_btn.setEnabled(not running and has_bot)
        if hasattr(self, "bot_combo") and self.bot_combo is not None:
            self.bot_combo.setEnabled(not running)
        if hasattr(self, "guild_edit"):
            self.guild_edit.setEnabled(not running)

    _dry = False

    def _append_log(self, text: str, level: str = "info") -> None:
        colors = {"info": "#8FA0FF", "plan": "#C7A6FF", "ok": "#74E08E", "warn": "#F2BC6B", "error": "#FF858A"}
        self.log.appendPlainText(text)

    def _clear_log(self) -> None:
        if self._running:
            self.main.toast("Journal verrouillé pendant une opération.", "info")
            return
        self.log.clear()
        clear_layout(self.report_lay)

    def _backup_first(self) -> None:
        if not self.server_id:
            return
        from backups.manager import create_backup
        srv = self.ctx.get_server(self.server_id)
        try:
            create_backup(self.ctx, self.server_id, name=f"{srv['name']} — avant déploiement", notes="Sauvegarde automatique avant déploiement.")
        except Exception as exc:
            alert(self, "Sauvegarde impossible", str(exc), kind="error")
            return
        self.main.toast("Sauvegarde créée (page Sauvegardes).", "success")

    # ------------------------------------------------------------ listing / preflight
    def _load_guilds(self) -> None:
        token, _name = self._any_bot_token()
        if not token:
            alert(self, "Bot non configuré", "Ajoutez un bot avec un jeton valide dans la page Bots Discord.", kind="warning")
            return
        self.load_guilds_btn.setEnabled(False)
        self.load_guilds_btn.setText("Chargement…")
        w = FnWorker(fetch_guilds_task, token)
        w.done.connect(self._on_guilds)
        w.failed.connect(self._on_guilds_failed)
        self._workers.append(w)
        w.start()

    def _on_guilds(self, guilds: list[dict[str, Any]]) -> None:
        self.load_guilds_btn.setEnabled(True)
        self.load_guilds_btn.setText("Lister mes serveurs")
        self._guilds = guilds or []
        self.guild_combo.blockSignals(True)
        self.guild_combo.clear()
        if not self._guilds:
            self.guild_combo.setVisible(False)
            self.main.toast("Le bot n'est présent sur aucun serveur Discord. Invitez-le d'abord (page Bots).", "warning")
            return
        self.guild_combo.addItem("Choisir un serveur Discord…", None)
        for g in self._guilds:
            self.guild_combo.addItem(("★ " if g.get("owner") else "") + g["name"] + f"  ·  {g['id']}", str(g["id"]))
        self.guild_combo.setVisible(True)
        self.guild_combo.blockSignals(False)
        self.main.toast(f"{len(self._guilds)} serveur(s) trouvé(s). Sélectionnez-en un.", "success")

    def _on_guilds_failed(self, msg: str) -> None:
        self.load_guilds_btn.setEnabled(True)
        self.load_guilds_btn.setText("Lister mes serveurs")
        alert(self, "Impossible de lister les serveurs", msg, kind="error")

    def _set_preflight(self, report: dict[str, Any] | None, error: str | None = None) -> None:
        self._preflight = report if report else None
        if not hasattr(self, "preflight_box"):
            return
        clear_layout(self.preflight_box)
        if error:
            r = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(pixmap("x", COLORS["red"], 14))
            r.addWidget(ic)
            r.addWidget(label(error, size=12.5, color="#FF858A", wrap=True), 1)
            self.preflight_box.addLayout(r)
            return
        if not report:
            return
        r = QHBoxLayout()
        r.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(pixmap("check" if report.get("ok") else "warning", COLORS["green"] if report.get("ok") else COLORS["amber"], 14))
        r.addWidget(ic)
        if report.get("ok"):
            txt = f"Accès vérifié : le bot est sur « {report.get('guild_name')} » avec toutes les permissions requises."
            r.addWidget(label(txt, size=12.5, color="#74E08E", wrap=True), 1)
        else:
            txt = f"Le bot est sur « {report.get('guild_name')} », mais il manque : {', '.join(report.get('missing', [])[:6])}."
            r.addWidget(label(txt, size=12.5, color="#F2BC6B", wrap=True), 1)
        self.preflight_box.addLayout(r)
        if report.get("missing_optional"):
            self.preflight_box.addWidget(small("Permissions optionnelles manquantes : " + ", ".join(report["missing_optional"][:6]), wrap=True))
        self.preflight_box.addWidget(small(f"Rôle du bot le plus haut : position {report.get('top_role_position', 0)} sur {report.get('roles_count', 0)} rôles. Placez le rôle du bot au-dessus des rôles à gérer pour la hiérarchie.", wrap=True))

    def _run_preflight(self) -> None:
        token, _name = self._any_bot_token()
        gid = self.guild_edit.text().strip()
        if not token:
            alert(self, "Bot non configuré", "Ajoutez un bot avec un jeton valide dans la page Bots Discord.", kind="warning")
            return
        if not gid.isdigit():
            alert(self, "Serveur cible manquant", "Saisissez l'identifiant du serveur Discord ou utilisez « Lister mes serveurs ».", kind="warning")
            return
        self.preflight_btn.setEnabled(False)
        self.preflight_btn.setText("Vérification…")
        w = FnWorker(preflight_task, token, gid)
        w.done.connect(self._on_preflight)
        w.failed.connect(self._on_preflight_failed)
        self._workers.append(w)
        w.start()

    def _on_preflight(self, report: dict[str, Any]) -> None:
        self.preflight_btn.setEnabled(True)
        self.preflight_btn.setText("Vérifier l'accès")
        self._set_preflight(report)

    def _on_preflight_failed(self, msg: str) -> None:
        self.preflight_btn.setEnabled(True)
        self.preflight_btn.setText("Vérifier l'accès")
        self._set_preflight(None, error=msg)

    # ------------------------------------------------------------ déploiement
    def _start(self, dry_run: bool) -> None:
        if self._running or not self.server_id:
            return
        token, bot_name = self._any_bot_token()
        if not token:
            alert(self, "Bot non configuré", "Ajoutez un bot avec un jeton valide dans la page Bots Discord.", kind="warning")
            return
        gid = self.guild_edit.text().strip()
        if not gid.isdigit():
            alert(self, "Serveur cible manquant", "Saisissez l'identifiant du serveur Discord cible (ou cliquez sur « Lister mes serveurs »).", kind="warning")
            return
        srv = self.ctx.get_server(self.server_id)
        if srv is None:
            return
        errors, _warnings = validate_plan(srv["plan"])
        if errors:
            alert(self, "Plan invalide", "Le plan contient des erreurs bloquantes. Corrigez-les dans l'éditeur avant de déployer.", kind="error",
                  details="\n".join("• " + e for e in errors[:10]))
            return
        options = {
            "rename_server": self.o_rename.isChecked(), "update_icon": self.o_icon.isChecked(),
            "post_messages": self.o_messages.isChecked(), "update_existing": self.o_update.isChecked(),
            "dry_run": bool(dry_run),
        }
        if not dry_run:
            lines = [
                f"Plan : « {srv['name']} »",
                f"Bot : {bot_name}",
                f"Serveur Discord cible : {gid}",
                f"Messages et panneaux : {'publiés (mise à jour des messages existants)' if options['post_messages'] else 'non publiés'}",
            ]
            if options["rename_server"]:
                lines.append("Le serveur Discord sera renommé.")
            if options["update_icon"]:
                lines.append("L'icône du serveur Discord sera mise à jour.")
            lines.append("")
            lines.append("Le déploiement peut prendre plusieurs minutes (limites de débit Discord). Ne fermez pas l'application. Aucun élément existant n'est supprimé.")
            if not confirm(self, "Déployer sur Discord", f"Confirmer le déploiement de « {srv['name']} » sur le serveur Discord {gid} ?",
                           confirm_label="Déployer maintenant", icon_name="rocket", details="\n".join(lines)):
                return
        self._dry = dry_run
        self._running = True
        self._last_report = None
        clear_layout(self.report_lay)
        self.log.clear()
        self._update_buttons()
        self.progress.setVisible(True)
        self.state_lbl.setText(("Simulation en cours…" if dry_run else "Déploiement en cours…") + " Les opérations s'affichent dans le journal.")
        self._append_log(("=== SIMULATION (aucune modification sur Discord) ===" if dry_run else "=== DÉPLOIEMENT SUR DISCORD ==="))
        w = FnWorker(deploy_task, self.ctx, self.server_id, token, gid, options=options, pass_progress=True)
        w.progress.connect(self._on_progress)
        w.done.connect(self._on_deploy_done)
        w.failed.connect(self._on_deploy_failed)
        self.worker = w
        self._workers.append(w)
        w.start()

    def _cancel(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.cancel_btn.setEnabled(False)
            self.state_lbl.setText("Annulation demandée : le déploiement s'arrête dès que possible (les éléments déjà créés sont conservés).")

    def _on_progress(self, message: str) -> None:
        level = "info"
        text = message
        parts = message.split("  ", 1)
        if len(parts) == 2 and parts[0].strip().lower() in ("info", "plan", "ok", "warn", "error"):
            level = parts[0].strip().lower()
            text = parts[1]
        prefix = _LEVEL_PREFIX.get(level, "INFO ")
        self.log.appendPlainText(f"{prefix} {text}")

    def _on_deploy_failed(self, msg: str) -> None:
        self.worker = None
        self._running = False
        self.cancel_btn.setEnabled(True)
        self.progress.setVisible(False)
        self._update_buttons()
        self._append_log(f"ERREUR {msg}")
        self.state_lbl.setText("Le déploiement a échoué. Consultez le journal et les erreurs ci-dessous.")
        alert(self, "Déploiement impossible", msg, kind="error")

    def _on_deploy_done(self, report: dict[str, Any]) -> None:
        self.worker = None
        self._running = False
        self.cancel_btn.setEnabled(True)
        self.progress.setVisible(False)
        self._last_report = report
        self._update_buttons()
        self._append_log("")
        self._append_log("=== RAPPORT ===")
        for line in format_deploy_report(report).splitlines():
            if line.strip():
                self.log.appendPlainText(line)
        clear_layout(self.report_lay)
        if report.get("cancelled"):
            self.state_lbl.setText("Déploiement annulé. Les éléments déjà créés sont conservés.")
            self.main.toast("Déploiement annulé.", "warning")
            fr = self._report_box("Déploiement annulé", report, "warn")
            self.report_lay.addWidget(fr)
            return
        if report.get("dry_run"):
            self.state_lbl.setText("Simulation terminée : aucune modification n'a été envoyée à Discord.")
            self.main.toast("Simulation terminée.", "success")
            self.report_lay.addWidget(self._report_box("Résultat de la simulation", report, "accent"))
            return
        errors_n = len(report.get("errors", []))
        self.state_lbl.setText("Déploiement terminé avec des erreurs." if errors_n else "Déploiement terminé.")
        if errors_n:
            self.main.toast(f"Déploiement terminé avec {errors_n} erreur(s).", "warning")
        else:
            self.main.toast("Déploiement terminé sur Discord.", "success")
        box = self._report_box("Déploiement terminé", report, "warn" if errors_n else "ok")
        self.report_lay.addWidget(box)
        self.ctx.notify("servers")

    def _report_box(self, title: str, report: dict[str, Any], kind: str) -> QFrame:
        color = {"ok": COLORS["green"], "warn": COLORS["amber"], "accent": COLORS["accent"]}.get(kind, COLORS["accent"])
        fr = QFrame()
        fr.setObjectName("insetCard")
        fr.setStyleSheet(f"QFrame#insetCard {{ background: {COLORS['surface2']}; border: 1px solid {color}; border-radius: 10px; }}")
        fl = QVBoxLayout(fr)
        fl.setContentsMargins(12, 10, 12, 10)
        fl.setSpacing(6)
        r = QHBoxLayout()
        r.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(pixmap("check" if kind == "ok" else ("warning" if kind == "warn" else "eye"), color, 15))
        r.addWidget(ic)
        r.addWidget(label(title, size=13, weight=700, color=color, wrap=False))
        r.addStretch(1)
        fl.addLayout(r)
        lines = [ln for ln in format_deploy_report(report).splitlines() if ln.strip() and not ln.startswith(title)][:12]
        for ln in lines:
            if ln.startswith("•"):
                fl.addWidget(small(ln, wrap=True))
        br = QHBoxLayout()
        br.setSpacing(6)
        if not report.get("dry_run") and not report.get("cancelled"):
            br.addWidget(btn("Voir les tickets", "ticket", "soft", size="sm", on_click=lambda: self.main.open_server(self.server_id, "tickets")))
            br.addWidget(btn("Ouvrir la page Bots", "bot", "ghost", size="sm", on_click=lambda: self.main.navigate("bots")))
        elif report.get("dry_run"):
            br.addWidget(btn("Lancer le déploiement réel", "rocket", "primary", size="sm", on_click=lambda: self._start(dry_run=False)))
        br.addStretch(1)
        fl.addLayout(br)
        return fr

    # ------------------------------------------------------------ hooks
    def on_show(self, **kwargs: Any) -> None:
        srv = self.ctx.active_server()
        new_id = srv["id"] if srv else None
        if new_id != self.server_id and not self._running:
            self._refresh_page()
        elif not self._running and self._body_built and srv is not None:
            # Rafraîchir l'état du plan (déployé / validité) sans perdre la saisie du serveur cible.
            gid = self.guild_edit.text().strip() or str(srv.get("guild_id") or "")
            if not self.guild_edit.text().strip() and gid:
                self.guild_edit.setText(gid)
            self._refresh_plan_card(srv)

    def _refresh_plan_card(self, srv: dict[str, Any]) -> None:
        try:
            if not hasattr(self, "target_card"):
                return
            errors, warnings = validate_plan(srv["plan"])
            clear_layout(self.errors_box)
            if errors:
                for e in errors[:4]:
                    r = QHBoxLayout()
                    ic = QLabel()
                    ic.setPixmap(pixmap("x", "#FF858A", 13))
                    r.addWidget(ic)
                    r.addWidget(label(e, size=12, color="#FF858A", wrap=True), 1)
                    self.errors_box.addLayout(r)
            else:
                ok_row = QHBoxLayout()
                ic = QLabel()
                ic.setPixmap(pixmap("check", COLORS["green"], 13))
                ok_row.addWidget(ic)
                ok_row.addWidget(label("Le plan est valide et prêt à être déployé.", size=12, color="#74E08E", wrap=False), 1)
                self.errors_box.addLayout(ok_row)
                if warnings:
                    self.errors_box.addWidget(small(f"{len(warnings)} avertissement(s) : " + " ; ".join(warnings[:2])))
        except RuntimeError:
            pass

    def on_topic(self, topic: str) -> None:
        if self._running:
            return
        if topic in ("active_server", "servers"):
            srv = self.ctx.active_server()
            new_id = srv["id"] if srv else None
            if new_id != self.server_id:
                self._workers_clear()
                self._refresh_page()

    def _workers_clear(self) -> None:
        self._workers = [w for w in self._workers if w.isRunning()]

    def on_close(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
