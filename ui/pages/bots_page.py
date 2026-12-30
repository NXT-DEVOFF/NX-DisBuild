"""Page Bots Discord : ajout, jeton sécurisé (coffre Windows), invitation, démarrage/arrêt et journaux.

Règles de sécurité : seuls des jetons de BOTS sont acceptés (jamais le jeton d'un compte Discord).
Un jeton n'est jamais affiché après saisie, jamais écrit dans la base SQLite ni dans les journaux :
il est stocké uniquement dans le coffre Windows (security.vault) sous la référence `bot_token_<id>`.
Chaque bot peut tourner sur ce PC (BotHost local) ou sur un VPS Linux (service systemd via SSH, core.vps).
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget,
)

from core import vps as vps_core
from core.context import BOT_TOKEN_PREFIX
from core.engine import engine_module
from core.utils import now_iso, open_url
from security.vault import VaultError
from ui.components import (
    AppDialog, Card, ElidedLabel, EmptyState, IconTile, PageHeader, Pill, ScrollArea, alert, btn, clear_layout, confirm,
    icon_button, label, muted, row, small,
)
from ui.icons import pixmap
from ui.theme import COLORS, font
from ui.workers import (
    FnWorker, fetch_guilds_task, validate_bot_token_task, vps_action_task, vps_install_task, vps_logs_task,
    vps_status_task, vps_test_task, vps_update_all_task,
)

DEV_PORTAL_URL = "https://discord.com/developers/applications"
_LEVEL_LABELS = {"info": "INFO", "warn": "AVERT.", "warning": "AVERT.", "error": "ERREUR", "success": "OK", "ok": "OK"}

# Pastilles de la liste pour les bots hébergés sur un VPS (état du service systemd).
_VPS_PILL: dict[str, tuple[str, str]] = {
    "running": ("VPS actif", "ok"),
    "starting": ("VPS démarrage…", "accent"),
    "error": ("VPS erreur", "err"),
    "stopped": ("VPS arrêté", "muted"),
    "not_installed": ("À installer", "warn"),
    "unknown": ("VPS injoignable", "warn"),
}
_VPS_TEXT: dict[str, str] = {
    "running": "actif sur le VPS", "starting": "démarrage sur le VPS", "error": "erreur sur le VPS",
    "stopped": "arrêté sur le VPS", "not_installed": "non installé sur le VPS", "unknown": "état inconnu",
}
# Complément : état réel de la connexion Discord du bot hébergé sur le VPS (fichier status.json du bot).
_VPS_SERVICE_PILL: dict[str, tuple[str, str]] = {
    "running": ("Service : actif", "ok"),
    "starting": ("Service : démarrage…", "accent"),
    "error": ("Service : erreur", "err"),
    "stopped": ("Service : arrêté", "muted"),
}
_VPS_DISCORD_PILL: dict[str, tuple[str, str]] = {
    "connected": ("Discord : connecté", "ok"),
    "connecting": ("Discord : connexion…", "accent"),
    "reconnecting": ("Discord : reconnexion…", "warn"),
    "disconnected": ("Discord : déconnecté", "muted"),
    "error": ("Discord : erreur", "err"),
    "unknown": ("Discord : état inconnu", "warn"),
}
_VPS_DISCORD_TEXT: dict[str, str] = {
    "connected": "Connecté à Discord.",
    "connecting": "Connexion à Discord en cours…",
    "reconnecting": "Déconnexion de Discord : tentative de reconnexion…",
    "disconnected": "Non connecté à Discord.",
    "error": "Erreur de connexion à Discord.",
    "unknown": "État de connexion Discord inconnu.",
}
# États VPS pour lesquels le bot est considéré comme installé sur le VPS.
_VPS_INSTALLED_STATES = ("running", "starting", "stopped", "error")
# Travailleurs VPS en cours : référencés jusqu'à leur fin pour ne jamais détruire un QThread actif.
_ACTIVE_WORKERS: set[Any] = set()


# ---------------------------------------------------------------------------
# Dialogues de saisie du jeton (champ masqué, effacé après usage)
# ---------------------------------------------------------------------------
class AddBotDialog(AppDialog):
    """Ajout d'un bot : nom + jeton masqué."""

    def __init__(self, parent: QWidget | None):
        super().__init__(parent, "Ajouter un bot Discord", icon_name="bot", width=530)
        self.bot_name = ""
        self.token = ""
        self.add_text(
            "Donnez un nom à ce bot, puis collez le jeton du bot copié depuis le portail développeur Discord. "
            "N'utilisez jamais le jeton de votre compte personnel Discord : NX-DisBuild ne demande jamais de mot de passe.",
            muted_style=True,
        )
        self.body.addWidget(label("Nom du bot", size=12.5, weight=600, color=COLORS["text2"]))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Ex. Bot principal du serveur")
        self.name_edit.setMinimumHeight(36)
        self.name_edit.setMaxLength(60)
        self.body.addWidget(self.name_edit)

        self.body.addWidget(label("Jeton du bot", size=12.5, weight=600, color=COLORS["text2"]))
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("Collez le jeton copié depuis le portail développeur Discord")
        self.token_edit.setMinimumHeight(36)
        self.body.addWidget(self.token_edit)

        note = small(
            "Le jeton reste masqué pendant la saisie. Il est vérifié auprès de Discord, puis stocké uniquement dans "
            "le coffre sécurisé Windows (Gestionnaire d'identification). Il n'est jamais affiché, ni écrit dans la base "
            "de données ou les journaux."
        )
        self.body.addWidget(note)

        self.add_footer("Annuler", "ghost", close_after=False, on_click=self.reject)
        self.add_footer("Vérifier et ajouter", "primary", icon_name="check", default=True, on_click=self._collect, close_after=False)
        self.finish()
        self.name_edit.setFocus()

    def _collect(self) -> None:
        name = self.name_edit.text().strip()
        token = self.token_edit.text().strip()
        if not name:
            alert(self, "Nom manquant", "Donnez un nom à ce bot pour le retrouver dans la liste.", kind="warning")
            self.name_edit.setFocus()
            return
        if not token:
            alert(self, "Jeton manquant", "Collez le jeton du bot copié depuis le portail développeur Discord.", kind="warning")
            self.token_edit.setFocus()
            return
        self.bot_name = name[:60]
        self.token = token
        self.token_edit.clear()
        self.name_edit.clear()
        self.accept()


class TokenReplaceDialog(AppDialog):
    """Remplacement du jeton d'un bot (champ masqué)."""

    def __init__(self, parent: QWidget | None, bot_name: str):
        super().__init__(parent, "Remplacer le jeton du bot", icon_name="key", width=500)
        self.token = ""
        self.add_text(
            f"Collez le nouveau jeton du bot « {bot_name} ». Le jeton actuel n'est jamais réaffiché.",
            muted_style=True,
        )
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("Nouveau jeton du bot")
        self.token_edit.setMinimumHeight(36)
        self.body.addWidget(self.token_edit)
        self.body.addWidget(small(
            "Le nouveau jeton est vérifié auprès de Discord avant d'être enregistré dans le coffre Windows. "
            "L'ancien jeton est remplacé."
        ))
        self.add_footer("Annuler", "ghost", close_after=False, on_click=self.reject)
        self.add_footer("Vérifier et remplacer", "primary", icon_name="check", default=True, on_click=self._collect, close_after=False)
        self.finish()
        self.token_edit.setFocus()

    def _collect(self) -> None:
        token = self.token_edit.text().strip()
        if not token:
            alert(self, "Jeton manquant", "Collez le nouveau jeton du bot.", kind="warning")
            self.token_edit.setFocus()
            return
        self.token = token
        self.token_edit.clear()
        self.accept()


