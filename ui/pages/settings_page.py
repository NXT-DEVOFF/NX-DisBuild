"""Page Paramètres & sécurité : IA NVIDIA, général, coffre Windows, données et à propos."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget,
)

from ai.image_client import IMAGE_MODELS
from ai.nim_client import normalize_base_url
from core import paths
from core.settings import DEFAULT_IMAGE_BASE_URL, DEFAULT_NVIDIA_API_URL
from core.utils import format_bytes, human_datetime, now_iso, open_in_explorer, open_url
from ui.components import (
    Card, FlowLayout, HLine, IconTile, PageHeader, Pill, ScrollArea, Switch, alert, btn, clear_layout, confirm, h2, h3,
    icon_button, label, muted, row, small,
)
from ui.icons import logo_pixmap, pixmap
from ui.theme import COLORS
from ui.workers import FnWorker, fetch_nvidia_models, test_nvidia_connection

TABS: list[tuple[str, str, str]] = [
    ("ai", "Intelligence artificielle", "sparkles"),
    ("general", "Général", "sliders"),
    ("security", "Sécurité", "shield"),
    ("data", "Données & à propos", "info"),
]

_MODELS_CATALOG_URL = "https://build.nvidia.com/models"
_API_KEYS_URL = "https://build.nvidia.com/settings/api-keys"


def _dir_size(path: str | Path) -> int:
    """Taille cumulée (octets) des fichiers d'un dossier ; 0 si inaccessible."""
    total = 0
    try:
        p = Path(path)
        if not p.exists():
            return 0
        for child in p.rglob("*"):
            try:
                if child.is_file():
                    total += child.stat().st_size
            except OSError:
                continue
    except OSError:
        pass
    return total


