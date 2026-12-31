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

from core import alerts as alert_rules
from core import paths, updates
from core.context import AppContext
from core.engine import engine_module
from core.utils import now_iso, open_url
from ui.components import Pill, ScrollArea, btn, icon_button, refresh_style, reposition_toasts, show_toast
from ui.icons import icon, logo_icon, logo_pixmap, pixmap
from ui.notifications import WindowsNotifier
from ui.theme import COLORS
from ui.workers import FnWorker, vps_status_task, vps_sync_task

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
    VPS_STATUS_POLL_MS = 25000  # surveillance de l'état des bots VPS en arrière-plan (alertes Windows)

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
        # Surveillance de l'état des bots hébergés sur le VPS et alertes Windows.
        self.vps_status_worker: FnWorker | None = None
        self._vps_bot_problems: dict[int, str] = {}
        # Arrêts demandés depuis l'application (bot_id → fin de validité monotone) : aucune alerte de panne.
        self._vps_expected_stop: dict[int, float] = {}
        self._closing = False
        # Vérification des mises à jour de l'application (GitHub Releases).
        self.update_worker: FnWorker | None = None
        self._update_autocheck_started = False
        self._update_announced: set[str] = set()
        self.update_state: dict[str, Any] = {
            "state": "idle", "available": False, "current": paths.APP_VERSION, "latest": "", "version": "",
            "url": updates.LATEST_RELEASE_PAGE_URL, "error": "", "checked_at": "", "published_at": "",
            "notes": "", "manual": False,
        }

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
        self.notifier = WindowsNotifier(self)
        self._restore_geometry()
        self._update_topbar_for_width()
        self.refresh_server_combo()
        self.refresh_status_pills()
        self._vps_sync_timer = QTimer(self)
        self._vps_sync_timer.setInterval(self.VPS_ACTIVITY_SYNC_INTERVAL_MS)
        self._vps_sync_timer.timeout.connect(self._vps_activity_tick)
        self._vps_sync_timer.start()
        self._vps_status_timer = QTimer(self)
        self._vps_status_timer.setInterval(self.VPS_STATUS_POLL_MS)
        self._vps_status_timer.timeout.connect(self._vps_status_tick)
        self._vps_status_timer.start()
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
        self.top_update_pill = Pill("Mise à jour disponible", "warn", "download")
        self.top_update_pill.setToolTip("Une nouvelle version de NX-DisBuild est publiée sur GitHub. Cliquez pour l'ouvrir dans Paramètres & sécurité.")
        self.top_update_pill.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.top_update_pill.mouseReleaseEvent = lambda ev: self.navigate("settings", section="data")  # type: ignore[method-assign]
        self.top_update_pill.hide()
        lay.addWidget(self.top_update_pill)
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
        """Synchronisation régulière, y compris fenêtre réduite : les alertes Windows restent actives."""
        if self._closing:
            return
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
        for alert in self._activity_alerts(res):
            self._windows_alert(alert["title"], alert["body"], alert["kind"])

    def _activity_alerts(self, res: dict[str, Any]) -> list[dict[str, str]]:
        """Alertes Windows pour les nouveaux tickets, avertissements et sanctions importés du VPS."""
        try:
            bots = {int(b["id"]): str(b.get("name") or "") for b in self.ctx.db.list_bots()}
        except Exception:
            bots = {}
        return alert_rules.activity_alerts(res, bots)

    def _on_vps_activity_failed(self, message: str, manual: bool) -> None:
        if manual:
            self.toast(f"Synchronisation du VPS impossible : {str(message)[:180]}", "error")

    # ------------------------------------------------------- alertes Windows
    def notifications_enabled(self) -> bool:
        """Vrai quand les alertes Windows sont activées dans les paramètres (activées par défaut)."""
        try:
            return bool(self.ctx.settings.get("windows_notifications", True))
        except Exception:
            return True

    def _windows_alert(self, title: str, body: str, kind: str = "info") -> bool:
        """Envoie une notification Windows si l'option est active et que la fenêtre n'est pas consultée."""
        if not self.notifications_enabled():
            return False
        try:
            if self.isActiveWindow() and not self.isMinimized():
                return False  # la fenêtre affiche déjà le toast intégré
        except Exception:
            pass
        try:
            return bool(self.notifier.notify(title, body, kind))
        except Exception:
            return False

    def expect_vps_stop(self, bot_id: int, seconds: float = 300.0) -> None:
        """Signale une opération qui arrête ou redémarre le bot : aucun avertissement de panne pendant ce temps."""
        self._vps_expected_stop[int(bot_id)] = time.monotonic() + max(1.0, float(seconds))

    def clear_vps_stop_expectation(self, bot_id: int) -> None:
        self._vps_expected_stop.pop(int(bot_id), None)

    def _check_vps_bot_alert(self, bot_id: int, state: Any, message: Any, discord: dict[str, Any],
                             prev_state: Any = None, prev_discord: Any = None) -> None:
        """Alerte (toast et notification Windows) quand un bot VPS se déconnecte, s'arrête ou tombe en erreur."""
        service = str(state or "").strip().lower()
        conn = str((discord or {}).get("state") or "").strip().lower() if isinstance(discord, dict) else ""
        expected_until = self._vps_expected_stop.get(bot_id)
        expected = expected_until is not None and time.monotonic() <= expected_until
        if expected_until is not None and not expected:
            self._vps_expected_stop.pop(bot_id, None)
        if expected and service in ("stopped", "not_installed"):
            # Arrêt ou désinstallation demandés depuis l'application : aucune alerte.
            self._vps_expected_stop.pop(bot_id, None)
            self._vps_bot_problems.pop(bot_id, None)
            return
        problem = alert_rules.vps_bot_problem(state, discord)
        if problem is None:
            return  # VPS injoignable : aucune observation, le problème mémorisé est conservé
        if not problem and not expected and service == "stopped" and conn == "disconnected":
            prev_service = str(prev_state or "").strip().lower()
            prev_conn = str((prev_discord or {}).get("state") or "").strip().lower() if isinstance(prev_discord, dict) else ""
            if prev_service == "running" and prev_conn in ("connected", "connecting", "reconnecting"):
                problem = "stopped:unexpected"  # bot actif et connecté, arrêté sans erreur (arrêt subi)
        previous = self._vps_bot_problems.get(bot_id, "")
        if problem == previous:
            return
        if not problem:
            self._vps_bot_problems.pop(bot_id, None)
            return
        self._vps_bot_problems[bot_id] = problem
        bot = self.ctx.db.get_bot(bot_id) or {}
        name = str(bot.get("name") or f"Bot {bot_id}")
        alert = alert_rules.vps_bot_alert(name, state, message, discord, problem)
        if not alert:
            return
        self.toast(f"{alert['title']} : {alert['body']}", alert["kind"])
        self._windows_alert(alert["title"], alert["body"], alert["kind"])

    # ------------------------------------------------- surveillance des bots VPS
    def _vps_status_tick(self) -> None:
        """Interroge l'état des bots VPS même en arrière-plan (la page Bots le fait déjà quand elle est visible)."""
        if self._closing or self.vps_status_worker is not None:
            return
        page = self.pages.get("bots")
        if self._current_page == "bots" and page is not None:
            try:
                if page.isVisible() and not self.isMinimized():
                    return  # la page Bots actualise elle-même les états toutes les 25 s
            except Exception:
                pass
        if not self.notifications_enabled() and self._current_page != "bots":
            return
        from core import vps as vps_core
        try:
            cfg = vps_core.load_config(self.ctx)
        except Exception:
            return
        if cfg is None or not vps_core.is_configured(cfg):
            return
        bot_ids = vps_core.hosted_bot_ids(self.ctx)
        if not bot_ids:
            return
        worker = FnWorker(vps_status_task, cfg, bot_ids)
        worker.done.connect(self._on_vps_status_poll_done)
        worker.failed.connect(self._on_vps_status_poll_failed)
        worker.finished.connect(self._on_vps_status_poll_finished)
        self.vps_status_worker = worker
        worker.start()

    def _on_vps_status_poll_finished(self) -> None:
        if self.vps_status_worker is not None and not self.vps_status_worker.isRunning():
            self.vps_status_worker = None

    def _on_vps_status_poll_done(self, result: Any) -> None:
        if self._closing:
            return
        data = result if isinstance(result, dict) else {}
        changed = False
        for bid, st in data.items():
            if not isinstance(st, dict):
                continue
            self.set_bot_remote_state(int(bid), st.get("state") or "unknown", st.get("message") or "",
                                      discord=st.get("discord") if isinstance(st.get("discord"), dict) else {},
                                      notify=False)
            changed = True
        if changed:
            self.refresh_status_pills()

    def _on_vps_status_poll_failed(self, _message: str) -> None:
        """VPS injoignable : l'état précédent est conservé et aucune alerte de bot n'est émise.

        La référence au worker est libérée par `_on_vps_status_poll_finished` (thread terminé).
        """

    # ---------------------------------------------------------- mises à jour
    def check_for_updates(self, manual: bool = False) -> bool:
        """Interroge GitHub Releases en arrière-plan (au lancement ou depuis Paramètres & sécurité)."""
        if self._closing:
            return False
        if self.update_worker is not None and self.update_worker.isRunning():
            if manual:
                self.toast("Vérification des mises à jour déjà en cours…", "info")
            return False
        self.update_state = {**self.update_state, "state": "checking", "error": "", "manual": bool(manual)}
        self._sync_update_ui()
        worker = FnWorker(updates.check_for_update, paths.APP_VERSION)
        worker.done.connect(lambda result, m=manual: self._on_update_check_done(result, m))
        worker.failed.connect(lambda message, m=manual: self._on_update_check_failed(message, m))
        worker.finished.connect(self._on_update_worker_finished)
        self.update_worker = worker
        worker.start()
        return True

    def _on_update_worker_finished(self) -> None:
        if self.update_worker is not None and not self.update_worker.isRunning():
            self.update_worker = None

    def _on_update_check_done(self, result: Any, manual: bool = False) -> None:
        if self._closing:
            return
        res = result if isinstance(result, dict) else {}
        available = bool(res.get("available"))
        version = str(res.get("version") or res.get("latest") or "").strip()
        current = str(res.get("current") or paths.APP_VERSION)
        self.update_state = {
            "state": "done",
            "available": available,
            "current": current,
            "latest": str(res.get("latest") or version),
            "version": version,
            "url": str(res.get("url") or updates.LATEST_RELEASE_PAGE_URL),
            "published_at": str(res.get("published_at") or ""),
            "notes": str(res.get("notes") or ""),
            "error": "",
            "checked_at": str(res.get("checked_at") or now_iso()),
            "manual": bool(manual),
        }
        self._sync_update_ui()
        if available:
            if manual or version not in self._update_announced:
                self._update_announced.add(version)
                body = f"NX-DisBuild {version} est disponible (version installée : {current})."
                self.toast(f"Mise à jour disponible : {body}", "info")
                self._windows_alert("Mise à jour disponible", f"{body} Ouvrez Paramètres & sécurité pour la télécharger.", "info")
        elif manual:
            self.toast(f"NX-DisBuild est à jour (version {current}).", "success")

    def _on_update_check_failed(self, message: Any, manual: bool = False) -> None:
        if self._closing:
            return
        text = str(message or "erreur inconnue").strip()
        self.update_state = {**self.update_state, "state": "error", "error": text,
                             "checked_at": now_iso(), "manual": bool(manual)}
        self._sync_update_ui()
        if manual:
            self.toast(f"Vérification des mises à jour impossible : {text[:180]}", "error")

    def _sync_update_ui(self) -> None:
        try:
            available = bool(self.update_state.get("available"))
            if available:
                version = str(self.update_state.get("version") or self.update_state.get("latest") or "").strip()
                # Texte court, version tronquée au-delà de 9 caractères : la pastille tient dans la
                # barre supérieure, même fenêtre étroite ; le numéro complet reste dans l'infobulle.
                short = version if len(version) <= 9 else version[:8] + "…"
                self.top_update_pill.set(f"Mise à jour {short}" if short else "Mise à jour", "warn", "download")
                if version:
                    self.top_update_pill.setToolTip(
                        f"NX-DisBuild {version} est publié sur GitHub. Cliquez pour l'ouvrir dans Paramètres & sécurité."
                    )
                else:
                    self.top_update_pill.setToolTip(
                        "Une nouvelle version de NX-DisBuild est publiée sur GitHub. "
                        "Cliquez pour l'ouvrir dans Paramètres & sécurité."
                    )
            self.top_update_pill.setVisible(available)
            self._update_topbar_for_width()
        except Exception:
            pass
        page = self.pages.get("settings")
        if page is not None and hasattr(page, "refresh_update_ui"):
            try:
                page.refresh_update_ui()  # type: ignore[attr-defined]
            except Exception:
                pass

    def open_release_page(self) -> None:
        """Ouvre la page GitHub Releases de la dernière version publiée."""
        open_url(str(self.update_state.get("url") or updates.LATEST_RELEASE_PAGE_URL))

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
        """Mémorise l'état d'un bot hébergé sur un VPS : service systemd et connexion Discord réelle.

        Une déconnexion ou une erreur (service ou Discord) déclenche une alerte, une seule fois par épisode.
        """
        bid = int(bot_id)
        discord_data = dict(discord) if isinstance(discord, dict) else {}
        prev_state = self.bot_remote.get(bid, (None, ""))[0]
        prev_discord = self.bot_remote_discord.get(bid) or {}
        self.bot_remote[bid] = (str(state or "unknown"), str(message or ""))
        self.bot_remote_discord[bid] = discord_data
        self._check_vps_bot_alert(bid, state, message, discord_data, prev_state, prev_discord)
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
        self._vps_bot_problems.pop(int(bot_id), None)
        self._vps_expected_stop.pop(int(bot_id), None)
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
    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        if self._update_autocheck_started:
            return
        self._update_autocheck_started = True
        # Fenêtre réellement affichée (jamais pendant l'autotest) : vérification des mises à jour au lancement.
        try:
            enabled = bool(self.ctx.settings.get("check_updates", True))
        except Exception:
            enabled = True
        if enabled:
            QTimer.singleShot(3000, lambda: self.check_for_updates(manual=False))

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
        """Fenêtre étroite (écran 1366 × 768 à 125 % ou 150 %) : la liste des serveurs se resserre.

        Quand la pastille de mise à jour est visible, la barre a besoin de plus de place : la
        liste des serveurs se resserre aussi tant que la fenêtre n'est pas assez large.
        """
        combo = getattr(self, "server_combo", None)
        if combo is None:
            return
        pill = getattr(self, "top_update_pill", None)
        update_visible = pill is not None and not pill.isHidden()
        narrow = self.width() < self._DESIGN_MIN_W or (update_visible and self.width() < self._DESIGN_MIN_W + 140)
        target = 150 if narrow else 240
        if update_visible and self.width() < self._DESIGN_MIN_W + 40:
            target = 110
        if update_visible and self.width() < self._DESIGN_MIN_W - 40:
            target = 90  # écran à fort grossissement : la fenêtre peut être plus étroite que 1160 px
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
        self._closing = True
        try:
            self._vps_sync_timer.stop()
            self._vps_status_timer.stop()
        except Exception:
            pass
        for attr in ("vps_activity_worker", "vps_status_worker", "update_worker"):
            worker = getattr(self, attr, None)
            if worker is None:
                continue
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
            setattr(self, attr, None)
        try:
            self.notifier.shutdown()
        except Exception:
            pass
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