# ---------------------------------------------------------------------------
# Configuration du VPS (accès SSH)
# ---------------------------------------------------------------------------
class VpsConfigDialog(AppDialog):
    """Configuration de l'accès SSH au VPS : hôte, port, utilisateur, mot de passe ou clé privée."""

    def __init__(self, parent: QWidget | None, ctx: Any, cfg: vps_core.VpsConfig, run_worker: Any):
        super().__init__(parent, "Configurer le VPS", icon_name="server", width=540)
        self.ctx = ctx
        self.cfg = cfg
        self._run_worker = run_worker
        self._closed = False
        self._testing = False
        self.saved = False
        self.root.setSpacing(10)
        self.body.setSpacing(8)
        self.add_text(
            "Accès SSH du VPS (Linux avec systemd : Ubuntu, Debian, Fedora…). Le bot y tourne même quand ce PC est éteint.",
            muted_style=True,
        )
        self.body.addWidget(label("Adresse du VPS (IP ou nom de domaine)", size=12.5, weight=600, color=COLORS["text2"], wrap=False))
        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("203.0.113.10 ou vps.exemple.com")
        self.host_edit.setMinimumHeight(36)
        self.host_edit.setText(cfg.host or "")
        self.body.addWidget(self.host_edit)

        line = QHBoxLayout()
        line.setSpacing(10)
        col_port = QVBoxLayout()
        col_port.setSpacing(4)
        col_port.addWidget(label("Port SSH", size=12.5, weight=600, color=COLORS["text2"], wrap=False))
        self.port_edit = QLineEdit()
        self.port_edit.setPlaceholderText("22")
        self.port_edit.setMaxLength(5)
        self.port_edit.setMinimumHeight(36)
        self.port_edit.setFixedWidth(96)
        self.port_edit.setText(str(cfg.port or 22))
        col_port.addWidget(self.port_edit)
        col_user = QVBoxLayout()
        col_user.setSpacing(4)
        col_user.addWidget(label("Utilisateur SSH", size=12.5, weight=600, color=COLORS["text2"], wrap=False))
        self.user_edit = QLineEdit()
        self.user_edit.setPlaceholderText("root")
        self.user_edit.setMinimumHeight(36)
        self.user_edit.setText(cfg.user or "root")
        col_user.addWidget(self.user_edit)
        line.addLayout(col_port, 0)
        line.addLayout(col_user, 1)
        self.body.addLayout(line)

        auth_row = QHBoxLayout()
        auth_row.setSpacing(4)
        auth_row.addWidget(label("Connexion SSH :", size=12.5, weight=600, color=COLORS["text2"], wrap=False))
        self.auth_group = QButtonGroup(self)
        self.auth_group.setExclusive(True)
        self.auth_pwd_btn = btn("Mot de passe", "lock", "seg", checkable=True)
        self.auth_key_btn = btn("Clé SSH", "key", "seg", checkable=True)
        for b in (self.auth_pwd_btn, self.auth_key_btn):
            b.setFixedHeight(32)
            self.auth_group.addButton(b)
            b.clicked.connect(self._auth_changed)
            auth_row.addWidget(b)
        auth_row.addStretch(1)
        self.body.addLayout(auth_row)

        # --- Mot de passe
        self.pwd_box = QWidget()
        pv = QVBoxLayout(self.pwd_box)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        self.pwd_edit = QLineEdit()
        self.pwd_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pwd_edit.setMinimumHeight(36)
        self.pwd_edit.setPlaceholderText(
            "Mot de passe enregistré — laissez vide pour le conserver" if cfg.password else "Mot de passe du compte SSH du VPS"
        )
        pv.addWidget(self.pwd_edit)
        self.body.addWidget(self.pwd_box)

        # --- Clé privée
        self.key_box = QWidget()
        kv = QVBoxLayout(self.key_box)
        kv.setContentsMargins(0, 0, 0, 0)
        kv.setSpacing(8)
        krow = QHBoxLayout()
        krow.setSpacing(8)
        self.key_edit = QLineEdit()
        self.key_edit.setPlaceholderText("Fichier de clé privée SSH (ex. C:\\Users\\vous\\.ssh\\id_ed25519)")
        self.key_edit.setMinimumHeight(36)
        self.key_edit.setText(cfg.key_path or "")
        krow.addWidget(self.key_edit, 1)
        krow.addWidget(btn("Parcourir…", "folder", "soft", on_click=self._browse))
        kv.addLayout(krow)
        self.pp_edit = QLineEdit()
        self.pp_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pp_edit.setMinimumHeight(36)
        self.pp_edit.setPlaceholderText(
            "Phrase secrète enregistrée — laissez vide pour la conserver" if cfg.passphrase else "Phrase secrète de la clé (laisser vide si aucune)"
        )
        kv.addWidget(self.pp_edit)
        self.body.addWidget(self.key_box)
        self.body.addWidget(small(
            "Le mot de passe et la phrase secrète sont conservés uniquement dans le coffre Windows. "
            "Avec une clé SSH, la clé publique doit être autorisée sur le VPS (fichier ~/.ssh/authorized_keys)."
        ))

        # --- Test de connexion
        trow = QHBoxLayout()
        trow.setSpacing(8)
        self.test_btn = btn("Tester la connexion", "bolt", "soft", on_click=self._test)
        trow.addWidget(self.test_btn)
        trow.addStretch(1)
        self.body.addLayout(trow)
        # Résultat du test : zone de texte compacte et défilante (les avertissements peuvent être longs).
        self.test_lbl = QPlainTextEdit()
        self.test_lbl.setReadOnly(True)
        self.test_lbl.setFixedHeight(68)
        self.test_lbl.setFont(font(11.5, 400, mono=True))
        self._set_test_result("", COLORS["text2"])
        self.test_lbl.setVisible(False)
        self.body.addWidget(self.test_lbl)

        self.add_footer("Annuler", "ghost", close_after=False, on_click=self.reject)
        self.add_footer("Enregistrer", "primary", icon_name="check", default=True, on_click=self._save, close_after=False)
        self.finish()
        (self.auth_key_btn if cfg.auth == "key" else self.auth_pwd_btn).setChecked(True)
        self._auth_changed()
        self.host_edit.setFocus()

    def done(self, result: int) -> None:
        self._closed = True
        super().done(result)

    def _auth_changed(self, *_args: Any) -> None:
        is_key = self.auth_key_btn.isChecked()
        self.pwd_box.setVisible(not is_key)
        self.key_box.setVisible(is_key)
        if self.isVisible():
            self.adjustSize()

    def _browse(self) -> None:
        current = self.key_edit.text().strip()
        start_dir = str(Path(current).expanduser().parent) if current else str(Path.home() / ".ssh")
        path, _ = QFileDialog.getOpenFileName(self, "Choisir la clé privée SSH", start_dir, "Tous les fichiers (*)")
        if path:
            self.key_edit.setText(os.path.normpath(path))

    def _collect(self) -> vps_core.VpsConfig | None:
        host = self.host_edit.text().strip()
        host = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", host).strip("/ ")
        if not host:
            alert(self, "Adresse manquante", "Indiquez l'adresse IP ou le nom de domaine de votre VPS.", kind="warning")
            self.host_edit.setFocus()
            return None
        if any(c.isspace() for c in host) or "@" in host or "/" in host:
            alert(self, "Adresse invalide", "Indiquez seulement l'adresse IP ou le nom de domaine du VPS (par exemple 203.0.113.10 ou vps.exemple.com).", kind="warning")
            self.host_edit.setFocus()
            return None
        port_txt = self.port_edit.text().strip() or "22"
        if not port_txt.isdigit() or not 1 <= int(port_txt) <= 65535:
            alert(self, "Port invalide", "Le port SSH doit être un nombre entre 1 et 65535 (22 par défaut).", kind="warning")
            self.port_edit.setFocus()
            return None
        user = self.user_edit.text().strip()
        if not user:
            alert(self, "Utilisateur manquant", "Indiquez le nom du compte SSH du VPS (souvent « root »).", kind="warning")
            self.user_edit.setFocus()
            return None
        if any(c.isspace() for c in user) or any(c in user for c in "'\"\\;|&$`"):
            alert(self, "Utilisateur invalide", "Le nom d'utilisateur SSH ne doit contenir que des lettres, chiffres, points, tirets ou tirets bas.", kind="warning")
            self.user_edit.setFocus()
            return None
        if self.auth_key_btn.isChecked():
            key_path = os.path.expanduser(self.key_edit.text().strip())
            if not key_path:
                alert(self, "Clé SSH manquante", "Choisissez le fichier de votre clé privée SSH.", kind="warning")
                self.key_edit.setFocus()
                return None
            if not Path(key_path).is_file():
                alert(self, "Clé SSH introuvable", f"Le fichier de clé privée est introuvable :\n{key_path}", kind="warning")
                self.key_edit.setFocus()
                return None
            passphrase = self.pp_edit.text().strip()
            if not passphrase and key_path == self.cfg.key_path:
                passphrase = self.cfg.passphrase
            return vps_core.VpsConfig(host=host, port=int(port_txt), user=user, auth="key", key_path=key_path, passphrase=passphrase)
        password = self.pwd_edit.text().strip() or self.cfg.password
        if not password:
            alert(self, "Mot de passe manquant", "Saisissez le mot de passe du compte SSH du VPS.", kind="warning")
            self.pwd_edit.setFocus()
            return None
        return vps_core.VpsConfig(
            host=host, port=int(port_txt), user=user, auth="password", password=password,
            key_path=self.key_edit.text().strip() or self.cfg.key_path,
        )

    def _set_test_result(self, text: str, color: str) -> None:
        self.test_lbl.setStyleSheet(
            "QPlainTextEdit { background: #0D1116; border: 1px solid #191E27; border-radius: 8px; padding: 6px; color: "
            + color + "; font-size: 11.5px; }"
        )
        self.test_lbl.setPlainText(text)

    def _test(self) -> None:
        if self._testing:
            return
        cfg = self._collect()
        if cfg is None:
            return
        self._testing = True
        self.test_btn.setEnabled(False)
        self.test_btn.setText("Test en cours…")
        self._set_test_result(f"Connexion à {cfg.label}…", COLORS["text2"])
        self.test_lbl.setVisible(True)
        if self.isVisible():
            self.adjustSize()

        def _done(res: Any) -> None:
            self._testing = False
            if self._closed:
                return
            self.test_btn.setEnabled(True)
            self.test_btn.setText("Tester la connexion")
            data = res if isinstance(res, dict) else {}
            warnings = [str(w) for w in (data.get("warnings") or [])]
            summary = str(data.get("summary") or "Connexion réussie.")
            self._set_test_result(summary + ("\n• " + "\n• ".join(warnings) if warnings else ""),
                                  COLORS["amber"] if warnings else COLORS["green"])
            self.test_lbl.verticalScrollBar().setValue(0)

        def _failed(msg: str) -> None:
            self._testing = False
            if self._closed:
                return
            self.test_btn.setEnabled(True)
            self.test_btn.setText("Tester la connexion")
            self._set_test_result(str(msg or "Connexion impossible."), COLORS["red"])
            self.test_lbl.verticalScrollBar().setValue(0)

        self._run_worker(vps_test_task, (cfg,), _done, _failed)

    def _save(self) -> None:
        cfg = self._collect()
        if cfg is None:
            return
        try:
            vps_core.save_config(self.ctx, cfg)
        except VaultError as exc:
            alert(self, "Coffre Windows indisponible", "Le mot de passe n'a pas pu être enregistré dans le coffre Windows.", kind="error", details=str(exc))
            return
        except Exception as exc:
            alert(self, "Enregistrement impossible", "La configuration du VPS n'a pas pu être enregistrée.", kind="error", details=str(exc))
            return
        self.cfg = cfg
        self.pwd_edit.clear()
        self.pp_edit.clear()
        self.saved = True
        self.accept()