class SettingsPage(QWidget):
    """Paramètres de l'application : IA NVIDIA (clé, modèles, test), général, sécurité et données."""

    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self._workers: list[FnWorker] = []
        self._busy_test = False
        self._busy_models = False
        self._loading = False
        self._tab_index: dict[str, int] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(12)

        root.addWidget(PageHeader(
            "Paramètres & sécurité",
            "Clé API NVIDIA, modèles, coffre Windows et données de l'application.",
        ))

        # Onglets segmentés
        tab_row = QHBoxLayout()
        tab_row.setSpacing(4)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        self._tab_buttons: dict[str, Any] = {}
        for i, (key, text, icon_name) in enumerate(TABS):
            b = btn(text.replace("&", "&&"), icon_name, "seg", checkable=True)
            b.setFixedHeight(34)
            b.clicked.connect(lambda checked=False, k=key: self._select_tab(k))
            self._tab_group.addButton(b)
            self._tab_buttons[key] = b
            self._tab_index[key] = i
            tab_row.addWidget(b)
        tab_row.addStretch(1)
        root.addLayout(tab_row)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_ai_tab())
        self.stack.addWidget(self._build_general_tab())
        self.stack.addWidget(self._build_security_tab())
        self.stack.addWidget(self._build_data_tab())
        root.addWidget(self.stack, 1)

        self._load_form_fields()
        self._refresh_dynamic()
        self._select_tab("ai")

    # =====================================================================
    # Construction des onglets
    # =====================================================================
    def _field_lbl(self, text: str) -> QLabel:
        return label(text, size=12.5, weight=600, color=COLORS["text2"], wrap=False)

    def _spin_field(self, title: str, spin: QWidget, hint: str) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        lay.addWidget(self._field_lbl(title))
        lay.addWidget(spin)
        h = small(hint)
        h.setFixedWidth(178)
        lay.addWidget(h)
        return w

    def _card_head(self, icon_name: str, color: str, title: str) -> QHBoxLayout:
        hl = QHBoxLayout()
        hl.setSpacing(10)
        hl.addWidget(IconTile(icon_name, color, 32, 16))
        hl.addWidget(h3(title))
        hl.addStretch(1)
        return hl

    # ----------------------------------------------------------- IA NVIDIA
    def _build_ai_tab(self) -> ScrollArea:
        sa = ScrollArea(spacing=14)

        # --- Clé API
        key_card = Card(padding=18, spacing=10)
        head = self._card_head("key", COLORS["accent"], "Clé API NVIDIA")
        self.key_pill = Pill("Aucune clé enregistrée", "warn", "warning")
        self.key_pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        head.addWidget(self.key_pill)
        key_card.add(head)
        key_card.add(muted(
            "La clé est chiffrée et conservée dans le coffre Windows (Gestionnaire d'identification). Elle n'est jamais "
            "écrite dans la base, les sauvegardes ou les journaux, et n'est plus jamais affichée une fois enregistrée."
        ))
        key_card.add(row(
            btn("Obtenir une clé sur build.nvidia.com", "external", "link", size="sm", on_click=lambda: open_url(_API_KEYS_URL)),
            None,
        ))
        key_card.add(self._field_lbl("Nouvelle clé API"))
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("nvapi-…")
        self.key_edit.setClearButtonEnabled(True)
        self.key_edit.setMinimumHeight(36)
        self.key_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.key_edit.returnPressed.connect(self._save_key)
        self.save_key_btn = btn("Enregistrer la clé", "save", "primary", on_click=self._save_key)
        self.delete_key_btn = btn("Supprimer la clé", "trash", "danger", on_click=self._delete_key)
        key_card.add(row(self.key_edit, self.save_key_btn, self.delete_key_btn, spacing=8))
        sa.add(key_card)

        # --- Connexion
        conn_card = Card(padding=18, spacing=10)
        head = self._card_head("bolt", COLORS["cyan"], "Connexion à l'API NVIDIA")
        self.conn_pill = Pill("Non testée", "muted", "activity")
        head.addWidget(self.conn_pill)
        conn_card.add(head)
        conn_card.add(muted(
            "Adresse de base de l'API compatible OpenAI (NVIDIA NIM). Valeur par défaut : " + DEFAULT_NVIDIA_API_URL
        ))
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText(DEFAULT_NVIDIA_API_URL)
        self.url_edit.setMinimumHeight(36)
        self.url_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.url_edit.returnPressed.connect(self._save_url)
        conn_card.add(row(
            self.url_edit,
            btn("Enregistrer l'URL", "save", on_click=self._save_url),
            btn("Réinitialiser", "undo", "ghost", on_click=self._reset_url),
            spacing=8,
        ))
        self.test_btn = btn("Tester la connexion", "activity", "soft", on_click=self._test_connection,
                            tooltip="Vérifie la clé, l'URL et le modèle : liste des modèles puis mini-génération.")
        conn_card.add(row(self.test_btn, None))
        result_box = QFrame()
        result_box.setObjectName("inset")
        rl = QVBoxLayout(result_box)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(4)
        self.test_result = label(
            "Aucun test effectué. Le test vérifie la clé, l'URL et le modèle de chat sélectionné (liste des modèles puis mini-génération).",
            wrap=True, size=12.5, color=COLORS["text2"], selectable=True,
        )
        self.test_result.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        rl.addWidget(self.test_result)
        conn_card.add(result_box)
        sa.add(conn_card)

        # --- Modèles
        models_card = Card(padding=18, spacing=10)
        head = self._card_head("cpu", COLORS["purple"], "Modèles NVIDIA")
        self.models_pill = Pill("Catalogue intégré", "muted", "cpu")
        head.addWidget(self.models_pill)
        models_card.add(head)
        models_card.add(muted("Modèle de chat utilisé par le Studio IA pour concevoir les plans de serveurs. La liste peut être actualisée depuis l'API (elle contient aussi les modèles du mode hors ligne)."))
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model_combo.setMinimumHeight(36)
        self.model_combo.setMinimumWidth(300)
        self.model_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if self.model_combo.lineEdit() is not None:
            self.model_combo.lineEdit().setPlaceholderText("Identifiant du modèle (ex. z-ai/glm-5.3-flash)")
        self.apply_model_btn = btn("Appliquer", "check", "primary", on_click=self._apply_model)
        self.refresh_models_btn = btn("Actualiser la liste", "refresh", "soft", on_click=self._refresh_models,
                                      tooltip="Récupère la liste des modèles depuis l'API NVIDIA (clé requise).")
        models_card.add(row(self.model_combo, self.apply_model_btn, self.refresh_models_btn, spacing=8))
        self.current_model_pill = Pill("Actif : —", "accent", "check")
        self.models_date_lbl = small("Dernière actualisation : jamais", wrap=False)
        models_card.add(row(
            self.current_model_pill, self.models_date_lbl, None,
            btn("Voir le catalogue NVIDIA", "external", "link", size="sm", on_click=lambda: open_url(_MODELS_CATALOG_URL)),
            spacing=10,
        ))
        sa.add(models_card)

        # --- Paramètres de génération
        gen_card = Card(padding=18, spacing=10)
        gen_card.add(self._card_head("sliders", COLORS["amber"], "Paramètres de génération"))
        gen_card.add(muted("Réglages par défaut envoyés au modèle lors de la génération d'un plan. Une température basse donne des plans plus stables et plus prévisibles."))
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 1.0)
        self.temp_spin.setDecimals(2)
        self.temp_spin.setSingleStep(0.05)
        self.temp_spin.setFixedWidth(130)
        self.temp_spin.setMinimumHeight(36)
        self.top_p_spin = QDoubleSpinBox()
        self.top_p_spin.setRange(0.10, 1.0)
        self.top_p_spin.setDecimals(2)
        self.top_p_spin.setSingleStep(0.05)
        self.top_p_spin.setFixedWidth(130)
        self.top_p_spin.setMinimumHeight(36)
        self.max_tokens_spin = QSpinBox()
        self.max_tokens_spin.setRange(256, 32000)
        self.max_tokens_spin.setSingleStep(256)
        self.max_tokens_spin.setFixedWidth(150)
        self.max_tokens_spin.setMinimumHeight(36)
        self.max_tokens_spin.setSuffix(" jetons")
        spins_row = QHBoxLayout()
        spins_row.setSpacing(16)
        spins_row.addWidget(self._spin_field("Température", self.temp_spin, "0,00 = stable · 1,00 = créatif"))
        spins_row.addWidget(self._spin_field("Top-p", self.top_p_spin, "Diversité cumulée de la génération"))
        spins_row.addWidget(self._spin_field("Limite de jetons", self.max_tokens_spin, "Longueur maximale de la réponse"))
        spins_row.addStretch(1)
        gen_card.add(spins_row)
        gen_card.add(row(
            btn("Enregistrer les paramètres", "save", "primary", on_click=self._save_generation),
            btn("Valeurs par défaut", "undo", "ghost", on_click=self._reset_generation),
            None,
            spacing=8,
        ))
        sa.add(gen_card)

        # --- Images
        img_card = Card(padding=18, spacing=10)
        head = self._card_head("image", COLORS["green"], "Génération d'images")
        self.image_model_pill = Pill("—", "muted", "image")
        head.addWidget(self.image_model_pill)
        img_card.add(head)
        img_card.add(muted("Modèle et point de terminaison utilisés par la page Graphismes (FLUX.1 schnell, FLUX.1 dev, Stable Diffusion XL)."))
        self.image_model_combo = QComboBox()
        self.image_model_combo.setMinimumHeight(36)
        self.image_model_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        img_card.add(self._field_lbl("Modèle d'image"))
        img_card.add(self.image_model_combo)
        img_card.add(self._field_lbl("URL de base de l'API d'images"))
        self.image_url_edit = QLineEdit()
        self.image_url_edit.setPlaceholderText(DEFAULT_IMAGE_BASE_URL)
        self.image_url_edit.setMinimumHeight(36)
        self.image_url_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        img_card.add(row(
            self.image_url_edit,
            btn("Enregistrer", "save", on_click=self._save_image_settings),
            spacing=8,
        ))
        sa.add(img_card)
        sa.add(None)
        return sa

    # -------------------------------------------------------------- Général
    def _build_general_tab(self) -> ScrollArea:
        sa = ScrollArea(spacing=14)
        card = Card(padding=18, spacing=12)
        card.add(self._card_head("sliders", COLORS["accent"], "Interface et confirmations"))
        self._switch_widgets: dict[str, Switch] = {}
        items = [
            ("animations", "Animations de l'interface", "Transition en fondu lors du changement de page."),
            ("confirm_sensitive", "Confirmer les actions sensibles",
             "Demande une confirmation avant d'accorder une permission sensible (Administrateur, Gérer le serveur, Bannir…). Les suppressions, restaurations et déploiements demandent toujours confirmation."),
            ("invite_admin", "Lien d'invitation administrateur par défaut",
             "Génère les liens d'invitation des bots avec la permission Administrateur (plus simple, moins restrictif). "
             "Désactivez cette option pour utiliser uniquement les permissions minimales recommandées."),
            ("windows_notifications", "Alertes Windows",
             "Notification Windows (zone de notification) quand un bot hébergé sur le VPS se déconnecte ou tombe en erreur, "
             "et quand un nouveau ticket, avertissement ou sanction est synchronisé. Les alertes s'affichent quand la "
             "fenêtre NX-DisBuild n'est pas active."),
            ("check_updates", "Vérifier les mises à jour au démarrage",
             "Interroge GitHub Releases au lancement de l'application et signale une nouvelle version publiée de "
             "NX-DisBuild (pastille dans la barre supérieure et carte « Mises à jour » dans Données & à propos)."),
        ]
        for idx, (key, title, desc) in enumerate(items):
            if idx > 0:
                card.add(HLine())
            sw = Switch(False)
            sw.toggled.connect(lambda checked, k=key, t=title: self._toggle_setting(k, t, checked))
            self._switch_widgets[key] = sw
            line = QWidget()
            hl = QHBoxLayout(line)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(12)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(label(title, size=13, weight=600))
            d = small(desc)
            d.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            col.addWidget(d)
            hl.addLayout(col, 1)
            hl.addWidget(sw, 0, Qt.AlignmentFlag.AlignVCenter)
            card.add(line)
        sa.add(card)

        folders = Card(padding=18, spacing=10)
        folders.add(self._card_head("folder", COLORS["amber"], "Dossiers de l'application"))
        folders.add(muted("Les données de NX-DisBuild sont stockées localement sur ce poste, dans votre dossier utilisateur Windows."))
        dir_lbl = label(str(paths.data_root()), name="mono", wrap=True, selectable=True)
        dir_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        folders.add(dir_lbl)
        folders.add(row(
            btn("Ouvrir le dossier des données", "folder", on_click=lambda: self._open_path(paths.data_root())),
            btn("Ouvrir le dossier des journaux", "file", "ghost", on_click=lambda: self._open_path(paths.logs_dir())),
            None,
            spacing=8,
        ))
        sa.add(folders)
        sa.add(None)
        return sa

    # -------------------------------------------------------------- Sécurité
    def _bullet(self, text: str, icon_name: str = "check", color: str = "#74E08E") -> QWidget:
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(9)
        ic = QLabel()
        ic.setPixmap(pixmap(icon_name, color, 14))
        ic.setFixedSize(17, 17)
        hl.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        lbl = label(text, wrap=True, size=12.5, color=COLORS["text2"])
        lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        hl.addWidget(lbl, 1)
        return w

    def _secret_row(self, title: str, desc: Any, pill: Pill) -> QWidget:
        w = QWidget()
        hl = QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, size=13, weight=600))
        if isinstance(desc, QWidget):
            col.addWidget(desc)
        else:
            d = small(str(desc))
            d.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            col.addWidget(d)
        hl.addLayout(col, 1)
        hl.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
        return w

    def _build_security_tab(self) -> ScrollArea:
        sa = ScrollArea(spacing=14)

        vault_card = Card(padding=18, spacing=12)
        head = self._card_head("lock", COLORS["green"], "Coffre Windows")
        self.vault_pill = Pill("Coffre : —", "muted", "lock")
        head.addWidget(self.vault_pill)
        vault_card.add(head)
        self.vault_desc = muted("")
        self.vault_desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        vault_card.add(self.vault_desc)
        vault_card.add(HLine())
        for text in (
            "La clé API NVIDIA et les jetons de bots sont chiffrés et conservés dans le Gestionnaire d'identification Windows.",
            "Aucun secret n'est écrit dans la base SQLite, les sauvegardes, les exports ou les fichiers de configuration.",
            "Les journaux sont filtrés : clés et jetons sont masqués avant toute écriture.",
            "NX-DisBuild ne demande jamais le mot de passe Discord ni le jeton de votre compte personnel. Seuls des jetons de bots (portail développeur Discord) sont utilisés.",
            "Les clés et jetons sont masqués dans l'interface et ne sont jamais réaffichés après enregistrement.",
            "Les actions sensibles (déploiement, suppression, restauration, révocation) demandent une confirmation.",
        ):
            vault_card.add(self._bullet(text))
        sa.add(vault_card)

        secrets_card = Card(padding=18, spacing=12)
        secrets_card.add(self._card_head("key", COLORS["accent"], "Secrets enregistrés"))
        self.secret_key_pill = Pill("—", "muted")
        self.secret_bots_pill = Pill("—", "muted")
        self.secret_bots_desc = small("", wrap=True)
        secrets_card.add(self._secret_row("Clé API NVIDIA", "Utilisée par le Studio IA et la génération d'images.", self.secret_key_pill))
        secrets_card.add(HLine())
        secrets_card.add(self._secret_row("Jetons de bots Discord", self.secret_bots_desc, self.secret_bots_pill))
        sa.add(secrets_card)

        adv_card = Card(padding=18, spacing=10)
        adv_card.add(self._card_head("shield", COLORS["amber"], "Bonnes pratiques"))
        for text in (
            "Ne partagez jamais votre clé API NVIDIA. En cas de fuite, révoquez-la immédiatement sur build.nvidia.com, puis enregistrez-en une nouvelle ici.",
            "Pour un bot Discord, activez uniquement les intents nécessaires (Server Members et Message Content) et réinitialisez le jeton (Reset Token) s'il a été exposé.",
            "Le bot n'agit que sur les serveurs où il a été invité, dans la limite de ses permissions Discord.",
        ):
            adv_card.add(self._bullet(text, icon_name="info", color=COLORS["amber"]))
        sa.add(adv_card)
        sa.add(None)
        return sa

    # ------------------------------------------------------- Données & à propos
    def _build_data_tab(self) -> ScrollArea:
        sa = ScrollArea(spacing=14)

        paths_card = Card(padding=18, spacing=10)
        paths_card.add(self._card_head("folder", COLORS["amber"], "Emplacements des données"))
        self._size_labels: dict[str, Pill] = {}
        specs: list[tuple[str, str, Path, bool]] = [
            ("data", "Dossier des données", paths.data_root(), True),
            ("db", "Base SQLite", paths.db_path(), False),
            ("backups", "Sauvegardes", paths.backups_dir(), True),
            ("images", "Images générées", paths.images_dir(), True),
            ("logs", "Journaux", paths.logs_dir(), True),
        ]
        for idx, (key, title, path, is_dir) in enumerate(specs):
            if idx > 0:
                paths_card.add(HLine())
            pill = Pill("—", "muted", "archive")
            self._size_labels[key] = pill
            line = QWidget()
            hl = QHBoxLayout(line)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(10)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(label(title, size=13, weight=600))
            pth = label(str(path), name="mono", wrap=True, selectable=True)
            pth.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            col.addWidget(pth)
            hl.addLayout(col, 1)
            hl.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
            target = path if is_dir else path.parent
            hl.addWidget(icon_button(
                "folder", "Ouvrir dans l'Explorateur", variant="ghost", size=30, icon_size=15,
                on_click=lambda checked=False, t=target: self._open_path(t),
            ))
            paths_card.add(line)
        sa.add(paths_card)

        stats_card = Card(padding=18, spacing=10)
        stats_card.add(self._card_head("dashboard", COLORS["accent"], "Statistiques de l'application"))
        flow_host = QWidget()
        self._stats_flow = FlowLayout(flow_host, margin=0, h_spacing=8, v_spacing=8)
        stats_card.add(flow_host)
        sa.add(stats_card)

        maint_card = Card(padding=18, spacing=10)
        maint_card.add(self._card_head("refresh", COLORS["red"], "Maintenance"))
        maint_card.add(muted(
            "Réinitialise l'URL de l'API, le modèle de chat, la température, le top-p, la limite de jetons ainsi que le "
            "modèle et l'URL des images aux valeurs par défaut. La clé API enregistrée n'est pas supprimée."
        ))
        maint_card.add(row(
            btn("Réinitialiser les réglages IA", "undo", "danger", on_click=self._reset_ai_settings),
            None,
        ))
        sa.add(maint_card)

        updates_card = Card(padding=18, spacing=10)
        updates_card.add(self._card_head("download", COLORS["accent"], "Mises à jour de NX-DisBuild"))
        updates_card.add(muted(
            "NX-DisBuild interroge GitHub Releases pour savoir si une nouvelle version est publiée. Quand une version "
            "est disponible, le bouton ouvre sa page GitHub où l'exécutable Windows se télécharge."
        ))
        self._update_pill = Pill(f"Version {paths.APP_VERSION}", "muted", "info")
        updates_card.add(row(self._update_pill, None))
        self._update_detail = small("")
        self._update_detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        updates_card.add(self._update_detail)
        self._update_download_btn = btn("Télécharger la mise à jour", "download", "primary", on_click=self._open_update_page)
        self._update_check_btn = btn("Vérifier les mises à jour", "refresh", "soft", on_click=self._check_updates)
        self._update_download_btn.hide()
        updates_card.add(row(self._update_download_btn, self._update_check_btn, None, spacing=8))
        sa.add(updates_card)

        about_card = Card(padding=20, spacing=10)
        head = QWidget()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(56))
        logo.setFixedSize(58, 58)
        hl.addWidget(logo)
        tv = QVBoxLayout()
        tv.setSpacing(2)
        tv.addWidget(h2("NX-DisBuild"))
        tv.addWidget(label(f"Version {paths.APP_VERSION} · {paths.APP_PUBLISHER}", size=12.5, color=COLORS["text2"]))
        hl.addLayout(tv)
        hl.addStretch(1)
        about_card.add(head)
        desc = muted(
            f"{paths.APP_TAGLINE}. Concevez, personnalisez et déployez des serveurs Discord complets (rôles, salons, "
            "permissions, tickets, modération) avec l'intelligence artificielle NVIDIA, puis faites-les vivre grâce à vos bots Discord."
        )
        desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        about_card.add(desc)
        pills = QHBoxLayout()
        pills.setSpacing(6)
        for text, kind, icn in (
            ("Python + PySide6", "muted", "cpu"),
            ("API NVIDIA NIM", "accent", "sparkles"),
            ("API Discord (bots)", "purple", "bot"),
            ("SQLite", "cyan", "archive"),
            ("Coffre Windows", "ok", "lock"),
        ):
            pills.addWidget(Pill(text, kind, icn))
        pills.addStretch(1)
        about_card.add(pills)
        cr = small("© 2026 NX Studio — Tous droits réservés. NX-DisBuild n'est pas affilié à Discord Inc. ni à NVIDIA Corporation.")
        cr.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        about_card.add(cr)
        sa.add(about_card)
        sa.add(None)
        return sa

    # =====================================================================
    # Chargement / rafraîchissement
    # =====================================================================
    def _reload_model_combo(self) -> None:
        st = self.ctx.settings
        combo = self.model_combo
        combo.blockSignals(True)
        combo.clear()
        models = st.available_models()
        combo.addItems(models)
        cur = st.model
        idx = combo.findText(cur)
        if idx < 0:
            combo.addItem(cur)
            idx = combo.count() - 1
        combo.setCurrentIndex(max(0, idx))
        if combo.lineEdit() is not None:
            combo.lineEdit().setText(cur)
        combo.blockSignals(False)

    def _reload_image_combo(self) -> None:
        st = self.ctx.settings
        combo = self.image_model_combo
        combo.blockSignals(True)
        combo.clear()
        for info in IMAGE_MODELS:
            combo.addItem(info["label"], info["id"])
        cur = st.image_model
        idx = combo.findData(cur)
        if idx < 0:
            combo.addItem(f"{cur} (personnalisé)", cur)
            idx = combo.count() - 1
        combo.setCurrentIndex(max(0, idx))
        combo.blockSignals(False)

    def _load_form_fields(self) -> None:
        """Recharge les champs des onglets depuis les paramètres enregistrés."""
        self._loading = True
        try:
            st = self.ctx.settings
            self.url_edit.setText(st.api_url)
            self._reload_model_combo()
            self.temp_spin.setValue(max(0.0, min(1.0, float(st.temperature))))
            self.top_p_spin.setValue(max(0.1, min(1.0, float(st.top_p))))
            self.max_tokens_spin.setValue(max(256, min(32000, int(st.max_tokens))))
            self._reload_image_combo()
            self.image_url_edit.setText(st.image_base_url)
            for key, sw in self._switch_widgets.items():
                sw.blockSignals(True)
                sw.setChecked(bool(st.get(key, True)))
                sw.blockSignals(False)
        finally:
            self._loading = False

    def _refresh_dynamic(self) -> None:
        """Met à jour les pastilles d'état, la sécurité et les statistiques."""
        try:
            self._refresh_ai_state()
            self._refresh_security_tab()
            self._refresh_data_tab()
        except Exception:
            pass

    def _refresh_ai_state(self) -> None:
        has_key = self.ctx.has_nvidia_key()
        if has_key:
            self.key_pill.set("Clé enregistrée dans le coffre Windows", "ok", "check")
        else:
            self.key_pill.set("Aucune clé enregistrée", "warn", "warning")
        self.delete_key_btn.setEnabled(has_key)
        st = self.ctx.settings
        model = st.model
        short = model if len(model) <= 48 else model[:46] + "…"
        self.current_model_pill.set(f"Actif : {short}", "accent", "check")
        self.current_model_pill.setToolTip(model)
        cached = [m for m in (st.get("nvidia_models_cache") or []) if isinstance(m, str) and m.strip()]
        if cached:
            self.models_pill.set(f"Catalogue : {len(cached)} modèle{'s' if len(cached) > 1 else ''}", "muted", "cpu")
        else:
            self.models_pill.set("Catalogue intégré", "muted", "cpu")
        fetched = st.get("nvidia_models_fetched_at")
        self.models_date_lbl.setText(f"Dernière actualisation : {human_datetime(fetched) if fetched else 'jamais'}")
        img = st.image_model
        img_short = img if len(img) <= 42 else img[:40] + "…"
        self.image_model_pill.set(f"Actif : {img_short}", "muted", "image")
        self.image_model_pill.setToolTip(img)

    def _refresh_security_tab(self) -> None:
        vault = self.ctx.vault
        if vault.available:
            self.vault_pill.set(f"Coffre actif : {vault.backend_label}", "ok", "lock")
            self.vault_desc.setText(
                f"Coffre détecté : {vault.backend_label}. Les secrets sont protégés par Windows pour votre compte utilisateur."
            )
        else:
            self.vault_pill.set("Coffre indisponible", "err", "x")
            self.vault_desc.setText(
                "Aucun coffre sécurisé n'est disponible sur ce poste : l'enregistrement des clés API et des jetons de bots est impossible."
            )
        if self.ctx.has_nvidia_key():
            self.secret_key_pill.set("Enregistrée", "ok", "check")
        else:
            self.secret_key_pill.set("Absente", "muted", "minus")
        try:
            bots = self.ctx.db.list_bots()
        except Exception:
            bots = []
        with_token = 0
        for b in bots:
            ref = b.get("token_ref")
            if ref and vault.has_secret(ref):
                with_token += 1
        if with_token:
            self.secret_bots_pill.set(f"{with_token} jeton{'s' if with_token > 1 else ''} enregistré{'s' if with_token > 1 else ''}", "ok", "check")
        else:
            self.secret_bots_pill.set("Aucun jeton enregistré", "muted", "minus")
        self.secret_bots_desc.setText(
            f"{len(bots)} bot{'s' if len(bots) > 1 else ''} configuré{'s' if len(bots) > 1 else ''} — "
            f"{with_token} avec un jeton dans le coffre Windows."
        )

    def _stat_tile(self, value: Any, text: str) -> QFrame:
        f = QFrame()
        f.setObjectName("inset")
        hl = QHBoxLayout(f)
        hl.setContentsMargins(12, 7, 12, 7)
        hl.setSpacing(7)
        val = QLabel(str(value))
        val.setStyleSheet("font-size: 16px; font-weight: 700; color: #F2F4F8;")
        hl.addWidget(val)
        hl.addWidget(label(text, size=12, color=COLORS["text2"], wrap=False))
        return f

    def _refresh_data_tab(self) -> None:
        if not hasattr(self, "_size_labels"):
            return
        for key, path in (("data", paths.data_root()),):
            self._size_labels[key].set(format_bytes(_dir_size(path)), "muted", "archive")
        dbp = paths.db_path()
        try:
            db_size = dbp.stat().st_size if dbp.exists() else 0
        except OSError:
            db_size = 0
        self._size_labels["db"].set(format_bytes(db_size), "muted", "archive")
        self._size_labels["backups"].set(format_bytes(_dir_size(paths.backups_dir())), "muted", "archive")
        self._size_labels["images"].set(format_bytes(_dir_size(paths.images_dir())), "muted", "archive")
        self._size_labels["logs"].set(format_bytes(_dir_size(paths.logs_dir())), "muted", "archive")
        try:
            stats = self.ctx.db.stats()
        except Exception:
            stats = {}
        clear_layout(self._stats_flow)
        for key, text in (
            ("servers", "Serveurs"), ("backups", "Sauvegardes"), ("generations", "Générations IA"),
            ("images", "Images"), ("bots", "Bots"), ("tickets", "Tickets"),
            ("warnings", "Avertissements"), ("sanctions", "Sanctions"), ("operations", "Opérations"),
        ):
            self._stats_flow.addWidget(self._stat_tile(stats.get(key, 0), text))
        self.refresh_update_ui()

    # =====================================================================
    # Actions
    # =====================================================================
    def _open_path(self, path: Any) -> None:
        try:
            open_in_explorer(path)
        except Exception as exc:
            self.main.toast(f"Ouverture impossible : {exc}", "error")

    # --- mises à jour
    def refresh_update_ui(self) -> None:
        """Affiche l'état de la vérification des mises à jour (dernière version publiée sur GitHub)."""
        if not hasattr(self, "_update_pill"):
            return
        info = getattr(self.main, "update_state", None)
        info = info if isinstance(info, dict) else {}
        phase = str(info.get("state") or "idle")
        current = str(info.get("current") or paths.APP_VERSION)
        version = str(info.get("version") or "").strip()
        detail = ""
        if phase == "checking":
            self._update_pill.set("Vérification…", "accent", "refresh")
            detail = "Recherche de la dernière version publiée sur GitHub…"
            self._update_download_btn.hide()
            self._update_check_btn.setEnabled(False)
        else:
            self._update_check_btn.setEnabled(True)
            if phase == "done" and info.get("available"):
                self._update_pill.set(f"Version {version} disponible", "warn", "download")
                detail = f"Version installée : {current}. Dernière version publiée sur GitHub : {version}"
                published = info.get("published_at")
                if published:
                    detail += f" ({human_datetime(str(published))})"
                detail += "."
                notes = " ".join(str(info.get("notes") or "").split())
                if notes:
                    detail += f"\nNouveautés : {notes[:500]}{'…' if len(notes) > 500 else ''}"
                self._update_download_btn.show()
            elif phase == "done":
                self._update_pill.set(f"À jour · version {current}", "ok", "check")
                detail = f"Version installée : {current}. Aucune version plus récente n'est publiée sur GitHub."
                self._update_download_btn.hide()
            elif phase == "error":
                error = str(info.get("error") or "erreur inconnue")
                if info.get("available") and version:
                    # Une version plus récente est déjà connue : le téléchargement reste proposé.
                    self._update_pill.set(f"Version {version} disponible", "warn", "download")
                    detail = (f"Version installée : {current}. Dernière version publiée sur GitHub : {version}.\n"
                              f"La dernière vérification a échoué : {error}")
                    self._update_download_btn.show()
                elif "Aucune version" in error:
                    self._update_pill.set("Aucune version publiée", "muted", "info")
                    detail = f"{error} Version installée : {current}."
                    self._update_download_btn.hide()
                else:
                    self._update_pill.set("Vérification impossible", "warn", "warning")
                    detail = f"{error} Version installée : {current}."
                    self._update_download_btn.hide()
            else:
                self._update_pill.set(f"Version {current}", "muted", "info")
                try:
                    auto = bool(self.ctx.settings.get("check_updates", True))
                except Exception:
                    auto = True
                if auto:
                    detail = ("La vérification est lancée automatiquement au démarrage de l'application. "
                              "Cliquez sur « Vérifier les mises à jour » pour la lancer maintenant.")
                else:
                    detail = ("La vérification automatique au démarrage est désactivée (onglet Général). "
                              "Cliquez sur « Vérifier les mises à jour » pour rechercher une nouvelle version.")
                self._update_download_btn.hide()
        checked = info.get("checked_at")
        if phase in ("done", "error") and checked:
            detail = (detail + "\n" if detail else "") + f"Dernière vérification : {human_datetime(str(checked))}."
        self._update_detail.setText(detail)
        self._update_detail.setVisible(bool(detail))

    def _check_updates(self) -> None:
        try:
            self.main.check_for_updates(manual=True)
        except Exception as exc:
            self.main.toast(f"Vérification impossible : {exc}", "error")
        self.refresh_update_ui()

    def _open_update_page(self) -> None:
        try:
            self.main.open_release_page()
        except Exception as exc:
            self.main.toast(f"Ouverture impossible : {exc}", "error")

    # --- workers
    def _run_worker(self, fn: Callable[..., Any], *args: Any, on_done: Callable[[Any], None] | None = None,
                    on_failed: Callable[[str], None] | None = None) -> FnWorker:
        worker = FnWorker(fn, *args, parent=self)
        self._workers.append(worker)

        def _cleanup() -> None:
            if worker in self._workers:
                self._workers.remove(worker)
            worker.deleteLater()

        def _done(result: Any) -> None:
            _cleanup()
            if on_done is not None:
                try:
                    on_done(result)
                except Exception as exc:
                    self.main.toast(f"Erreur interne : {exc}", "error")

        def _failed(message: str) -> None:
            _cleanup()
            if on_failed is not None:
                try:
                    on_failed(message or "erreur inconnue")
                except Exception as exc:
                    self.main.toast(f"Erreur interne : {exc}", "error")

        worker.done.connect(_done)
        worker.failed.connect(_failed)
        worker.start()
        return worker

    # --- clé API
    def _save_key(self) -> None:
        value = self.key_edit.text().strip()
        if not value:
            self.main.toast("Saisissez une clé API NVIDIA avant d'enregistrer.", "warning")
            self.key_edit.setFocus()
            return
        if any(c.isspace() for c in value):
            self.main.toast("La clé API ne doit contenir aucun espace.", "warning")
            return
        try:
            self.ctx.set_nvidia_key(value)
        except Exception as exc:
            self.main.toast(f"Enregistrement impossible : {exc}", "error")
            return
        self.key_edit.clear()
        try:
            self.ctx.log("securite", "Clé API NVIDIA enregistrée", "Coffre Windows", "success")
        except Exception:
            pass
        self._refresh_dynamic()
        self.main.toast("Clé API NVIDIA enregistrée dans le coffre Windows. Elle ne sera plus jamais affichée.", "success")

    def _delete_key(self) -> None:
        if not self.ctx.has_nvidia_key():
            self.main.toast("Aucune clé API NVIDIA n'est enregistrée.", "info")
            return
        if not confirm(
            self.window(), "Supprimer la clé API NVIDIA",
            "La clé API sera effacée du coffre Windows. Le Studio IA et la génération d'images ne fonctionneront plus "
            "jusqu'à l'enregistrement d'une nouvelle clé.",
            confirm_label="Supprimer la clé", danger=True, icon_name="trash",
        ):
            return
        try:
            self.ctx.delete_nvidia_key()
            self.ctx.log("securite", "Clé API NVIDIA supprimée", "Coffre Windows", "success")
        except Exception as exc:
            self.main.toast(f"Suppression impossible : {exc}", "error")
            return
        self._refresh_dynamic()
        self.main.toast("Clé API NVIDIA supprimée du coffre Windows.", "success")

    # --- URL de l'API
    def _save_url(self, silent: bool = False) -> None:
        raw = (self.url_edit.text() or "").strip()
        url = normalize_base_url(raw)
        if not (url.startswith("http://") or url.startswith("https://")):
            self.main.toast("L'URL de l'API doit commencer par http:// ou https://.", "warning")
            return
        self.ctx.settings.set("nvidia_api_url", url)
        self.url_edit.setText(url)
        try:
            self.ctx.log("ia", "URL de l'API NVIDIA modifiée", url, "info")
        except Exception:
            pass
        self.ctx.notify("nvidia")
        self._refresh_dynamic()
        if not silent:
            self.main.toast("URL de l'API NVIDIA enregistrée.", "success")

    def _reset_url(self) -> None:
        self.url_edit.setText(DEFAULT_NVIDIA_API_URL)
        self._save_url(silent=True)
        self.main.toast("URL de l'API NVIDIA réinitialisée.", "success")

    # --- test de connexion
    def _test_connection(self) -> None:
        if self._busy_test:
            return
        if not self.ctx.has_nvidia_key():
            alert(
                self.window(), "Clé API requise",
                "Enregistrez d'abord votre clé API NVIDIA dans la section « Clé API NVIDIA », puis relancez le test.",
                kind="warning",
            )
            return
        model = self.model_combo.currentText().strip() or None
        self._busy_test = True
        self.test_btn.setEnabled(False)
        self.test_btn.setText("Test en cours…")
        self.conn_pill.set("Test en cours…", "accent", "clock")
        self.test_result.setText("Connexion à l'API NVIDIA en cours (liste des modèles puis mini-génération)…")

        def done(report: Any) -> None:
            self._busy_test = False
            self.test_btn.setEnabled(True)
            self.test_btn.setText("Tester la connexion")
            self._on_test_done(report if isinstance(report, dict) else {})

        def failed(message: str) -> None:
            self._busy_test = False
            self.test_btn.setEnabled(True)
            self.test_btn.setText("Tester la connexion")
            self.conn_pill.set("Échec du test", "err", "x")
            self.test_result.setText(f"Échec du test de connexion : {message}")
            self.main.toast("Le test de connexion à l'API NVIDIA a échoué.", "error")

        self._run_worker(test_nvidia_connection, self.ctx, model, on_done=done, on_failed=failed)

    def _on_test_done(self, report: dict[str, Any]) -> None:
        if not report.get("ok"):
            self.conn_pill.set("Échec du test", "err", "x")
            err = report.get("error") or "réponse inattendue de l'API."
            self.test_result.setText(f"Échec du test de connexion : {err}")
            return
        latency = int(report.get("latency_ms") or 0)
        tested = str(report.get("model_tested") or "—")
        reply = str(report.get("reply") or "").strip()
        models = [m for m in (report.get("models") or []) if isinstance(m, str) and m.strip()]
        if models:
            self.ctx.settings.set("nvidia_models_cache", models)
            self.ctx.settings.set("nvidia_models_fetched_at", now_iso())
            self._reload_model_combo()
        lines = ["Connexion réussie à l'API NVIDIA."]
        lines.append(f"Modèle testé : {tested}" + (f" — réponse : « {reply[:60]} »" if reply else ""))
        lines.append(f"Latence : {latency} ms · {len(models)} modèle{'s' if len(models) > 1 else ''} disponible{'s' if len(models) > 1 else ''}.")
        self.test_result.setText("\n".join(lines))
        self.conn_pill.set("Connexion réussie", "ok", "check")
        self._refresh_dynamic()
        self.ctx.notify("nvidia")
        self.main.toast("Connexion à l'API NVIDIA vérifiée avec succès.", "success")

    # --- catalogue de modèles
    def _refresh_models(self) -> None:
        if self._busy_models:
            return
        if not self.ctx.has_nvidia_key():
            alert(
                self.window(), "Clé API requise",
                "Enregistrez d'abord votre clé API NVIDIA dans la section « Clé API NVIDIA », puis actualisez la liste des modèles.",
                kind="warning",
            )
            return
        self._busy_models = True
        self.refresh_models_btn.setEnabled(False)
        self.refresh_models_btn.setText("Actualisation…")

        def done(models_result: Any) -> None:
            self._busy_models = False
            self.refresh_models_btn.setEnabled(True)
            self.refresh_models_btn.setText("Actualiser la liste")
            models = [m for m in (models_result or []) if isinstance(m, str) and m.strip()]
            if not models:
                self.main.toast("L'API NVIDIA n'a retourné aucun modèle de chat.", "warning")
                return
            self.ctx.settings.set("nvidia_models_cache", models)
            self.ctx.settings.set("nvidia_models_fetched_at", now_iso())
            self._reload_model_combo()
            self._refresh_dynamic()
            try:
                self.ctx.log("ia", "Catalogue de modèles actualisé", "API NVIDIA", "success", {"modeles": len(models)})
            except Exception:
                pass
            self.ctx.notify("nvidia")
            self.main.toast(f"{len(models)} modèle{'s' if len(models) > 1 else ''} récupéré{'s' if len(models) > 1 else ''} depuis l'API NVIDIA.", "success")

        def failed(message: str) -> None:
            self._busy_models = False
            self.refresh_models_btn.setEnabled(True)
            self.refresh_models_btn.setText("Actualiser la liste")
            self.main.toast(f"Actualisation impossible : {message[:220]}", "error")

        self._run_worker(fetch_nvidia_models, self.ctx, on_done=done, on_failed=failed)

    def _apply_model(self) -> None:
        text = self.model_combo.currentText().strip()
        if not text:
            self.main.toast("Sélectionnez ou saisissez un identifiant de modèle.", "warning")
            return
        self.ctx.settings.set("nvidia_model", text)
        try:
            self.ctx.log("ia", "Modèle NVIDIA sélectionné", text, "info")
        except Exception:
            pass
        self.ctx.notify("nvidia")
        self._refresh_dynamic()
        self.main.toast(f"Modèle « {text} » sélectionné pour les générations.", "success")

    # --- paramètres de génération
    def _save_generation(self) -> None:
        self.ctx.settings.update(
            nvidia_temperature=round(float(self.temp_spin.value()), 2),
            nvidia_top_p=round(float(self.top_p_spin.value()), 2),
            nvidia_max_tokens=int(self.max_tokens_spin.value()),
        )
        try:
            self.ctx.log("ia", "Paramètres de génération enregistrés", "", "info", {
                "temperature": round(float(self.temp_spin.value()), 2),
                "top_p": round(float(self.top_p_spin.value()), 2),
                "max_tokens": int(self.max_tokens_spin.value()),
            })
        except Exception:
            pass
        self.ctx.notify("nvidia")
        self.main.toast("Paramètres de génération enregistrés.", "success")

    def _reset_generation(self) -> None:
        from core.settings import DEFAULTS
        self.temp_spin.setValue(float(DEFAULTS["nvidia_temperature"]))
        self.top_p_spin.setValue(float(DEFAULTS["nvidia_top_p"]))
        self.max_tokens_spin.setValue(int(DEFAULTS["nvidia_max_tokens"]))
        self._save_generation()

    # --- paramètres d'images
    def _save_image_settings(self) -> None:
        model_id = str(self.image_model_combo.currentData() or self.image_model_combo.currentText() or "").strip()
        url = (self.image_url_edit.text() or "").strip().rstrip("/") or DEFAULT_IMAGE_BASE_URL
        if not (url.startswith("http://") or url.startswith("https://")):
            self.main.toast("L'URL de l'API d'images doit commencer par http:// ou https://.", "warning")
            return
        if not model_id:
            self.main.toast("Sélectionnez un modèle de génération d'images.", "warning")
            return
        self.ctx.settings.update(nvidia_image_model=model_id, nvidia_image_base_url=url)
        self.image_url_edit.setText(url)
        try:
            self.ctx.log("ia", "Paramètres d'images enregistrés", model_id, "info", {"url": url})
        except Exception:
            pass
        self.ctx.notify("nvidia")
        self._refresh_dynamic()
        self.main.toast("Paramètres de génération d'images enregistrés.", "success")

    # --- interrupteurs généraux
    def _toggle_setting(self, key: str, title: str, checked: bool) -> None:
        if self._loading:
            return
        try:
            self.ctx.settings.set(key, bool(checked))
        except Exception as exc:
            self.main.toast(f"Enregistrement impossible : {exc}", "error")
            return
        self.main.toast(f"« {title} » : {'activé' if checked else 'désactivé'}.", "success")

    # --- maintenance
    def _reset_ai_settings(self) -> None:
        if not confirm(
            self.window(), "Réinitialiser les réglages IA",
            "L'URL de l'API, le modèle de chat, la température, le top-p, la limite de jetons ainsi que le modèle et "
            "l'URL des images seront remis aux valeurs par défaut. Votre clé API enregistrée est conservée.",
            confirm_label="Réinitialiser", danger=True, icon_name="undo",
        ):
            return
        self.ctx.settings.reset_ai()
        try:
            self.ctx.log("system", "Réglages IA réinitialisés", "", "info")
        except Exception:
            pass
        self._load_form_fields()
        self._refresh_dynamic()
        self.ctx.notify("nvidia")
        self.main.toast("Réglages IA réinitialisés aux valeurs par défaut.", "success")

    # =====================================================================
    # Navigation et hooks
    # =====================================================================
    def _select_tab(self, key: str) -> None:
        if key not in self._tab_index:
            return
        self.stack.setCurrentIndex(self._tab_index[key])
        b = self._tab_buttons[key]
        if not b.isChecked():
            b.setChecked(True)
        if key == "data":
            self._refresh_data_tab()
        elif key == "security":
            self._refresh_security_tab()

    def on_show(self, section: str | None = None, **kwargs: Any) -> None:
        if section and str(section) in self._tab_index:
            self._select_tab(str(section))
        if not self._busy_test and not self._busy_models:
            self._load_form_fields()
        self._refresh_dynamic()

    def on_topic(self, topic: str) -> None:
        if topic in ("vault", "nvidia"):
            self._refresh_dynamic()
        elif topic in ("operations", "servers", "backups", "generations", "images", "tickets", "warnings", "sanctions"):
            self._refresh_data_tab()
        elif topic == "bots":
            self._refresh_security_tab()
            self._refresh_data_tab()

    def on_close(self) -> None:
        for w in list(self._workers):
            try:
                w.cancel()
            except Exception:
                pass
        for w in list(self._workers):
            try:
                if w.isRunning():
                    w.wait(1500)
            except Exception:
                pass
