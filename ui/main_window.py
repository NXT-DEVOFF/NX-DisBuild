"""Fenêtre principale de NX-DisBuild : barre latérale, barre supérieure, pile de pages, toasts, bots."""
from __future__ import annotations

import base64
import importlib
import json
import time
import traceback
from typing import Any

from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QCursor, QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QMainWindow, QPushButton, QScrollArea, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)

from core import paths
from core.context import AppContext
from core.engine import engine_module
from ui.components import Pill, ScrollArea, btn, icon_button, refresh_style, reposition_toasts, show_toast
from ui.icons import icon, logo_icon, logo_pixmap, pixmap
from ui.theme import COLORS
from ui.workers import FnWorker, vps_sync_task

# Threads de synchronisation VPS encore actifs à la fermeture : laissés vivre jusqu'à la fin du processus.
_ORPHAN_WORKERS: list[Any] = []

# ---------------------------------------------------------------------------
# Navigation
# ---------------------------------------------------------------------------
NAV_GROUPS: list[tuple[str, list[tuple[str, str, str]]]] = [
    ("PILOTAGE", [
        ("dashboard", "Tableau de bord", "dashboard"),
        ("studio", "Studio IA", "sparkles"),
    ]),
    ("CONCEPTION", [
        ("editor", "Éditeur de serveur", "server"),
        ("permissions", "Permissions", "shield"),
        ("tickets", "Tickets", "ticket"),
        ("templates", "Modèles", "layers"),
    ]),
    ("DIFFUSION", [
        ("graphics", "Graphismes", "image"),
        ("deploy", "Déploiement", "rocket"),
        ("bots", "Bots Discord", "bot"),
    ]),
    ("EXPLOITATION", [
        ("backups", "Sauvegardes", "archive"),
        ("moderation", "Modération & journaux", "gavel"),
        ("settings", "Paramètres & sécurité", "settings"),
    ]),
]

PAGE_MODULES: dict[str, tuple[str, str, str]] = {
    # id: (module, classe, titre)
    "dashboard": ("ui.pages.dashboard", "DashboardPage", "Tableau de bord"),
    "studio": ("ui.pages.ai_studio", "AIStudioPage", "Studio IA"),
    "editor": ("ui.pages.server_editor", "ServerEditorPage", "Éditeur de serveur"),
    "permissions": ("ui.pages.permissions_page", "PermissionsPage", "Permissions"),
    "tickets": ("ui.pages.tickets_page", "TicketsPage", "Tickets"),
    "templates": ("ui.pages.templates_page", "TemplatesPage", "Modèles"),
    "graphics": ("ui.pages.graphics_page", "GraphicsPage", "Graphismes"),
    "deploy": ("ui.pages.deploy_page", "DeployPage", "Déploiement"),
    "bots": ("ui.pages.bots_page", "BotsPage", "Bots Discord"),
    "backups": ("ui.pages.backups_page", "BackupsPage", "Sauvegardes"),
    "moderation": ("ui.pages.moderation_page", "ModerationPage", "Modération & journaux"),
    "settings": ("ui.pages.settings_page", "SettingsPage", "Paramètres & sécurité"),
}