# ---------------------------------------------------------------------------
# Carte de bot dans la liste de gauche
# ---------------------------------------------------------------------------
class _BotCard(QFrame):
    clicked = Signal(int)

    def __init__(self, bot_id: int, name: str, subtitle: str, pill_text: str, pill_kind: str, selected: bool,
                 parent: QWidget | None = None, update_available: bool = False):
        super().__init__(parent)
        self._bot_id = bot_id
        self.setObjectName("botCard")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        bg = "#171C24" if selected else "#12161C"
        border = "#6D7CFF" if selected else "#212733"
        hover = "#8792FF" if selected else "#3A465C"
        self.setStyleSheet(
            f"QFrame#botCard {{ background: {bg}; border: 1px solid {border}; border-radius: 11px; }}"
            f"QFrame#botCard:hover {{ border-color: {hover}; }}"
            "QFrame#botCard QLabel { background: transparent; border: none; }"
        )
        self.setMinimumHeight(64)
        self.setToolTip(f"Afficher le détail de « {name} »")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(11, 10, 11, 10)
        lay.setSpacing(10)
        lay.addWidget(IconTile("bot", COLORS["accent"] if selected else COLORS["text2"], 36, 18), 0, Qt.AlignmentFlag.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(1)
        # Nom et sous-titre tronqués avec « … » selon la place laissée par la pastille d'état.
        col.addWidget(ElidedLabel(name, size=13, weight=700))
        col.addWidget(ElidedLabel(subtitle, name="small"))
        if update_available:
            upd_pill = Pill("Mise à jour dispo", "warn", None)
            upd_pill.setToolTip("Mise à jour du bot disponible : ouvrez la fiche du bot pour l'envoyer sur le VPS")
            upd_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            col.addWidget(upd_pill, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addLayout(col, 1)
        pill = Pill(pill_text, pill_kind, None)
        pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(pill, 0, Qt.AlignmentFlag.AlignTop)

    def mouseReleaseEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self._bot_id)
            event.accept()
            return
        super().mouseReleaseEvent(event)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------
class BotsPage(QWidget):
    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self._workers: list[FnWorker] = []
        self._selected_id: int | None = None
        self._refreshing = False
        self._busy = False
        self._log_edit: QPlainTextEdit | None = None
        self._log_bot_id: int | None = None
        self._log_count_lbl: QLabel | None = None
        self._d_state: dict[str, Any] | None = None
        self._vps_busy: dict[int, str] = {}
        self._vps_bulk_busy = False
        self._vps_status_worker: FnWorker | None = None
        self._vps_status_at = 0.0
        self._closing = False
        # Rafraîchit l'état des services VPS toutes les 25 s tant que la page est visible.
        self._vps_timer = QTimer(self)
        self._vps_timer.setInterval(25000)
        self._vps_timer.timeout.connect(self._vps_tick)
        self._vps_timer.start()

        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(22, 16, 22, 16)
        self.root.setSpacing(14)

        self.header = PageHeader(
            "Bots Discord",
            "Ajoutez des bots officiels pour animer, modérer et gérer les tickets de vos serveurs Discord.",
        )
        self.header.add_action(btn(
            "Portail développeur", "external", "ghost",
            tooltip="Ouvrir le portail développeur Discord dans le navigateur",
            on_click=lambda: open_url(DEV_PORTAL_URL),
        ))
        self.update_all_btn = btn(
            "Tout mettre à jour sur le VPS", "upload", "soft",
            tooltip="Mettre à jour sur le VPS tous les bots dont le code ou la configuration a changé",
            on_click=self._vps_update_all,
        )
        self.update_all_btn.hide()
        self.header.add_action(self.update_all_btn)
        self.add_btn = btn("Ajouter un bot", "plus", "primary", on_click=self._add_bot)
        self.header.add_action(self.add_btn)
        self.root.addWidget(self.header)

        self.root.addWidget(self._build_banner())

        content = QWidget()
        content_lay = QHBoxLayout(content)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(14)
        self.content_w = content
        left = QWidget()
        left.setFixedWidth(338)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)
        self.count_pill = Pill("0 bot", "muted")
        ll.addWidget(row(label("MES BOTS", name="section"), None, self.count_pill, spacing=6))
        self.list_scroll = ScrollArea(spacing=8, margins=(0, 0, 4, 0))
        ll.addWidget(self.list_scroll, 1)
        content_lay.addWidget(left)

        self.detail_scroll = ScrollArea(spacing=12, margins=(0, 0, 6, 0))
        content_lay.addWidget(self.detail_scroll, 1)
        self.root.addWidget(content, 1)

        # État vide unique, affiché à la place des deux colonnes quand aucun bot n'existe.
        self.empty_wrap = QWidget()
        ew = QVBoxLayout(self.empty_wrap)
        ew.setContentsMargins(0, 0, 0, 0)
        ew.addStretch(1)
        ew.addWidget(EmptyState(
            "bot", "Aucun bot enregistré",
            "Ajoutez le jeton d'un bot officiel créé sur le portail développeur Discord : invitez-le sur votre "
            "serveur, démarrez-le et suivez son activité ici.",
            btn("Ajouter un bot", "plus", "primary", on_click=self._add_bot),
        ))
        ew.addStretch(1)
        self.empty_wrap.hide()
        self.root.addWidget(self.empty_wrap, 1)

        self.refresh()

    # ------------------------------------------------------------------ UI fixes
    def _build_banner(self) -> QFrame:
        banner = QFrame()
        banner.setObjectName("bannerInfo")
        lay = QHBoxLayout(banner)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(pixmap("info", "#A9B3FF", 16))
        ic.setFixedSize(18, 18)
        ic.setAlignment(Qt.AlignmentFlag.AlignTop)
        lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        txt = label(
            "NX-DisBuild pilote uniquement des bots officiels via l'API Discord. Créez une application et un bot sur "
            "le portail développeur Discord, activez les intents privilégiés « Server Members Intent » et "
            "« Message Content Intent » (bienvenue et modération), copiez le jeton du bot (Bot → Reset Token), "
            "puis invitez le bot sur votre serveur. N'utilisez jamais le jeton de votre compte personnel.",
            size=12.5, color="#C3CAFF", wrap=True,
        )
        lay.addWidget(txt, 1)
        return banner

    # -------------------------------------------------------------- état / jeton
    @staticmethod
    def _token_ref(bot: dict[str, Any]) -> str:
        return bot.get("token_ref") or f"{BOT_TOKEN_PREFIX}{bot['id']}"

    def _has_token(self, bot: dict[str, Any]) -> bool:
        try:
            return bool(self.ctx.vault.has_secret(self._token_ref(bot)))
        except Exception:
            return False

    def _state_info(self, bot: dict[str, Any], has_token: bool | None = None, vps_ready: bool | None = None) -> tuple[str, str]:
        if has_token is None:
            has_token = self._has_token(bot)
        if vps_core.bot_host_mode(bot) == "vps":
            if not has_token:
                return "Jeton manquant", "warn"
            if vps_ready is None:
                vps_ready = vps_core.is_configured(vps_core.load_config(self.ctx))
            if not vps_ready:
                return "VPS à configurer", "warn"
            return self._vps_pill_info(bot["id"])
        if bot["id"] in self.main.bot_hosts:
            try:
                state, _msg = self.main.bot_state(bot["id"])
            except Exception:
                state = "stopped"
            if state == "running":
                return "Actif", "ok"
            if state == "starting":
                return "Démarrage…", "accent"
            if state == "reconnecting":
                return "Reconnexion…", "accent"
            if state == "error":
                return "Erreur", "err"
            return ("Arrêté", "muted") if has_token else ("Jeton manquant", "warn")
        if not has_token:
            return "Jeton manquant", "warn"
        return "Arrêté", "muted"

    def _vps_discord(self, bot_id: int) -> dict[str, Any]:
        data = self.main.bot_remote_discord.get(bot_id)
        return data if isinstance(data, dict) else {}

    def _vps_pill_info(self, bot_id: int) -> tuple[str, str]:
        """Pastille de la liste : état réel de connexion Discord, avec repli sur l'état systemd."""
        state = (self.main.bot_remote.get(bot_id) or ("", ""))[0]
        if state in ("not_installed", "unknown", ""):
            return _VPS_PILL.get(state, ("VPS", "muted"))
        dstate = str(self._vps_discord(bot_id).get("state") or "")
        if dstate == "connected":
            return "VPS connecté", "ok"
        if dstate == "connecting":
            return "VPS connexion…", "accent"
        if dstate == "reconnecting":
            return "VPS reconnexion…", "warn"
        if dstate == "error":
            return "VPS erreur Discord", "err"
        if dstate == "disconnected":
            if state == "stopped":
                return _VPS_PILL["stopped"]
            if state == "error":
                return _VPS_PILL["error"]
            return "VPS déconnecté", "warn"
        if dstate == "unknown" and state == "running":
            return "VPS actif · Discord ?", "warn"
        return _VPS_PILL.get(state, ("VPS", "muted"))

    def _vps_update_needed(self, bot: dict[str, Any] | None) -> bool:
        """Vrai quand le code du bot installé sur le VPS ne correspond plus à cette version de NX-DisBuild."""
        if not bot or vps_core.bot_host_mode(bot) != "vps":
            return False
        try:
            return vps_core.code_update_available(bot)
        except Exception:
            return False

    def _vps_config_stale(self, bot: dict[str, Any]) -> bool:
        """Vrai quand la configuration du serveur ou le jeton a changé depuis la dernière installation."""
        meta = vps_core.bot_meta(bot)
        try:
            return bool(meta.get("vps_config_hash")) and meta.get("vps_config_hash") != vps_core.current_fingerprint(self.ctx, bot)
        except Exception:
            return False

    def _vps_outdated_bots(self) -> list[dict[str, Any]]:
        """Bots hébergés sur le VPS dont le code ou la configuration installé sur le VPS n'est plus à jour."""
        out: list[dict[str, Any]] = []
        for bot in self.ctx.db.list_bots():
            if vps_core.bot_host_mode(bot) != "vps" or not self._has_token(bot):
                continue
            meta = vps_core.bot_meta(bot)
            if not (meta.get("vps_installed_at") or meta.get("vps_code_hash")):
                continue
            if (self.main.bot_remote.get(bot["id"]) or ("", ""))[0] == "not_installed":
                continue
            if self._vps_update_needed(bot) or self._vps_config_stale(bot):
                out.append(bot)
        return out

    def _refresh_update_all_btn(self) -> None:
        """Affiche « Tout mettre à jour sur le VPS » quand au moins un bot hébergé sur le VPS a une mise à jour."""
        button = self.update_all_btn
        outdated = self._vps_outdated_bots()
        if outdated:
            names = ", ".join(str(b.get("name") or "") for b in outdated[:4])
            if len(outdated) > 4:
                names += ", …"
            button.setToolTip(
                f"Mettre à jour {len(outdated)} bot{'s' if len(outdated) > 1 else ''} sur le VPS "
                f"(code du bot ou configuration) : {names}"
            )
        else:
            button.setToolTip("Tous les bots hébergés sur le VPS sont à jour")
        try:
            vps_ready = vps_core.is_configured(vps_core.load_config(self.ctx))
        except Exception:
            vps_ready = False
        button.setVisible(bool(outdated) and vps_ready)
        button.setEnabled(bool(outdated) and vps_ready and not self._vps_bulk_busy and not any(self._vps_busy.values()))

    def _subtitle(self, bot: dict[str, Any]) -> str:
        if bot.get("username"):
            return f"@{bot['username']}"
        return "Jeton non configuré"

    # ------------------------------------------------------------------ workers
    def _run_worker(self, fn: Any, args: tuple[Any, ...], on_done: Any, on_failed: Any, *, on_progress: Any = None,
                    pass_progress: bool = False) -> FnWorker:
        w = FnWorker(fn, *args, pass_progress=pass_progress)
        self._workers.append(w)
        _ACTIVE_WORKERS.add(w)
        w.done.connect(on_done)
        w.failed.connect(on_failed)
        if on_progress is not None:
            w.progress.connect(on_progress)
        w.finished.connect(lambda wk=w: self._drop_worker(wk))
        w.start()
        return w

    def _drop_worker(self, w: FnWorker) -> None:
        if w in self._workers:
            self._workers.remove(w)
        _ACTIVE_WORKERS.discard(w)
        w.deleteLater()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.add_btn.setEnabled(not busy)

    def _fail(self, title: str, message: str) -> None:
        alert(self, title, "L'opération a échoué.", kind="error", details=message)

    # ------------------------------------------------------------------ refresh
    def on_show(self, **kwargs: Any) -> None:
        self.refresh()

    def on_topic(self, topic: str) -> None:
        if self._refreshing:
            return
        if topic in ("vault", "nvidia"):
            try:
                self._rebuild_list()
            except Exception:
                pass

    def on_close(self) -> None:
        self._closing = True
        try:
            self._vps_timer.stop()
        except Exception:
            pass
        for w in list(self._workers):
            try:
                w.cancel()
            except Exception:
                pass
        # Laisse aux opérations VPS le temps de s'interrompre (l'annulation est vérifiée en continu).
        deadline = time.time() + 4.0
        for w in list(self._workers):
            try:
                if w.isRunning() and time.time() < deadline:
                    w.wait(max(50, int((deadline - time.time()) * 1000)))
            except Exception:
                pass

    def _vps_tick(self) -> None:
        if self._closing or not self.isVisible():
            return
        try:
            if self.window().isMinimized():
                return
        except Exception:
            pass
        self._auto_check_vps(force=True)

    def refresh(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            bots = self.ctx.db.list_bots()
            ids = [b["id"] for b in bots]
            if self._selected_id not in ids:
                self._selected_id = ids[0] if ids else None
            has_bots = bool(bots)
            self.empty_wrap.setVisible(not has_bots)
            self.content_w.setVisible(has_bots)
            if has_bots:
                self._rebuild_list()
                self._rebuild_detail()
                self._auto_check_vps()
            else:
                self.list_scroll.clear()
                self.detail_scroll.clear()
                self._d_state = None
                self._log_edit = None
                self._log_bot_id = None
                self._log_count_lbl = None
                self.count_pill.set("0 bot", "muted", None)
                self._refresh_update_all_btn()
        finally:
            self._refreshing = False

    def _rebuild_list(self) -> None:
        self.list_scroll.clear()
        bots = self.ctx.db.list_bots()
        self.count_pill.set(f"{len(bots)} bot{'s' if len(bots) > 1 else ''}", "muted", None)
        vps_ready = vps_core.is_configured(vps_core.load_config(self.ctx))
        for bot in bots:
            has_token = self._has_token(bot)
            st_label, st_kind = self._state_info(bot, has_token, vps_ready)
            card = _BotCard(bot["id"], bot["name"], self._subtitle(bot), st_label, st_kind, bot["id"] == self._selected_id,
                            update_available=self._vps_update_needed(bot))
            card.clicked.connect(self._select)
            self.list_scroll.add(card)
        self.list_scroll.add(None)
        self._refresh_update_all_btn()

    def _select(self, bot_id: int) -> None:
        if bot_id == self._selected_id:
            return
        self._selected_id = bot_id
        self._rebuild_list()
        self._rebuild_detail()
        self._auto_check_vps()

    # ------------------------------------------------------------------- détail
    def _rebuild_detail(self) -> None:
        self._log_edit = None
        self._log_bot_id = None
        self._log_count_lbl = None
        self._d_state = None
        self.detail_scroll.clear()
        bot = self.ctx.db.get_bot(self._selected_id) if self._selected_id is not None else None
        if bot is None:
            # Cas transitoire : des bots existent mais aucun n'est sélectionné (la liste reste visible).
            self.detail_scroll.add(None)
            self.detail_scroll.add(EmptyState(
                "bot", "Aucun bot sélectionné",
                "Sélectionnez un bot dans la liste pour voir son jeton, son lien d'invitation, son état et son journal.",
            ))
            self.detail_scroll.add(None)
            return

        self._d_state = {}
        self.detail_scroll.add(self._card_identity(bot))
        self.detail_scroll.add(self._card_invite(bot))
        self.detail_scroll.add(self._card_token(bot))
        self.detail_scroll.add(self._card_exec(bot))
        self.detail_scroll.add(self._card_guilds(bot))
        self.detail_scroll.add(self._card_logs(bot))
        self._update_detail_state(bot)

    def _card_identity(self, bot: dict[str, Any]) -> QFrame:
        card = Card(padding=18, spacing=10)
        top = QHBoxLayout()
        top.setSpacing(14)
        top.addWidget(IconTile("bot", COLORS["accent"], 48, 24), 0, Qt.AlignmentFlag.AlignTop)
        info = QVBoxLayout()
        info.setSpacing(2)
        name_lbl = ElidedLabel(bot["name"], name="h2")
        info.addWidget(name_lbl)
        sub_parts: list[Any] = []
        if bot.get("username"):
            sub_parts.append(label(f"@{bot['username']}", size=12.5, weight=500, color=COLORS["text2"], wrap=False))
        app_id = bot.get("application_id") or "—"
        sub_parts.append(label(f"ID d'application : {app_id}", size=12, weight=500, color=COLORS["text3"], wrap=False, mono=True))
        info.addWidget(row(*sub_parts, spacing=10))
        top.addLayout(info, 1)
        pill = Pill("Arrêté", "muted", "bot")
        self._d_state["pill"] = pill  # type: ignore[index]
        top.addWidget(pill, 0, Qt.AlignmentFlag.AlignTop)
        card.lay.addLayout(top)
        msg = small("")
        self._d_state["msg"] = msg  # type: ignore[index]
        card.lay.addWidget(msg)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        foot.addWidget(btn(
            "Copier l'ID d'application", "copy", "ghost", size="sm",
            tooltip="Copier l'identifiant de l'application Discord",
            on_click=lambda: self._copy_id(bot),
        ))
        foot.addStretch(1)
        foot.addWidget(btn("Supprimer le bot", "trash", "danger", size="sm", on_click=lambda: self._delete_bot(bot)))
        card.lay.addLayout(foot)
        return card

    def _card_invite(self, bot: dict[str, Any]) -> QFrame:
        card = Card(padding=18, spacing=10)
        card.add_title("1. Inviter le bot sur votre serveur", "link")
        card.add(muted(
            "Invitez le bot sur le serveur Discord à configurer. Vous devez disposer de la permission « Gérer le serveur » "
            "sur ce serveur. Le bot reçoit les permissions recommandées pour déployer les plans, gérer les tickets et la modération."
        ))
        url = ""
        if bot.get("application_id"):
            try:
                rest = engine_module("rest")
                admin = bool(self.ctx.settings.get("invite_admin", True))
                url = rest.build_invite_url(str(bot["application_id"]), administrator=admin)
            except Exception:
                url = ""
        if url:
            edit = QLineEdit(url)
            edit.setReadOnly(True)
            edit.setMinimumHeight(36)
            edit.setCursorPosition(0)
            edit.setToolTip(url)
            line = QHBoxLayout()
            line.setSpacing(8)
            line.addWidget(edit, 1)
            line.addWidget(btn("Copier", "copy", "soft", size="sm", on_click=lambda: self._copy_text(url, "Lien d'invitation copié dans le presse-papiers.")))
            line.addWidget(btn("Ouvrir", "external", "ghost", size="sm", on_click=lambda: open_url(url)))
            card.lay.addLayout(line)
            card.add(small("Le mode d'invitation (administrateur ou permissions recommandées) se règle dans Paramètres → Général."))
        else:
            card.add(muted(
                "Renseignez d'abord un jeton de bot valide : l'identifiant d'application est récupéré automatiquement "
                "auprès de Discord et le lien d'invitation est généré."
            ))
        return card

    def _card_token(self, bot: dict[str, Any]) -> QFrame:
        card = Card(padding=18, spacing=10)
        card.add_title("2. Jeton du bot", "key")
        does = self._has_token(bot)
        pill = Pill(
            "Jeton sécurisé dans le coffre Windows" if does else "Aucun jeton enregistré",
            "ok" if does else "warn", "lock" if does else "warning",
        )
        self._d_state["token_pill"] = pill  # type: ignore[index]
        card.add(pill)
        card.add(muted(
            "Le jeton est stocké uniquement dans le coffre Windows (Gestionnaire d'identification). Il n'est jamais "
            "affiché après saisie, ni enregistré dans la base de données, les sauvegardes ou les journaux."
        ))
        card.lay.addWidget(
            btn("Remplacer le jeton…", "key", "soft", on_click=lambda: self._replace_token(bot)),
            0, Qt.AlignmentFlag.AlignLeft,
        )
        return card

    def _card_exec(self, bot: dict[str, Any]) -> QFrame:
        card = Card(padding=18, spacing=10)
        card.add_title("3. Exécution du bot", "power")
        card.add(muted(
            "Une fois démarré et connecté, le bot applique automatiquement la configuration du serveur : modération "
            "(mots interdits et sanctions du plan), messages de bienvenue, messages automatiques et panneaux de tickets "
            "(ouverture, réclamation et fermeture des tickets)."
        ))
        host_row = QHBoxLayout()
        host_row.setSpacing(6)
        host_row.addWidget(label("Hébergement :", size=12.5, weight=600, color=COLORS["text2"], wrap=False))
        mode_vps = vps_core.bot_host_mode(bot) == "vps"
        self._host_group = QButtonGroup(card)
        self._host_group.setExclusive(True)
        b_local = btn("Sur ce PC", "monitor", "seg", checkable=True,
                      tooltip="Le bot tourne sur ce PC tant que NX-DisBuild reste ouvert")
        b_vps = btn("Sur un VPS", "server", "seg", checkable=True,
                    tooltip="Le bot est installé et tourne sur votre VPS, même quand ce PC est éteint")
        for b in (b_local, b_vps):
            b.setFixedHeight(34)
            self._host_group.addButton(b)
            host_row.addWidget(b)
        b_local.setChecked(not mode_vps)
        b_vps.setChecked(mode_vps)
        b_local.clicked.connect(lambda checked=False, bid=bot["id"]: self._set_host_mode(bid, "local"))
        b_vps.clicked.connect(lambda checked=False, bid=bot["id"]: self._set_host_mode(bid, "vps"))
        host_row.addStretch(1)
        card.lay.addLayout(host_row)
        self._d_state["host_local_btn"] = b_local  # type: ignore[index]
        self._d_state["host_vps_btn"] = b_vps  # type: ignore[index]

        row_w = QWidget()
        lay = QHBoxLayout(row_w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self._d_state["exec_lay"] = lay  # type: ignore[index]
        card.add(row_w)
        extra_w = QWidget()
        extra = QVBoxLayout(extra_w)
        extra.setContentsMargins(0, 0, 0, 0)
        extra.setSpacing(8)
        self._d_state["exec_extra"] = extra  # type: ignore[index]
        card.add(extra_w)
        return card

    def _card_guilds(self, bot: dict[str, Any]) -> QFrame:
        card = Card(padding=18, spacing=10)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(pixmap("globe", COLORS["accent"], 17))
        ic.setFixedSize(20, 20)
        title_row.addWidget(ic)
        title_row.addWidget(label("Serveurs Discord du bot", name="h3", wrap=False))
        title_row.addStretch(1)
        guild_btn = btn("Actualiser les serveurs", "refresh", "soft", size="sm", on_click=lambda: self._load_guilds(bot))
        self._d_state["guild_btn"] = guild_btn  # type: ignore[index]
        title_row.addWidget(guild_btn)
        card.lay.addLayout(title_row)
        card.add(small(
            "Serveurs sur lesquels le bot a été invité. Invitez d'abord le bot (étape 1), puis actualisez la liste."
        ))
        known = [g for g in self.ctx.db.list_known_guilds() if g.get("bot_id") == bot["id"]]
        if not known:
            card.add(muted("Aucun serveur connu pour ce bot. Cliquez sur « Actualiser les serveurs » après l'avoir invité."))
        else:
            for g in known:
                f = QFrame()
                f.setObjectName("inset")
                fl = QHBoxLayout(f)
                fl.setContentsMargins(12, 8, 12, 8)
                fl.setSpacing(10)
                fl.addWidget(IconTile("globe", COLORS["cyan"], 28, 14, 0.12))
                col = QVBoxLayout()
                col.setSpacing(0)
                n_lbl = label(g.get("name") or "Serveur Discord", size=12.5, weight=600, wrap=False)
                col.addWidget(n_lbl)
                col.addWidget(small(f"ID : {g.get('guild_id')}", wrap=False))
                fl.addLayout(col, 1)
                if g.get("owner"):
                    fl.addWidget(Pill("Propriétaire", "accent", "crown"))
                card.lay.addWidget(f)
        return card

    def _card_logs(self, bot: dict[str, Any]) -> QFrame:
        card = Card(padding=18, spacing=10)
        card.add_title("Journal du bot", "terminal", hint="Connexion, événements et erreurs")
        edit = QPlainTextEdit()
        edit.setReadOnly(True)
        edit.setFixedHeight(170)
        edit.setFont(font(11.5, 400, mono=True))
        edit.setStyleSheet(
            "QPlainTextEdit { background: #0D1116; border: 1px solid #191E27; border-radius: 10px; "
            "padding: 8px; color: #C9D0DC; font-size: 11.5px; }"
        )
        edit.setPlaceholderText("Aucun message pour l'instant. Démarrez le bot pour suivre son activité.")
        logs = self.main.bot_logs.get(bot["id"], [])
        edit.setPlainText(self._format_logs(logs))
        self._log_edit = edit
        self._log_bot_id = bot["id"]
        card.lay.addWidget(edit)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        foot.addWidget(btn("Effacer le journal affiché", "trash", "ghost", size="sm", on_click=lambda: self._clear_logs(bot["id"])))
        count_lbl = small(self._logs_count_text(len(logs)), wrap=False)
        self._log_count_lbl = count_lbl
        foot.addWidget(count_lbl)
        foot.addStretch(1)
        card.lay.addLayout(foot)
        return card

    @staticmethod
    def _logs_count_text(count: int) -> str:
        return f"{count} ligne{'s' if count > 1 else ''} en mémoire pour cette session"

    @staticmethod
    def _format_logs(logs: list[tuple[str, str]]) -> str:
        lines = []
        for level, message in logs[-250:]:
            lvl = _LEVEL_LABELS.get(str(level).lower(), str(level).upper())
            lines.append(f"[{lvl}] {message}")
        return "\n".join(lines)

    def _update_detail_state(self, bot: dict[str, Any] | None = None) -> None:
        if self._d_state is None:
            return
        if bot is None:
            bot = self.ctx.db.get_bot(self._selected_id) if self._selected_id is not None else None
        if bot is None:
            return
        st = self._d_state
        has_token = self._has_token(bot)
        st_label, st_kind = self._state_info(bot, has_token)
        if st.get("pill") is not None:
            st["pill"].set(st_label, st_kind, "bot")
        state, message = ("stopped", "")
        in_hosts = bot["id"] in self.main.bot_hosts
        if in_hosts:
            try:
                state, message = self.main.bot_state(bot["id"])
            except Exception:
                state, message = "stopped", ""
        mode_vps = vps_core.bot_host_mode(bot) == "vps"
        if st.get("msg") is not None:
            if mode_vps:
                rem = self.main.bot_remote.get(bot["id"])
                if not has_token:
                    text = "Aucun jeton enregistré : ajoutez un jeton pour pouvoir installer ce bot sur le VPS."
                elif rem and rem[1]:
                    text = rem[1]
                    disc = self._vps_discord(bot["id"])
                    dstate = str(disc.get("state") or "")
                    dmsg = str(disc.get("message") or "").strip()
                    if (rem[0] in _VPS_INSTALLED_STATES and dmsg
                            and not (rem[0] == "stopped" and dstate == "disconnected")):
                        text = f"{text} — {dmsg}"
                else:
                    text = "Hébergement VPS : installez le bot sur votre VPS pour qu'il tourne même quand ce PC est éteint."
                rem_state = rem[0] if rem else ""
                if (has_token and self._vps_update_needed(bot)
                        and rem_state in (*_VPS_INSTALLED_STATES, "unknown")):
                    text = ("Mise à jour du bot disponible — " + text) if text else "Mise à jour du bot disponible."
            elif in_hosts and message:
                text = message
            elif has_token:
                text = "Le bot est prêt à démarrer. Cliquez sur « Démarrer le bot » pour le connecter à Discord."
            else:
                text = "Aucun jeton enregistré : ajoutez un jeton pour pouvoir démarrer ce bot."
            st["msg"].setText(text)
        if st.get("token_pill") is not None:
            st["token_pill"].set(
                "Jeton sécurisé dans le coffre Windows" if has_token else "Aucun jeton enregistré",
                "ok" if has_token else "warn", "lock" if has_token else "warning",
            )
        if st.get("host_local_btn") is not None:
            st["host_local_btn"].setChecked(not mode_vps)
            st["host_vps_btn"].setChecked(mode_vps)
        if st.get("exec_lay") is not None:
            lay = st["exec_lay"]
            clear_layout(lay)
            extra = st.get("exec_extra")
            if extra is not None:
                clear_layout(extra)
            if mode_vps:
                self._fill_exec_vps(lay, extra, bot, has_token)
            else:
                self._fill_exec(lay, bot, state, has_token, in_hosts)
        if st.get("guild_btn") is not None:
            gb = st["guild_btn"]
            gb.setEnabled(has_token)
            gb.setToolTip("" if has_token else "Ajoutez d'abord un jeton de bot.")

    def _fill_exec(self, lay: QHBoxLayout, bot: dict[str, Any], state: str, has_token: bool, in_hosts: bool) -> None:
        active = in_hosts and state in ("running", "starting", "reconnecting")
        if active:
            lay.addWidget(btn("Arrêter le bot", "stop", "danger", on_click=lambda: self._stop_bot(bot)))
        else:
            start_b = btn("Démarrer le bot", "play", "primary", on_click=lambda: self._start_bot(bot))
            start_b.setEnabled(has_token)
            if not has_token:
                start_b.setToolTip("Ajoutez d'abord un jeton de bot.")
            lay.addWidget(start_b)
            if in_hosts:
                lay.addWidget(btn("Arrêter le bot", "stop", "ghost", on_click=lambda: self._stop_bot(bot)))
        lay.addStretch(1)

    # ---------------------------------------------------- hébergement VPS (détail)
    def _refresh_selected(self, bot_id: int) -> None:
        self._rebuild_list()
        if bot_id == self._selected_id:
            self._update_detail_state(self.ctx.db.get_bot(bot_id))

    def _fill_exec_vps(self, lay: QHBoxLayout, extra: QVBoxLayout | None, bot: dict[str, Any], has_token: bool) -> None:
        bot_id = bot["id"]
        if extra is None:
            return
        cfg = vps_core.load_config(self.ctx)
        if not vps_core.is_configured(cfg):
            extra.addWidget(small(
                "Aucun VPS configuré. Ajoutez l'accès SSH de votre VPS (adresse, utilisateur, mot de passe ou clé SSH) "
                "pour y installer ce bot : il tournera alors même quand ce PC est éteint.", wrap=True,
            ))
            extra.addWidget(
                btn("Configurer le VPS…", "server", "primary", on_click=lambda: self._open_vps_dialog(bot)),
                0, Qt.AlignmentFlag.AlignLeft,
            )
            return
        rem = self.main.bot_remote.get(bot_id)
        rem_state, rem_msg = rem if rem else ("", "")
        busy = self._vps_busy.get(bot_id) or ""
        needs_update = self._vps_update_needed(bot)
        lay.addWidget(Pill(f"VPS : {cfg.label}", "muted", "server"))
        lay.addWidget(btn("Configurer le VPS…", "settings", "ghost", size="sm", on_click=lambda: self._open_vps_dialog(bot)))
        refresh_btn = icon_button("refresh", "Actualiser l'état du bot sur le VPS", variant="ghost", size=28, icon_size=14,
                                  on_click=lambda: self._auto_check_vps(force=True))
        refresh_btn.setEnabled(not busy)
        lay.addWidget(refresh_btn)
        lay.addStretch(1)
        if not has_token:
            extra.addWidget(small("Ajoutez d'abord un jeton de bot (étape 2) pour pouvoir installer ce bot sur le VPS.", wrap=True))
            return
        if busy:
            prog = label(f"{busy}…", size=12.5, color=COLORS["text2"], wrap=True)
            extra.addWidget(prog)
            self._d_state["vps_progress"] = prog  # type: ignore[index]
        elif rem_state in _VPS_INSTALLED_STATES:
            disc = self._vps_discord(bot_id)
            dstate = str(disc.get("state") or "unknown")
            if dstate not in _VPS_DISCORD_PILL:
                dstate = "unknown"
            box = QFrame()
            box.setObjectName("inset")
            box_lay = QVBoxLayout(box)
            box_lay.setContentsMargins(12, 9, 12, 9)
            box_lay.setSpacing(7)
            # Ligne 1 : état du service systemd (avec l'éventuel rappel de mise à jour de la configuration).
            svc_pill = _VPS_SERVICE_PILL.get(rem_state, ("Service : " + _VPS_TEXT.get(rem_state, rem_state), "muted"))
            svc_text = rem_msg or _VPS_TEXT.get(rem_state, "")
            stale = self._vps_config_stale(bot)
            if stale:
                svc_text = (svc_text + " " if svc_text else "") + (
                    "La configuration du serveur ou le jeton a changé depuis la dernière installation : "
                    "cliquez sur « Mettre à jour sur le VPS » pour l'appliquer."
                )
            svc_row = QHBoxLayout()
            svc_row.setSpacing(8)
            svc_row.addWidget(Pill(svc_pill[0], svc_pill[1], "server"), 0, Qt.AlignmentFlag.AlignTop)
            svc_row.addWidget(small(svc_text, wrap=True), 1)
            box_lay.addLayout(svc_row)
            # Ligne 2 : état réel de la connexion à la passerelle Discord (écrit par le bot sur le VPS).
            disc_pill = _VPS_DISCORD_PILL[dstate]
            disc_text = str(disc.get("message") or "") or _VPS_DISCORD_TEXT.get(dstate, "")
            disc_row = QHBoxLayout()
            disc_row.setSpacing(8)
            disc_row.addWidget(Pill(disc_pill[0], disc_pill[1], "bot"), 0, Qt.AlignmentFlag.AlignTop)
            disc_row.addWidget(small(disc_text, wrap=True), 1)
            box_lay.addLayout(disc_row)
            # Ligne 3 : code du bot plus ancien que cette version de NX-DisBuild.
            if needs_update:
                upd_row = QHBoxLayout()
                upd_row.setSpacing(8)
                upd_row.addWidget(Pill("Mise à jour du bot disponible", "warn", "upload"), 0, Qt.AlignmentFlag.AlignTop)
                upd_row.addWidget(small(
                    "Le code du bot installé sur le VPS ne correspond plus à cette version de NX-DisBuild : "
                    "cliquez sur « Mettre à jour sur le VPS » ou sur « Tout mettre à jour sur le VPS » pour l'envoyer.",
                    wrap=True,
                ), 1)
                box_lay.addLayout(upd_row)
            extra.addWidget(box)
        elif rem_state == "not_installed":
            extra.addWidget(small("Le bot n'est pas encore installé sur ce VPS : cliquez sur « Installer sur le VPS ».", wrap=True))
        elif rem_state == "unknown":
            extra.addWidget(small(rem_msg or "VPS injoignable : vérifiez l'adresse, le réseau ou l'accès SSH.", wrap=True))
        else:
            extra.addWidget(small("Vérification de l'état du bot sur le VPS…", wrap=True))
        installed = rem_state in _VPS_INSTALLED_STATES
        row2 = QHBoxLayout()
        row2.setSpacing(8)
        if not installed:
            b = btn("Installer sur le VPS", "upload", "primary", on_click=lambda: self._vps_install(bot),
                    tooltip="Envoyer le bot et sa configuration sur le VPS, installer le service et le démarrer")
            b.setEnabled(not busy)
            row2.addWidget(b)
        else:
            b = btn("Mettre à jour sur le VPS", "upload", "primary" if needs_update else "soft",
                    on_click=lambda: self._vps_install(bot),
                    tooltip="Réenvoyer le code du bot et la configuration du serveur, puis redémarrer le bot sur le VPS")
            b.setEnabled(not busy)
            row2.addWidget(b)
            if rem_state in ("running", "starting"):
                b = btn("Arrêter", "stop", "danger", on_click=lambda: self._vps_action(bot, "stop"))
            else:
                b = btn("Démarrer", "play", "primary", on_click=lambda: self._vps_action(bot, "start"))
            b.setEnabled(not busy)
            row2.addWidget(b)
        row2.addStretch(1)
        extra.addLayout(row2)
        if installed:
            row3 = QHBoxLayout()
            row3.setSpacing(8)
            b_logs = btn("Journal du VPS", "terminal", "ghost", size="sm", on_click=lambda: self._vps_logs(bot))
            b_logs.setEnabled(not busy)
            row3.addWidget(b_logs)
            b_un = btn("Désinstaller du VPS", "trash", "ghost", size="sm", on_click=lambda: self._vps_action(bot, "uninstall"))
            b_un.setEnabled(not busy)
            row3.addWidget(b_un)
            row3.addStretch(1)
            extra.addLayout(row3)

    def _open_vps_dialog(self, bot: dict[str, Any] | None = None) -> None:
        cfg = vps_core.load_config(self.ctx)
        dlg = VpsConfigDialog(self, self.ctx, cfg, self._run_worker)
        if dlg.exec() != AppDialog.DialogCode.Accepted or not dlg.saved:
            return
        new_cfg = vps_core.load_config(self.ctx)
        self.ctx.log("vps", "Configuration du VPS enregistrée", new_cfg.label, "success",
                     {"hote": new_cfg.host, "port": new_cfg.port, "utilisateur": new_cfg.user, "auth": new_cfg.auth})
        self.main.toast(f"VPS enregistré : {new_cfg.label}.", "success")
        self._auto_check_vps(force=True)
        self._rebuild_list()
        if self._selected_id is not None:
            self._update_detail_state(self.ctx.db.get_bot(self._selected_id))

    def _auto_check_vps(self, force: bool = False) -> None:
        """Interroge l'état des services des bots hébergés sur le VPS (throttlé, non bloquant)."""
        if self._closing:
            return
        cfg = vps_core.load_config(self.ctx)
        if not vps_core.is_configured(cfg):
            return
        bots = [b for b in self.ctx.db.list_bots() if vps_core.bot_host_mode(b) == "vps"]
        ids = [b["id"] for b in bots if not self._vps_busy.get(b["id"])]
        if not ids:
            return
        now = time.time()
        if not force and (now - self._vps_status_at) < 8:
            return
        if self._vps_status_worker is not None:
            return
        self._vps_status_at = now
        self._vps_status_worker = self._run_worker(vps_status_task, (cfg, ids), self._on_vps_status_done, self._on_vps_status_failed)

    def _on_vps_status_done(self, res: Any) -> None:
        self._vps_status_worker = None
        if self._closing:
            return
        data = res if isinstance(res, dict) else {}
        for bid, st in data.items():
            if isinstance(st, dict):
                self.main.set_bot_remote_state(int(bid), st.get("state") or "unknown", st.get("message") or "",
                                               discord=st.get("discord") if isinstance(st.get("discord"), dict) else {},
                                               notify=False)
        self.main.refresh_status_pills()
        self._rebuild_list()
        if self._selected_id is not None:
            self._update_detail_state(self.ctx.db.get_bot(self._selected_id))

    def _on_vps_status_failed(self, msg: str) -> None:
        self._vps_status_worker = None
        if self._closing:
            return
        bots = [b for b in self.ctx.db.list_bots() if vps_core.bot_host_mode(b) == "vps"]
        for b in bots:
            self.main.set_bot_remote_state(b["id"], "unknown", "VPS injoignable : " + (msg or "vérifiez la connexion."), notify=False)
        self.main.refresh_status_pills()
        self._rebuild_list()
        if self._selected_id is not None:
            self._update_detail_state(self.ctx.db.get_bot(self._selected_id))

    def _set_host_mode(self, bot_id: int, mode: str) -> None:
        bot = self.ctx.db.get_bot(bot_id)
        if bot is None:
            return
        current = vps_core.bot_host_mode(bot)
        if mode == current:
            self._update_detail_state(bot)
            return
        if mode == "local":
            rem = self.main.bot_remote.get(bot_id)
            if rem and rem[0] in ("running", "starting"):
                alert(
                    self, "Bot actif sur le VPS",
                    "Le bot tourne actuellement sur votre VPS. Arrêtez-le d'abord avec le bouton « Arrêter » "
                    "(hébergement « Sur un VPS »), puis choisissez « Sur ce PC » pour éviter deux connexions simultanées du même bot.",
                    kind="warning",
                )
                self._update_detail_state(bot)
                return
            if rem and rem[0] == "unknown":
                self.main.toast("État du VPS inconnu : si le bot y tourne encore, arrêtez-le sur le VPS avant de le démarrer sur ce PC.", "warning")
            vps_core.update_bot_meta(self.ctx.db, bot_id, host="local")
            self.main.clear_bot_remote_state(bot_id)
            self.ctx.log("bot", "Hébergement du bot : ce PC", bot["name"], "info")
        else:
            if bot_id in self.main.bot_hosts:
                try:
                    state, _m = self.main.bot_state(bot_id)
                except Exception:
                    state = "stopped"
                if state in ("running", "starting", "reconnecting"):
                    self.main.stop_bot(bot_id)
            vps_core.update_bot_meta(self.ctx.db, bot_id, host="vps")
            self.ctx.log("bot", "Hébergement du bot : VPS", bot["name"], "info")
            self.main.toast(f"Hébergement du bot « {bot['name']} » : VPS. Configurez puis installez le bot sur votre VPS.", "info")
            self._auto_check_vps(force=True)
        self._rebuild_list()
        self._update_detail_state(self.ctx.db.get_bot(bot_id))

    def _apply_logs(self, bot_id: int, entries: list[tuple[str, str]]) -> None:
        self.main.bot_logs[bot_id] = entries
        if self._log_edit is not None and self._log_bot_id == bot_id:
            try:
                self._log_edit.setPlainText(self._format_logs(entries))
                self._log_edit.ensureCursorVisible()
            except RuntimeError:
                self._log_edit = None
        if self._log_count_lbl is not None and self._log_bot_id == bot_id:
            try:
                self._log_count_lbl.setText(self._logs_count_text(len(entries)))
            except RuntimeError:
                self._log_count_lbl = None

    def _vps_install(self, bot: dict[str, Any]) -> None:
        bot_id = bot["id"]
        if self._vps_busy.get(bot_id):
            return
        bot = self.ctx.db.get_bot(bot_id) or bot
        if not self._has_token(bot):
            self.main.toast("Ajoutez d'abord un jeton de bot (étape 2).", "warning")
            return
        cfg = vps_core.load_config(self.ctx)
        if not vps_core.is_configured(cfg):
            self._open_vps_dialog(bot)
            return
        self._vps_busy[bot_id] = "Installation en cours"
        self.main.expect_vps_stop(bot_id)  # redémarrage pendant l'installation : pas d'alerte de panne
        self._refresh_selected(bot_id)
        self.main.toast(f"Installation du bot « {bot['name']} » sur le VPS {cfg.label}…", "info")

        def _progress(msg: str) -> None:
            if self._closing or bot_id != self._selected_id or self._d_state is None:
                return
            lbl = self._d_state.get("vps_progress")
            if lbl is not None:
                try:
                    lbl.setText(str(msg))
                except RuntimeError:
                    pass

        def _done(res: Any) -> None:
            self._vps_busy.pop(bot_id, None)
            if self._closing:
                self.main.clear_vps_stop_expectation(bot_id)
                return
            data = res if isinstance(res, dict) else {}
            state = self._vps_apply_install_result(bot_id, data, cfg, log_action="Bot installé sur le VPS")
            self.main.clear_vps_stop_expectation(bot_id)
            self.main.toast(f"Bot « {bot['name']} » installé sur le VPS ({_VPS_TEXT.get(state, state)}).",
                            "success" if state == "running" else "info")

        def _failed(msg: str) -> None:
            self._vps_busy.pop(bot_id, None)
            self.main.clear_vps_stop_expectation(bot_id)
            if self._closing:
                return
            self.ctx.log("vps", "Installation sur le VPS échouée", bot["name"], "error", {"vps": cfg.label})
            self._refresh_selected(bot_id)
            self._fail("Installation sur le VPS impossible", msg or "L'installation n'a pas pu aboutir.")

        self._run_worker(vps_install_task, (self.ctx, bot_id, cfg), _done, _failed, on_progress=_progress, pass_progress=True)

    def _vps_update_all(self) -> None:
        """Met à jour sur le VPS tous les bots dont le code ou la configuration a changé."""
        if self._vps_bulk_busy or self._closing:
            return
        bots = self._vps_outdated_bots()
        if not bots:
            self.main.toast("Tous les bots hébergés sur le VPS sont à jour.", "info")
            self._rebuild_list()
            return
        cfg = vps_core.load_config(self.ctx)
        if not vps_core.is_configured(cfg):
            self._open_vps_dialog(None)
            return
        count = len(bots)
        if not confirm(
            self, "Tout mettre à jour sur le VPS",
            f"Mettre à jour {count} bot{'s' if count > 1 else ''} sur le VPS {cfg.label} ? Le code du bot et sa "
            "configuration seront renvoyés, et chaque bot redémarrera brièvement.",
            confirm_label="Tout mettre à jour", icon_name="upload",
        ):
            return
        ids = [int(b["id"]) for b in bots]
        names = {int(b["id"]): str(b.get("name") or f"Bot {b['id']}") for b in bots}
        self._vps_bulk_busy = True
        for bid in ids:
            self._vps_busy[bid] = "Mise à jour en cours"
            self.main.expect_vps_stop(bid, seconds=120.0 * count + 60.0)  # redémarrages : pas d'alerte de panne
        self._rebuild_list()
        if self._selected_id is not None:
            self._update_detail_state(self.ctx.db.get_bot(self._selected_id))
        self.main.toast(f"Mise à jour de {count} bot{'s' if count > 1 else ''} sur le VPS {cfg.label}…", "info")

        def _progress(msg: str) -> None:
            if self._closing or self._d_state is None or self._selected_id not in ids:
                return
            lbl = self._d_state.get("vps_progress")
            if lbl is not None:
                try:
                    lbl.setText(str(msg))
                except RuntimeError:
                    pass

        def _cleanup_busy() -> None:
            self._vps_bulk_busy = False
            for bid in ids:
                self._vps_busy.pop(bid, None)

        def _clear_expectations() -> None:
            for bid in ids:
                self.main.clear_vps_stop_expectation(bid)

        def _done(res: Any) -> None:
            _cleanup_busy()
            if self._closing:
                _clear_expectations()
                return
            data = res if isinstance(res, dict) else {}
            raw_results = data.get("results") if isinstance(data.get("results"), dict) else {}
            raw_errors = data.get("errors") if isinstance(data.get("errors"), dict) else {}
            ok = 0
            for raw_id, r in raw_results.items():
                bid = int(raw_id)
                if not isinstance(r, dict):
                    raw_errors[bid] = "Réponse d'installation invalide."
                    continue
                self._vps_apply_install_result(bid, r, cfg, log_action="Bot mis à jour sur le VPS", notify=False)
                ok += 1
            ok_ids = {int(k) for k in raw_results if isinstance(raw_results.get(k), dict)}
            failed_ids: list[int] = []
            failed_details: list[str] = []
            for raw_id, err in raw_errors.items():
                bid = int(raw_id)
                if bid in ok_ids:
                    continue
                message = str(err or "Erreur inconnue.")
                failed_ids.append(bid)
                failed_details.append(f"« {names.get(bid, str(bid))} » : {message}")
                self.ctx.log("vps", "Mise à jour sur le VPS échouée", names.get(bid, str(bid)), "error",
                             {"vps": cfg.label, "erreur": message})
            self.main.refresh_status_pills()
            self._rebuild_list()
            if self._selected_id is not None:
                self._update_detail_state(self.ctx.db.get_bot(self._selected_id))
            if failed_ids:
                self.main.toast(
                    f"Tout mettre à jour sur le VPS : {ok} bot{'s' if ok > 1 else ''} mis à jour, "
                    f"{len(failed_ids)} en échec. Voir le détail.", "warning",
                )
                alert(self, "Mise à jour partielle sur le VPS",
                      f"{ok} bot{'s' if ok > 1 else ''} mis à jour, {len(failed_ids)} en échec sur le VPS {cfg.label}.",
                      kind="warning", details="\n\n".join(failed_details))
            else:
                self.main.toast(f"Tout mettre à jour sur le VPS : {ok} bot{'s' if ok > 1 else ''} mis à jour.", "success")
            _clear_expectations()

        def _failed(msg: str) -> None:
            _cleanup_busy()
            _clear_expectations()
            if self._closing:
                return
            self._rebuild_list()
            if self._selected_id is not None:
                self._update_detail_state(self.ctx.db.get_bot(self._selected_id))
            self._fail("Mise à jour des bots sur le VPS impossible", msg or "L'opération n'a pas pu aboutir.")

        self._run_worker(vps_update_all_task, (self.ctx, ids, cfg), _done, _failed, on_progress=_progress, pass_progress=True)

    def _vps_action(self, bot: dict[str, Any], action: str) -> None:
        bot_id = bot["id"]
        if self._vps_busy.get(bot_id):
            return
        bot = self.ctx.db.get_bot(bot_id) or bot
        cfg = vps_core.load_config(self.ctx)
        if not vps_core.is_configured(cfg):
            self._open_vps_dialog(bot)
            return
        if action == "uninstall":
            if not confirm(
                self, "Désinstaller du VPS",
                f"Désinstaller le bot « {bot['name']} » du VPS {cfg.label} ? Le service sera arrêté et supprimé du VPS, "
                "ainsi que les fichiers du bot et son jeton sur le VPS. Le bot reste enregistré dans NX-DisBuild.",
                confirm_label="Désinstaller du VPS", danger=True, icon_name="trash",
            ):
                return
        labels = {"start": "Démarrage", "stop": "Arrêt", "uninstall": "Désinstallation"}
        label_action = labels.get(action, "Opération")
        self._vps_busy[bot_id] = f"{label_action} en cours"
        if action in ("stop", "uninstall"):
            self.main.expect_vps_stop(bot_id)  # arrêt demandé : pas d'alerte de déconnexion
        self._refresh_selected(bot_id)

        def _done(res: Any) -> None:
            self._vps_busy.pop(bot_id, None)
            if self._closing:
                self.main.clear_vps_stop_expectation(bot_id)
                return
            data = res if isinstance(res, dict) else {}
            state = data.get("state") or "unknown"
            message = data.get("message") or ""
            if action == "uninstall":
                vps_core.update_bot_meta(self.ctx.db, bot_id, vps_config_hash=None, vps_code_hash=None, vps_installed_at=None)
                self.ctx.log("vps", "Bot désinstallé du VPS", bot["name"], "success", {"vps": cfg.label})
                self.main.toast(f"Bot « {bot['name']} » désinstallé du VPS.", "success")
                self.main.set_bot_remote_state(bot_id, "not_installed", "Non installé sur le VPS", discord={})
                self.main.clear_vps_stop_expectation(bot_id)
                return
            logs = str(data.get("logs") or "")
            ok = (action == "start" and state in ("running", "starting")) or (action == "stop" and state in ("stopped", "not_installed"))
            self.ctx.log("vps", f"{label_action} du bot sur le VPS", bot["name"], "success" if ok else "warning",
                         {"vps": cfg.label, "etat": state})
            if action == "start" and logs and state not in ("running", "starting"):
                self._apply_logs(bot_id, [("info", f"— Journal du VPS {cfg.label} —")] + [("warn", ln) for ln in logs.splitlines()])
                self.main.toast(f"Le bot ne s'est pas connecté : {message or state}. Voir le journal du bot.", "warning")
            else:
                self.main.toast(f"{label_action} : {bot['name']} — {message or _VPS_TEXT.get(state, state)}.", "success" if ok else "info")
            self.main.set_bot_remote_state(bot_id, state, message,
                                           discord=data.get("discord") if isinstance(data.get("discord"), dict) else {})
            self.main.clear_vps_stop_expectation(bot_id)

        def _failed(msg: str) -> None:
            self._vps_busy.pop(bot_id, None)
            self.main.clear_vps_stop_expectation(bot_id)
            if self._closing:
                return
            self.ctx.log("vps", f"{label_action} sur le VPS échoué", bot["name"], "error", {"vps": cfg.label})
            self._refresh_selected(bot_id)
            self._fail(f"{label_action} sur le VPS impossible", msg or "L'opération n'a pas pu aboutir.")

        self._run_worker(vps_action_task, (cfg, bot_id, action), _done, _failed)

    def _vps_logs(self, bot: dict[str, Any]) -> None:
        bot_id = bot["id"]
        if self._vps_busy.get(bot_id):
            return
        cfg = vps_core.load_config(self.ctx)
        if not vps_core.is_configured(cfg):
            self._open_vps_dialog(bot)
            return
        self._vps_busy[bot_id] = "Lecture du journal"
        self._refresh_selected(bot_id)

        def _done(text: Any) -> None:
            self._vps_busy.pop(bot_id, None)
            if self._closing:
                return
            lines = str(text or "").strip().splitlines()
            entries: list[tuple[str, str]] = [("info", f"— Journal du VPS {cfg.label} —")]
            entries += [("info", ln) for ln in lines[-150:]] if lines else [("info", "(journal vide)")]
            self._apply_logs(bot_id, entries)
            self._refresh_selected(bot_id)
            self.main.toast(f"{len(lines)} ligne{'s' if len(lines) > 1 else ''} du journal du VPS chargée{'s' if len(lines) > 1 else ''}.", "info")

        def _failed(msg: str) -> None:
            self._vps_busy.pop(bot_id, None)
            if self._closing:
                return
            self._refresh_selected(bot_id)
            self._fail("Journal du VPS inaccessible", msg or "Impossible de lire le journal du VPS.")

        self._run_worker(vps_logs_task, (cfg, bot_id), _done, _failed)

    # ------------------------------------------------------------- callbacks main
    def on_bot_state(self, bot_id: int) -> None:
        """Appelé par la fenêtre principale (thread UI) quand l'état d'un bot change."""
        if self._refreshing:
            return
        try:
            self._rebuild_list()
        except Exception:
            pass
        if bot_id == self._selected_id and self._d_state is not None:
            bot = self.ctx.db.get_bot(bot_id)
            if bot is not None:
                self._update_detail_state(bot)

    def on_bot_log(self, bot_id: int, level: str, message: str) -> None:
        """Appelé par la fenêtre principale (thread UI) à chaque ligne de journal d'un bot."""
        if self._log_edit is not None and self._log_bot_id == bot_id:
            try:
                edit = self._log_edit
                if not edit.toPlainText():
                    edit.setPlainText(self._format_logs([(level, message)]))
                else:
                    lvl = _LEVEL_LABELS.get(str(level).lower(), str(level).upper())
                    edit.appendPlainText(f"[{lvl}] {message}")
                edit.ensureCursorVisible()
            except RuntimeError:
                self._log_edit = None
        if self._log_bot_id == bot_id and self._log_count_lbl is not None:
            try:
                if self._log_edit is not None:
                    n = self._log_edit.blockCount()
                else:
                    n = len(self.main.bot_logs.get(bot_id, []))
                self._log_count_lbl.setText(self._logs_count_text(n))
            except RuntimeError:
                self._log_count_lbl = None

    # ------------------------------------------------------------------ actions
    def _copy_text(self, text: str, toast: str | None = None) -> None:
        if not text:
            self.main.toast("Rien à copier.", "warning")
            return
        QApplication.clipboard().setText(text)
        if toast:
            self.main.toast(toast, "info")

    def _copy_id(self, bot: dict[str, Any]) -> None:
        app_id = str(bot.get("application_id") or "")
        if not app_id:
            self.main.toast("Aucun identifiant d'application : ajoutez d'abord un jeton valide.", "warning")
            return
        self._copy_text(app_id, "Identifiant d'application copié dans le presse-papiers.")

    def _clear_logs(self, bot_id: int) -> None:
        self.main.bot_logs[bot_id] = []
        if self._log_edit is not None and self._log_bot_id == bot_id:
            self._log_edit.clear()
        if self._log_count_lbl is not None and self._log_bot_id == bot_id:
            self._log_count_lbl.setText(self._logs_count_text(0))
        self.main.toast("Journal affiché effacé.", "info")

    # --- ajout
    def _add_bot(self) -> None:
        if self._busy:
            return
        dlg = AddBotDialog(self)
        if dlg.exec() != AppDialog.DialogCode.Accepted:
            dlg.token = ""
            return
        name = dlg.bot_name
        holder = {"token": dlg.token}
        dlg.token = ""
        self._set_busy(True)
        self.main.toast("Vérification du jeton auprès de Discord…", "info")

        def _done(info: Any) -> None:
            self._set_busy(False)
            self._on_add_validated(info, name, holder)

        def _failed(msg: str) -> None:
            self._set_busy(False)
            holder["token"] = ""
            self._fail("Jeton refusé", msg or "Impossible de vérifier le jeton.")

        self._run_worker(validate_bot_token_task, (holder["token"],), _done, _failed)

    def _on_add_validated(self, info: Any, name: str, holder: dict[str, str]) -> None:
        token = holder.pop("token", "")
        if not isinstance(info, dict) or not info.get("id"):
            self._fail("Jeton refusé", "Discord n'a pas renvoyé d'informations valides pour ce jeton.")
            return
        app_id = str(info["id"])
        username = str(info.get("name") or "")
        for existing in self.ctx.db.list_bots():
            if str(existing.get("application_id") or "") == app_id:
                alert(
                    self, "Bot déjà enregistré",
                    f"Le bot @{username or app_id} (ID {app_id}) est déjà présent dans la liste sous le nom « {existing['name']} ».",
                    kind="warning",
                )
                return
        bot_id: int | None = None
        try:
            bot_id = self.ctx.db.add_bot(name, None)
            token_ref = f"{BOT_TOKEN_PREFIX}{bot_id}"
            self.ctx.vault.set_secret(token_ref, token)
            self.ctx.db.update_bot(bot_id, token_ref=token_ref, application_id=app_id, username=username)
        except VaultError as exc:
            if bot_id is not None:
                try:
                    self.ctx.db.delete_bot(bot_id)
                except Exception:
                    pass
            alert(self, "Coffre Windows indisponible", "Le jeton n'a pas pu être enregistré de façon sécurisée.", kind="error", details=str(exc))
            return
        except Exception as exc:
            if bot_id is not None:
                try:
                    self.ctx.db.delete_bot(bot_id)
                    self.ctx.vault.delete_secret(f"{BOT_TOKEN_PREFIX}{bot_id}")
                except Exception:
                    pass
            self._fail("Ajout impossible", str(exc))
            return
        self.ctx.log("bot", f"Bot « {name} » ajouté", f"@{username}" if username else app_id, "success", {"application_id": app_id})
        self._selected_id = bot_id
        self.main.toast(f"Bot « {name} » ajouté. Son jeton est sécurisé dans le coffre Windows.", "success")
        self.refresh()

    # --- remplacement du jeton
    def _replace_token(self, bot: dict[str, Any]) -> None:
        if self._busy:
            return
        dlg = TokenReplaceDialog(self, bot["name"])
        if dlg.exec() != AppDialog.DialogCode.Accepted:
            dlg.token = ""
            return
        holder = {"token": dlg.token}
        dlg.token = ""
        self.main.toast("Vérification du nouveau jeton auprès de Discord…", "info")

        def _done(info: Any) -> None:
            self._on_token_replaced(bot["id"], info, holder)

        def _failed(msg: str) -> None:
            holder["token"] = ""
            self._fail("Jeton refusé", msg or "Impossible de vérifier le jeton.")

        self._run_worker(validate_bot_token_task, (holder["token"],), _done, _failed)

    def _on_token_replaced(self, bot_id: int, info: Any, holder: dict[str, str]) -> None:
        token = holder.pop("token", "")
        bot = self.ctx.db.get_bot(bot_id)
        if bot is None:
            return
        if not isinstance(info, dict) or not info.get("id"):
            self._fail("Jeton refusé", "Discord n'a pas renvoyé d'informations valides pour ce jeton.")
            return
        app_id = str(info["id"])
        for existing in self.ctx.db.list_bots():
            if existing["id"] != bot_id and str(existing.get("application_id") or "") == app_id:
                alert(self, "Bot déjà enregistré", f"Ce jeton correspond au bot « {existing['name']} » déjà enregistré.", kind="warning")
                return
        token_ref = self._token_ref(bot)
        try:
            self.ctx.vault.set_secret(token_ref, token)
            self.ctx.db.update_bot(bot_id, token_ref=token_ref, application_id=app_id, username=str(info.get("name") or ""))
        except VaultError as exc:
            alert(self, "Coffre Windows indisponible", "Le jeton n'a pas pu être enregistré de façon sécurisée.", kind="error", details=str(exc))
            return
        except Exception as exc:
            self._fail("Remplacement impossible", str(exc))
            return
        self.ctx.log("securite", "Jeton de bot mis à jour", bot["name"], "success", {"application_id": app_id})
        self.main.toast("Jeton mis à jour et sécurisé dans le coffre Windows.", "success")
        self.refresh()

    def _vps_apply_install_result(self, bot_id: int, data: dict[str, Any], cfg: Any, *, log_action: str,
                                  notify: bool = True) -> str:
        """Enregistre le résultat d'une installation ou mise à jour sur le VPS : méta, journal, état affiché."""
        state = str(data.get("state") or "unknown")
        vps_core.update_bot_meta(self.ctx.db, bot_id, vps_config_hash=data.get("config_hash"),
                                 vps_code_hash=data.get("code_hash"), vps_installed_at=now_iso())
        bot = self.ctx.db.get_bot(bot_id)
        name = str(bot["name"]) if bot else f"Bot {bot_id}"
        self.ctx.log("vps", log_action, name, "success" if state in ("running", "starting") else "warning",
                     {"vps": cfg.label, "etat": state})
        self.main.set_bot_remote_state(
            bot_id, state, str(data.get("message") or ""),
            discord=data.get("discord") if isinstance(data.get("discord"), dict) else {},
            notify=notify,
        )
        return state

    # --- démarrer / arrêter
    def _start_bot(self, bot: dict[str, Any]) -> None:
        bot_id = bot["id"]
        bot = self.ctx.db.get_bot(bot_id) or bot
        token_ref = self._token_ref(bot)
        try:
            token = self.ctx.vault.get_secret(token_ref)
        except VaultError as exc:
            alert(self, "Coffre Windows indisponible", "Impossible de lire le jeton du bot.", kind="error", details=str(exc))
            return
        if not token:
            self.main.toast("Aucun jeton enregistré pour ce bot. Utilisez « Remplacer le jeton… ».", "warning")
            self._update_detail_state(bot)
            return
        # Un hôte inactif (arrêté ou en erreur) est libéré avant de redémarrer proprement.
        if bot_id in self.main.bot_hosts:
            try:
                state, _msg = self.main.bot_state(bot_id)
            except Exception:
                state = "stopped"
            if state in ("stopped", "error"):
                self.main.stop_bot(bot_id)
        try:
            self.main.start_bot(bot_id, token)
        except Exception as exc:
            self._fail("Démarrage impossible", str(exc))
            return
        self.main.toast(f"Démarrage du bot « {bot['name']} »…", "info")
        self._rebuild_list()
        if bot_id == self._selected_id:
            self._update_detail_state(self.ctx.db.get_bot(bot_id))

    def _stop_bot(self, bot: dict[str, Any]) -> None:
        try:
            self.main.stop_bot(bot["id"])
        except Exception as exc:
            self._fail("Arrêt impossible", str(exc))
            return
        self.main.toast(f"Bot « {bot['name']} » arrêté.", "info")
        self._rebuild_list()
        if bot["id"] == self._selected_id:
            self._update_detail_state(self.ctx.db.get_bot(bot["id"]))

    # --- suppression
    def _delete_bot(self, bot: dict[str, Any]) -> None:
        bot_id = bot["id"]
        running = bot_id in self.main.bot_hosts and self.main.bot_state(bot_id)[0] in ("running", "starting", "reconnecting")
        mode = vps_core.bot_host_mode(bot)
        cfg = vps_core.load_config(self.ctx)
        vps_on = mode == "vps" and vps_core.is_configured(cfg) and not self._vps_busy.get(bot_id)
        extra = "Le bot est actuellement démarré : il sera arrêté. " if running else ""
        vps_note = "Le bot sera aussi désinstallé de votre VPS (service, fichiers et jeton effacés du VPS). " if vps_on else ""
        if not confirm(
            self, "Supprimer le bot",
            f"Supprimer définitivement le bot « {bot['name']} » ? {extra}{vps_note}"
            "Son jeton sera effacé du coffre Windows et le bot disparaîtra de NX-DisBuild. "
            "Le bot Discord lui-même n'est pas supprimé : vous pouvez le réinviter plus tard.",
            confirm_label="Supprimer le bot", danger=True, icon_name="trash",
        ):
            return
        if vps_on:
            self._vps_busy[bot_id] = "Désinstallation du VPS"
            self.main.toast("Désinstallation du bot sur le VPS…", "info")

            def _done(_res: Any) -> None:
                self._vps_busy.pop(bot_id, None)
                if not self._closing:
                    self._delete_bot_local(bot, vps_result=True)

            def _failed(_msg: str) -> None:
                self._vps_busy.pop(bot_id, None)
                if not self._closing:
                    self._delete_bot_local(bot, vps_result=False)

            self._run_worker(vps_action_task, (cfg, bot_id, "uninstall"), _done, _failed)
            return
        self._delete_bot_local(bot, vps_result=None)

    def _delete_bot_local(self, bot: dict[str, Any], vps_result: bool | None) -> None:
        bot_id = bot["id"]
        running = bot_id in self.main.bot_hosts and self.main.bot_state(bot_id)[0] in ("running", "starting", "reconnecting")
        if running:
            try:
                self.main.stop_bot(bot_id)
            except Exception:
                pass
        token_ref = self._token_ref(bot)
        try:
            self.ctx.vault.delete_secret(token_ref)
        except Exception:
            pass
        self.ctx.db.delete_bot(bot_id)
        self.main.bot_logs.pop(bot_id, None)
        self.main.clear_bot_remote_state(bot_id)
        self._vps_busy.pop(bot_id, None)
        self.ctx.log("bot", "Bot supprimé", bot["name"], "success", {"application_id": bot.get("application_id")})
        if self._selected_id == bot_id:
            self._selected_id = None
        if vps_result is False:
            self.main.toast(
                f"Bot « {bot['name']} » supprimé ici, mais la désinstallation du VPS a échoué : le service peut encore tourner sur le VPS.",
                "warning",
            )
        else:
            self.main.toast(f"Bot « {bot['name']} » supprimé.", "success")
        self.refresh()

    # --- serveurs du bot
    def _load_guilds(self, bot: dict[str, Any]) -> None:
        bot_id = bot["id"]
        bot = self.ctx.db.get_bot(bot_id) or bot
        st = self._d_state
        gb = st.get("guild_btn") if st else None
        try:
            token = self.ctx.vault.get_secret(self._token_ref(bot))
        except VaultError as exc:
            alert(self, "Coffre Windows indisponible", "Impossible de lire le jeton du bot.", kind="error", details=str(exc))
            return
        if not token:
            self.main.toast("Aucun jeton enregistré pour ce bot.", "warning")
            return
        if gb is not None:
            gb.setEnabled(False)
            gb.setText("Chargement…")
        self.main.toast("Récupération des serveurs du bot…", "info")
        holder = {"token": token}

        def _done(guilds: Any) -> None:
            holder["token"] = ""
            self._on_guilds_loaded(bot_id, guilds)

        def _failed(msg: str) -> None:
            holder["token"] = ""
            if gb is not None:
                try:
                    gb.setEnabled(True)
                    gb.setText("Actualiser les serveurs")
                except RuntimeError:
                    pass
            self._fail("Serveurs Discord inaccessibles", msg or "Impossible de récupérer les serveurs du bot.")

        self._run_worker(fetch_guilds_task, (token,), _done, _failed)

    def _on_guilds_loaded(self, bot_id: int, guilds: Any) -> None:
        bot = self.ctx.db.get_bot(bot_id)
        items = guilds if isinstance(guilds, list) else []
        try:
            for g in items:
                if not isinstance(g, dict) or not g.get("id"):
                    continue
                self.ctx.db.remember_guild(str(g["id"]), str(g.get("name") or "Serveur Discord"), g.get("icon_url"), bool(g.get("owner")), bot_id)
        except Exception as exc:
            self._fail("Enregistrement impossible", str(exc))
            return
        if bot is not None:
            self.ctx.log("discord", "Serveurs Discord récupérés", bot["name"], "info", {"nombre": len(items)})
        if items:
            self.main.toast(f"{len(items)} serveur{'s' if len(items) > 1 else ''} Discord récupéré{'s' if len(items) > 1 else ''}.", "success")
        else:
            self.main.toast("Aucun serveur trouvé : invitez d'abord le bot sur un serveur Discord.", "warning")
        self._rebuild_list()
        if bot_id == self._selected_id:
            self._rebuild_detail()