class MainWindow(QMainWindow):
    notify_signal = Signal(str)
    bot_state_signal = Signal(int, str, str)
    bot_log_signal = Signal(int, str, str)
    bot_event_signal = Signal(str)
    VPS_ACTIVITY_SYNC_INTERVAL_MS = 60000  # synchronisation régulière de l'activité des bots VPS
    VPS_ACTIVITY_MIN_GAP_S = 15.0  # délai minimal entre deux synchronisations automatiques

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.pages: dict[str, QWidget] = {}
        self._nav_buttons: dict[str, QPushButton] = {}
        self._current_page: str | None = None
        self._fade_anim: QPropertyAnimation | None = None
        self.bot_hosts: dict[int, Any] = {}
        # Dernier état connu des bots hébergés sur un VPS : bot_id → (state, message).
        self.bot_remote: dict[int, tuple[str, str]] = {}
        # État réel de connexion Discord des bots hébergés sur un VPS : bot_id → {state, connected, user, message, …}.
        self.bot_remote_discord: dict[int, dict[str, Any]] = {}
        self.bot_logs: dict[int, list[tuple[str, str]]] = {}
        self._active_toasts: list[Any] = []
        # Synchronisation de l'activité des bots hébergés sur le VPS (tickets, avertissements, sanctions).
        self.vps_activity_worker: FnWorker | None = None
        self._vps_activity_attempt_at = 0.0
        self.vps_activity_synced_at = 0.0

        self.setWindowTitle("NX-DisBuild — Studio de serveurs Discord par IA")
        self.setWindowIcon(logo_icon())
        # Taille minimale de référence (1160 × 640), réduite si l'écran utile est plus petit :
        # écran 1366 × 768 avec une mise à l'échelle Windows de 125 % ou 150 %.
        self._apply_screen_limits()

        self.notify_signal.connect(self._dispatch_notify)
        self.bot_state_signal.connect(self._on_bot_state)
        self.bot_log_signal.connect(self._on_bot_log)
        self.bot_event_signal.connect(self._dispatch_notify)
        self.ctx.set_notifier(self.notify_signal.emit)

        self._build_ui()
        self._restore_geometry()
        self._update_topbar_for_width()
        self.refresh_server_combo()
        self.refresh_status_pills()
        self._vps_sync_timer = QTimer(self)
        self._vps_sync_timer.setInterval(self.VPS_ACTIVITY_SYNC_INTERVAL_MS)
        self._vps_sync_timer.timeout.connect(self._vps_activity_tick)
        self._vps_sync_timer.start()
        self.navigate("dashboard")

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QWidget()
        root_lay = QHBoxLayout(root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        root_lay.addWidget(self._build_sidebar())

        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)
        root_lay.addWidget(right, 1)

        right_lay.addWidget(self._build_topbar())

        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")
        right_lay.addWidget(self.stack, 1)

        # Cadre défilant englobant : si l'écran utile est plus petit que la mise en page
        # (1366 × 768 à 150 %), la fenêtre reste entière dans l'écran et le contenu reste
        # accessible par défilement horizontal ou vertical. La taille du contenu est gérée
        # par `_fit_frame_content` (pas de redimensionnement automatique Qt).
        self._frame_root = root
        self._fit_busy = False
        self._fit_scheduled = False
        self.frame_scroll = QScrollArea()
        self.frame_scroll.setObjectName("windowScroll")
        self.frame_scroll.setWidgetResizable(False)
        self.frame_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.frame_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.frame_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.frame_scroll.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.frame_scroll.viewport().setAutoFillBackground(False)
        self.frame_scroll.viewport().installEventFilter(self)
        root.installEventFilter(self)
        self.frame_scroll.setWidget(root)
        self.setCentralWidget(self.frame_scroll)

    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(244)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(14, 12, 14, 10)
        lay.setSpacing(3)

        # Logo
        logo_row = QHBoxLayout()
        logo_row.setSpacing(10)
        logo_row.setContentsMargins(6, 0, 0, 2)
        logo_lbl = QLabel()
        logo_lbl.setPixmap(logo_pixmap(36))
        logo_lbl.setFixedSize(38, 38)
        logo_row.addWidget(logo_lbl)
        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        brand = QLabel("NX-DisBuild")
        brand.setObjectName("brand")
        sub = QLabel("STUDIO DE SERVEURS IA")
        sub.setObjectName("brandSub")
        brand_col.addWidget(brand)
        brand_col.addWidget(sub)
        logo_row.addLayout(brand_col, 1)
        lay.addLayout(logo_row)
        lay.addSpacing(6)

        # Navigation dans une zone défilante : les 12 entrées tiennent à 688 px de haut (écran
        # 1366 × 768 à 100 %) ; sur un écran plus bas, un défilement vertical mène aux entrées basses.
        nav_scroll = ScrollArea(spacing=1, margins=(0, 0, 0, 0))
        nav_scroll.setMinimumHeight(90)
        # Les libellés contiennent « && » (mnémonique échappé) : sans ce réglage, Qt calcule une largeur
        # minimale trop grande et les boutons dépassent la largeur de la barre latérale.
        nav_scroll.widget().setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        for group_name, items in NAV_GROUPS:
            gl = QLabel(group_name)
            gl.setObjectName("section")
            gl.setContentsMargins(10, 5, 0, 2)
            nav_scroll.add(gl)
            for page_id, label_text, icon_name in items:
                b = QPushButton("  " + label_text.replace("&", "&&"))
                b.setProperty("variant", "nav")
                b.setProperty("active", "false")
                b.setFixedHeight(34)
                b.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                b.setIcon(icon(icon_name, "#8E97A9", 17))
                b.setIconSize(QSize(17, 17))
                b.setStyleSheet("padding: 0px 8px;")
                b.clicked.connect(lambda checked=False, pid=page_id: self.navigate(pid))
                nav_scroll.add(b)
                self._nav_buttons[page_id] = b
        nav_scroll.add(None)
        lay.addWidget(nav_scroll, 1)

        # Bandeau d'état en bas de la barre latérale
        status_card = QFrame()
        status_card.setObjectName("inset")
        sl = QVBoxLayout(status_card)
        sl.setContentsMargins(10, 6, 10, 6)
        sl.setSpacing(4)
        self.side_ai_pill = Pill("IA non configurée", "warn", "sparkles")
        self.side_discord_pill = Pill("Aucun bot actif", "muted", "bot")
        sl.addWidget(self.side_ai_pill, 0, Qt.AlignmentFlag.AlignLeft)
        sl.addWidget(self.side_discord_pill, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(status_card)
        ver = QLabel(f"NX-DisBuild v{paths.APP_VERSION}  ·  {paths.APP_PUBLISHER}")
        ver.setObjectName("small")
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ver.setContentsMargins(0, 3, 0, 0)
        lay.addWidget(ver)
        return side

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topbar")
        bar.setFixedHeight(62)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(22, 0, 22, 0)
        lay.setSpacing(10)

        self.top_title = QLabel("Tableau de bord")
        self.top_title.setFont(__import__("ui.theme", fromlist=["font"]).font(15.5, 700))
        lay.addWidget(self.top_title)
        lay.addStretch(1)

        srv_icon = QLabel()
        srv_icon.setPixmap(pixmap("server", COLORS["text2"], 15))
        srv_icon.setFixedSize(18, 18)
        lay.addWidget(srv_icon)
        self.server_combo = QComboBox()
        self.server_combo.setMinimumWidth(240)
        self.server_combo.setMaximumWidth(320)
        self.server_combo.setFixedHeight(34)
        self.server_combo.setToolTip("Serveur actif : les pages travaillent sur ce serveur.")
        self.server_combo.currentIndexChanged.connect(self._on_server_combo_changed)
        lay.addWidget(self.server_combo)

        lay.addWidget(icon_button("plus", "Nouveau serveur (Studio IA)", variant="ghost", size=34, icon_size=16, on_click=lambda: self.navigate("studio", focus=True)))
        deploy_btn = btn("Déployer", "rocket", "primary", size="sm", tooltip="Ouvrir la page de déploiement vers Discord", on_click=self.quick_deploy)
        deploy_btn.setFixedHeight(34)
        lay.addWidget(deploy_btn)

        sep = QFrame()
        sep.setObjectName("vdivider")
        sep.setFixedHeight(24)
        lay.addSpacing(4)
        lay.addWidget(sep)
        lay.addSpacing(4)

        self.top_ai_pill = Pill("IA non configurée", "warn", "sparkles")
        self.top_ai_pill.setToolTip("État de la connexion NVIDIA NIM. Cliquez pour configurer.")
        self.top_ai_pill.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.top_ai_pill.mouseReleaseEvent = lambda ev: self.navigate("settings", section="ai")  # type: ignore[method-assign]
        lay.addWidget(self.top_ai_pill)
        self.top_bot_pill = Pill("Aucun bot actif", "muted", "bot")
        self.top_bot_pill.setToolTip("Bots Discord en cours d'exécution. Cliquez pour ouvrir la page Bots.")
        self.top_bot_pill.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.top_bot_pill.mouseReleaseEvent = lambda ev: self.navigate("bots")  # type: ignore[method-assign]
        lay.addWidget(self.top_bot_pill)
        return bar

    # -------------------------------------------------------------- navigation
    def _ensure_page(self, page_id: str) -> QWidget:
        if page_id in self.pages:
            return self.pages[page_id]
        if page_id not in PAGE_MODULES:
            raise KeyError(f"Page inconnue : {page_id}")
        module_name, class_name, _title = PAGE_MODULES[page_id]
        module = importlib.import_module(module_name)
        cls = getattr(module, class_name)
        page = cls(self)
        self.pages[page_id] = page
        self.stack.addWidget(page)
        return page

    def navigate(self, page_id: str, **kwargs: Any) -> None:
        """Affiche une page et transmet les arguments à son hook `on_show`."""
        if page_id not in PAGE_MODULES:
            return
        try:
            page = self._ensure_page(page_id)
        except Exception as exc:
            import logging
            logging.getLogger("nxdisbuild").exception("Chargement de la page %s impossible", page_id)
            self.toast(f"Page indisponible : {exc}", "error")
            return
        self.stack.setCurrentWidget(page)
        self._current_page = page_id
        self.top_title.setText(PAGE_MODULES[page_id][2])
        for pid, b in self._nav_buttons.items():
            active = "true" if pid == page_id else "false"
            if b.property("active") != active:
                b.setProperty("active", active)
                refresh_style(b)
                b.setIcon(icon(next(n[2] for _g, items in NAV_GROUPS for n in items if n[0] == pid),
                               "#B9C2FF" if active == "true" else "#8E97A9", 17))
        self._fade_in(page)
        if hasattr(page, "on_show"):
            try:
                page.on_show(**kwargs)
            except Exception:
                import logging
                logging.getLogger("nxdisbuild").exception("on_show de la page %s", page_id)
        # Une page créée ou remplie peut augmenter la taille minimale de la mise en page.
        self._fit_frame_content()

    def _fade_in(self, page: QWidget) -> None:
        if not self.ctx.settings.get("animations", True):
            return
        try:
            eff = QGraphicsOpacityEffect(page)
            eff.setOpacity(0.0)
            page.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", self)
            anim.setDuration(150)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)

            def _done() -> None:
                if page.graphicsEffect() is eff:
                    page.setGraphicsEffect(None)

            anim.finished.connect(_done)
            self._fade_anim = anim
            anim.start()
        except Exception:
            page.setGraphicsEffect(None)

    def quick_deploy(self) -> None:
        self.navigate("deploy")

    def open_server(self, server_id: int, page: str | None = None) -> None:
        self.ctx.set_active_server(server_id)
        self.navigate(page or "editor")

    def current_server(self) -> dict[str, Any] | None:
        return self.ctx.active_server()

    def toast(self, text: str, kind: str = "info") -> None:
        show_toast(self, text, kind)

    # ------------------------------------------------- synchronisation du VPS
    def _vps_activity_tick(self) -> None:
        """Synchronisation régulière : ignorée quand la fenêtre est réduite ou masquée."""
        try:
            if not self.isVisible() or self.isMinimized():
                return
        except Exception:
            pass
        self.sync_vps_activity(manual=False)

    def sync_vps_activity(self, manual: bool = False) -> None:
        """Synchronise les tickets, avertissements et sanctions des bots hébergés sur le VPS.

        Au clic (`manual=True`), un message indique le résultat ou la cause de l'échec. En automatique,
        la synchronisation est limitée à une toutes les 15 secondes et les erreurs sont ignorées.
        """
        if self.vps_activity_worker is not None:
            if manual:
                self.toast("Synchronisation du VPS déjà en cours.", "info")
            return
        now = time.monotonic()
        if not manual and self._vps_activity_attempt_at and (now - self._vps_activity_attempt_at) < self.VPS_ACTIVITY_MIN_GAP_S:
            return
        from core import vps as vps_core
        try:
            cfg = vps_core.load_config(self.ctx)
        except Exception:
            cfg = None
        if cfg is None or not vps_core.is_configured(cfg):
            if manual:
                self.toast("Configurez d'abord le VPS dans la page Bots Discord.", "warning")
            return
        bot_ids = vps_core.hosted_bot_ids(self.ctx)
        if not bot_ids:
            if manual:
                self.toast("Aucun bot hébergé sur le VPS à synchroniser.", "info")
            return
        self._vps_activity_attempt_at = now
        worker = FnWorker(vps_sync_task, self.ctx, cfg)
        worker.done.connect(lambda result, m=manual: self._on_vps_activity_done(result, m))
        worker.failed.connect(lambda message, m=manual: self._on_vps_activity_failed(message, m))
        worker.finished.connect(self._on_vps_worker_finished)
        self.vps_activity_worker = worker
        worker.start()

    def _on_vps_worker_finished(self) -> None:
        if self.vps_activity_worker is not None and not self.vps_activity_worker.isRunning():
            self.vps_activity_worker = None

    def _on_vps_activity_done(self, result: Any, manual: bool) -> None:
        res = result if isinstance(result, dict) else {}
        self.vps_activity_synced_at = time.time()
        added = int(res.get("added") or 0)
        updated = int(res.get("updated") or 0)
        errors = res.get("errors") if isinstance(res.get("errors"), dict) else {}
        changed = res.get("changed") if isinstance(res.get("changed"), list) else []
        for key in changed:
            if key in ("tickets", "warnings", "sanctions"):
                self._dispatch_notify(key)
        parts: list[str] = []
        for key, label in (("tickets", "ticket"), ("warnings", "avertissement"), ("sanctions", "sanction")):
            part = res.get(key)
            n = int(part.get("added") or 0) if isinstance(part, dict) else 0
            if n:
                parts.append(f"{n} {label}{'s' if n > 1 else ''}")
        text = f"{added} ajout{'s' if added > 1 else ''}" + (f" ({', '.join(parts)})" if parts else "")
        text += f", {updated} mise{'s' if updated > 1 else ''} à jour"
        if not added and not updated:
            text = "aucun changement"
        if manual:
            if errors:
                first = next(iter(errors.values()))
                self.toast(f"Synchronisation VPS partielle : {text}. Échec : {str(first)[:140]}", "warning")
            else:
                self.toast(f"Synchronisation VPS terminée : {text}.", "success")
        elif added:
            self.toast(f"VPS : {text}.", "info")

    def _on_vps_activity_failed(self, message: str, manual: bool) -> None:
        if manual:
            self.toast(f"Synchronisation du VPS impossible : {str(message)[:180]}", "error")

    # ------------------------------------------------------------- barre serveur
    def refresh_server_combo(self) -> None:
        servers = self.ctx.list_servers()
        active = self.ctx.active_server_id()
        self.server_combo.blockSignals(True)
        self.server_combo.clear()
        if not servers:
            self.server_combo.addItem("Aucun serveur enregistré", None)
            self.server_combo.setEnabled(False)
        else:
            self.server_combo.setEnabled(True)
            for srv in servers:
                self.server_combo.addItem(srv["name"], srv["id"])
            idx = self.server_combo.findData(active)
            self.server_combo.setCurrentIndex(max(0, idx))
        self.server_combo.blockSignals(False)

    def _on_server_combo_changed(self, _index: int) -> None:
        sid = self.server_combo.currentData()
        if sid is not None and sid != self.ctx.active_server_id():
            self.ctx.set_active_server(int(sid))

    def refresh_status_pills(self) -> None:
        has_key = self.ctx.has_nvidia_key()
        running = sum(1 for h in self.bot_hosts.values() if getattr(h, "state", "") in ("running", "starting", "reconnecting"))
        for bid, (rstate, _rmsg) in self.bot_remote.items():
            if rstate not in ("running", "starting"):
                continue
            bot = self.ctx.db.get_bot(bid)
            try:
                meta = json.loads((bot or {}).get("config_json") or "{}")
            except (TypeError, ValueError):
                meta = {}
            if isinstance(meta, dict) and meta.get("host") == "vps":
                # Un bot dont la passerelle Discord est déconnectée ou en erreur n'est pas compté comme actif.
                discord = self.bot_remote_discord.get(bid) or {}
                if str(discord.get("state") or "") in ("disconnected", "error"):
                    continue
                running += 1
        if has_key:
            self.top_ai_pill.set("NVIDIA prêt", "ok", "sparkles")
            self.side_ai_pill.set("NVIDIA prêt", "ok", "sparkles")
        else:
            self.top_ai_pill.set("IA non configurée", "warn", "sparkles")
            self.side_ai_pill.set("IA non configurée", "warn", "sparkles")
        if running:
            self.top_bot_pill.set(f"{running} bot{'s' if running > 1 else ''} actif{'s' if running > 1 else ''}", "ok", "bot")
            self.side_discord_pill.set(f"{running} bot{'s' if running > 1 else ''} actif{'s' if running > 1 else ''}", "ok", "bot")
        else:
            self.top_bot_pill.set("Aucun bot actif", "muted", "bot")
            self.side_discord_pill.set("Aucun bot actif", "muted", "bot")

    # ----------------------------------------------------------- notifications
    def _dispatch_notify(self, topic: str) -> None:
        try:
            if topic in ("servers", "active_server"):
                self.refresh_server_combo()
            if topic in ("vault", "nvidia"):
                self.refresh_status_pills()
            # Seule la page visible est notifiée en direct ; les autres se rafraîchissent dans `on_show`.
            page = self.pages.get(self._current_page) if self._current_page else None
            if page is not None and hasattr(page, "on_topic"):
                try:
                    page.on_topic(topic)
                except Exception:
                    import logging
                    logging.getLogger("nxdisbuild").exception("on_topic(%s) en échec", topic)
        except Exception:
            import logging
            logging.getLogger("nxdisbuild").exception("Notification %s en échec", topic)

    # ------------------------------------------------------------------- bots
    def start_bot(self, bot_id: int, token: str) -> Any:
        """Démarre un bot Discord dans un thread dédié et l'enregistre."""
        if bot_id in self.bot_hosts:
            return self.bot_hosts[bot_id]
        bot = self.ctx.db.get_bot(bot_id)
        if not bot:
            raise RuntimeError("Bot introuvable.")
        runtime = engine_module("runtime")
        host = runtime.BotHost(
            bot_id, bot["name"], token, self.ctx.db,
            on_state=lambda bid, st, msg: self.bot_state_signal.emit(bid, st, msg),
            on_log=lambda bid, lvl, msg: self.bot_log_signal.emit(bid, lvl, msg),
            on_event=lambda topic: self.bot_event_signal.emit(topic),
        )
        self.bot_hosts[bot_id] = host
        self.bot_logs.setdefault(bot_id, [])
        host.start()
        self.ctx.log("bot", f"Démarrage du bot « {bot['name']} »", bot["name"], "info")
        self.refresh_status_pills()
        return host

    def stop_bot(self, bot_id: int) -> None:
        host = self.bot_hosts.pop(bot_id, None)
        if host is not None:
            try:
                host.stop()
            except Exception:
                pass
            bot = self.ctx.db.get_bot(bot_id)
            self.ctx.log("bot", f"Arrêt du bot « {bot['name'] if bot else bot_id} »", bot["name"] if bot else "", "info")
        self.refresh_status_pills()
        page = self.pages.get("bots")
        if page is not None and hasattr(page, "on_bot_state"):
            try:
                page.on_bot_state(bot_id)  # type: ignore[attr-defined]
            except Exception:
                pass

    def set_bot_remote_state(self, bot_id: int, state: str, message: str = "", *, discord: dict[str, Any] | None = None,
                             notify: bool = True) -> None:
        """Mémorise l'état d'un bot hébergé sur un VPS : service systemd et connexion Discord réelle."""
        self.bot_remote[int(bot_id)] = (str(state or "unknown"), str(message or ""))
        self.bot_remote_discord[int(bot_id)] = dict(discord) if isinstance(discord, dict) else {}
        if not notify:
            return
        self.refresh_status_pills()
        page = self.pages.get("bots")
        if page is not None and hasattr(page, "on_bot_state"):
            try:
                page.on_bot_state(bot_id)  # type: ignore[attr-defined]
            except Exception:
                pass

    def clear_bot_remote_state(self, bot_id: int) -> None:
        self.bot_remote_discord.pop(int(bot_id), None)
        if self.bot_remote.pop(int(bot_id), None) is not None:
            self.refresh_status_pills()

    def bot_state(self, bot_id: int) -> tuple[str, str]:
        host = self.bot_hosts.get(bot_id)
        if host is None:
            return "stopped", "Arrêté"
        try:
            return host.state, host.state_message
        except Exception:
            return "stopped", "Arrêté"

    def _on_bot_state(self, bot_id: int, state: str, message: str) -> None:
        self.refresh_status_pills()
        page = self.pages.get("bots")
        if page is not None and hasattr(page, "on_bot_state"):
            try:
                page.on_bot_state(bot_id)  # type: ignore[attr-defined]
            except Exception:
                pass
        if state == "error":
            self.toast(f"Bot : {message[:160]}", "error")

    def _on_bot_log(self, bot_id: int, level: str, message: str) -> None:
        logs = self.bot_logs.setdefault(bot_id, [])
        logs.append((level, message))
        if len(logs) > 400:
            del logs[: len(logs) - 400]
        page = self.pages.get("bots")
        if page is not None and hasattr(page, "on_bot_log"):
            try:
                page.on_bot_log(bot_id, level, message)  # type: ignore[attr-defined]
            except Exception:
                pass

    # ------------------------------------------------------------- évènements
    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._update_topbar_for_width()
        self._fit_frame_content()
        reposition_toasts(self)

    def eventFilter(self, obj: Any, event: Any) -> bool:
        scroll = getattr(self, "frame_scroll", None)
        if scroll is not None:
            etype = event.type()
            # Le viewport change de taille (fenêtre redimensionnée, barre de défilement) ou la mise en
            # page change de taille minimale (autre page, autre onglet) : on réajuste le contenu.
            if (obj is scroll.viewport() and etype == QEvent.Type.Resize) or (
                obj is self._frame_root and etype == QEvent.Type.LayoutRequest
            ):
                if not self._fit_busy and not self._fit_scheduled:
                    self._fit_scheduled = True
                    QTimer.singleShot(0, self._run_scheduled_fit)
        return super().eventFilter(obj, event)

    def _run_scheduled_fit(self) -> None:
        self._fit_scheduled = False
        self._fit_frame_content()

    def _fit_frame_content(self) -> None:
        """Ajuste le contenu au cadre : taille du cadre, jamais moins que la mise en page minimale.

        Si l'écran utile est plus petit que cette mise en page (1366 × 768 à 150 %), le contenu
        garde sa taille minimale et le cadre affiche des barres de défilement.
        """
        root = getattr(self, "_frame_root", None)
        scroll = getattr(self, "frame_scroll", None)
        if root is None or scroll is None or self._fit_busy:
            return
        self._fit_busy = True
        try:
            vp = scroll.viewport().size()
            lay = root.layout()
            if lay is not None:
                lay.activate()
            minimum = lay.minimumSize() if lay is not None else root.minimumSizeHint()
            w = max(vp.width(), minimum.width())
            h = max(vp.height(), minimum.height())
            if (w, h) != (root.width(), root.height()):
                root.resize(w, h)
        finally:
            self._fit_busy = False

    # Décor de fenêtre Windows (bordures invisibles + barre de titre), ajouté à la taille cliente.
    _FRAME_W = 16
    _FRAME_H = 40
    # Taille minimale de référence de la fenêtre (taille cliente).
    _DESIGN_MIN_W = 1160
    _DESIGN_MIN_H = 640

    def _available_geometry(self) -> Any:
        screen = QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen is not None else None

    def _fit_size(self) -> tuple[int, int] | None:
        """Taille cliente maximale qui tient dans l'écran utile (barre des tâches exclue)."""
        avail = self._available_geometry()
        if avail is None:
            return None
        return max(360, avail.width() - self._FRAME_W), max(240, avail.height() - self._FRAME_H)

    def _apply_screen_limits(self) -> None:
        """La taille minimale ne dépasse jamais l'écran utile.

        Sur un grand écran, la fenêtre reste bornée à 1160 × 640. Sur un écran 1366 × 768 avec une
        mise à l'échelle Windows (125 %, 150 %), l'écran logique est plus petit : la fenêtre peut
        alors descendre sous 1160 × 640 pour tenir entièrement dans l'écran utile.
        """
        fit = self._fit_size()
        if fit is None:
            self.setMinimumSize(self._DESIGN_MIN_W, self._DESIGN_MIN_H)
            return
        fit_w, fit_h = fit
        self.setMinimumSize(min(self._DESIGN_MIN_W, fit_w), min(self._DESIGN_MIN_H, fit_h))

    def _update_topbar_for_width(self) -> None:
        """Fenêtre étroite (écran 1366 × 768 à 125 % ou 150 %) : la liste des serveurs se resserre."""
        combo = getattr(self, "server_combo", None)
        if combo is None:
            return
        target = 150 if self.width() < self._DESIGN_MIN_W else 240
        if combo.minimumWidth() != target:
            combo.setMinimumWidth(target)

    def _apply_default_geometry(self) -> None:
        """Taille par défaut bornée à l'écran utile : la fenêtre ne passe pas sous la barre des tâches."""
        avail = self._available_geometry()
        fit = self._fit_size()
        if avail is None or fit is None:
            self.resize(1420, 880)
            return
        fit_w, fit_h = fit
        w = max(self.minimumWidth(), min(1420, fit_w))
        h = max(self.minimumHeight(), min(880, fit_h))
        self.resize(w, h)
        self.move(
            avail.x() + max(0, (avail.width() - w - self._FRAME_W) // 2),
            avail.y() + max(0, (avail.height() - h - self._FRAME_H) // 2),
        )

    def _clamp_to_screen(self) -> None:
        """Ramène une géométrie restaurée dans l'écran utile (changement de résolution ou d'écran)."""
        avail = self._available_geometry()
        fit = self._fit_size()
        if avail is None or fit is None:
            return
        self._apply_screen_limits()
        fit_w, fit_h = fit
        w = min(self.width(), max(self.minimumWidth(), fit_w))
        h = min(self.height(), max(self.minimumHeight(), fit_h))
        if (w, h) != (self.width(), self.height()):
            self.resize(w, h)
        x = min(max(self.x(), avail.x()), avail.x() + max(0, avail.width() - self.width() - self._FRAME_W))
        y = min(max(self.y(), avail.y()), avail.y() + max(0, avail.height() - self.height() - self._FRAME_H))
        self.move(x, y)

    def _restore_geometry(self) -> None:
        raw = self.ctx.settings.get("window_geometry")
        restored = False
        if raw:
            try:
                restored = bool(self.restoreGeometry(base64.b64decode(raw.encode("ascii"))))
            except Exception:
                restored = False
        if restored:
            self._clamp_to_screen()
        else:
            self._apply_default_geometry()

    def _save_geometry(self) -> None:
        try:
            self.ctx.settings.set("window_geometry", base64.b64encode(bytes(self.saveGeometry())).decode("ascii"))
        except Exception:
            pass

    def closeEvent(self, event: QCloseEvent) -> None:
        try:
            self._vps_sync_timer.stop()
        except Exception:
            pass
        worker = self.vps_activity_worker
        if worker is not None:
            for sig in (worker.done, worker.failed, worker.finished):
                try:
                    sig.disconnect()
                except Exception:
                    pass
            try:
                worker.cancel()
                if worker.isRunning():
                    worker.wait(1500)
                if worker.isRunning():
                    _ORPHAN_WORKERS.append(worker)
            except Exception:
                pass
            self.vps_activity_worker = None
        for page in list(self.pages.values()):
            if hasattr(page, "on_close"):
                try:
                    page.on_close()
                except Exception:
                    traceback.print_exc()
        for bot_id in list(self.bot_hosts):
            host = self.bot_hosts.pop(bot_id)
            try:
                host.stop()
            except Exception:
                pass
        self._save_geometry()
        try:
            self.ctx.set_notifier(None)
            self.ctx.close()
        except Exception:
            pass
        event.accept()
        super().closeEvent(event)
