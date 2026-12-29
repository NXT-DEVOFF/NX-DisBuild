"""Page « Générateur graphique » : logos, icônes, bannières et visuels (IA NVIDIA NIM ou générateur local)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLineEdit, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from ai.image_client import IMAGE_MODELS
from core import paths
from core.plan import clone_plan
from core.utils import human_datetime, open_in_explorer
from generators.image_specs import IMAGE_KINDS, IMAGE_STYLES, LOCAL_EMBLEMS
from generators.images import suggest_emblem
from ui.components import (
    Card, EmptyState, PageHeader, Pill, ScrollArea, alert, btn, clear_layout, confirm, h3, icon_button, label, muted,
    section_label,
)
from ui.icons import icon
from ui.theme import COLORS, refresh_style
from ui.workers import FnWorker, generate_image_task

THUMB_SIZE = 118
_ORPHAN_WORKERS: list[FnWorker] = []


# Largeur utile de la colonne de gauche (carte de 420 px, marges et barre de défilement déduites).
_FORM_TEXT_WIDTH = 336


def _wrapped_height(lbl: Any, text: str, width: int) -> int:
    """Hauteur nécessaire pour afficher `text` replié sur `width` pixels, avec une petite marge."""
    fm = lbl.fontMetrics()
    return fm.boundingRect(0, 0, width, 4000, int(Qt.TextFlag.TextWordWrap), text).height() + 4


def _soft_wrap(text: str, limit: int = 26) -> str:
    """Insère des espaces invisibles (U+200B) dans les mots plus longs que `limit`.

    Un QLabel replié ne coupe pas un mot insécable (chemin de fichier, URL, jeton) : il le rogne
    au bord du libellé. Ces points de coupure invisibles permettent le retour à la ligne.
    """
    out: list[str] = []
    for tok in re.split(r"(\s+)", text):
        if not tok or tok.isspace() or len(tok) <= limit:
            out.append(tok)
            continue
        parts: list[str] = []
        cur = ""
        for ch in tok:
            cur += ch
            if ch in "\\/" or len(cur) >= limit:
                parts.append(cur)
                cur = ""
        if cur:
            parts.append(cur)
        out.append("\u200b".join(parts))
    return "".join(out)


def _fit_wrapped(lbl: Any, width: int = _FORM_TEXT_WIDTH) -> None:
    """Cale la hauteur minimale d'un libellé repliable sur son texte pour cette largeur (évite les textes rognés)."""
    lbl.setMinimumHeight(_wrapped_height(lbl, lbl.text(), width))


def _wrapped_label(text: str, *, width: int = _FORM_TEXT_WIDTH, **kwargs: Any) -> Any:
    """Crée un libellé repliable déjà calé sur son texte."""
    lbl = label(text, wrap=True, **kwargs)
    _fit_wrapped(lbl, width)
    return lbl


class _RightScroll(QScrollArea):
    """Colonne de droite défilante : le contenu occupe au moins la hauteur du cadre ; s'il a
    besoin de plus, il garde sa hauteur minimale et une barre de défilement apparaît."""

    _MAX_RECHECKS = 6  # les hauteurs minimales Qt se mettent à jour de façon différée

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._fitting = False
        self._rechecks_left = 0
        self.setWidgetResizable(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.viewport().setAutoFillBackground(False)
        self._recheck_timer = QTimer(self)
        self._recheck_timer.setSingleShot(True)
        self._recheck_timer.setInterval(0)
        self._recheck_timer.timeout.connect(self._recheck)

    def setWidget(self, w: QWidget) -> None:  # noqa: N802 (API Qt)
        super().setWidget(w)
        w.installEventFilter(self)

    def eventFilter(self, obj: Any, event: Any) -> bool:
        # La hauteur minimale du contenu change aussi de façon différée (repli du texte) :
        # on réajuste dès que Qt signale un changement de disposition.
        if obj is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self.fit_content()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self.fit_content()

    def fit_content(self) -> None:
        """Ajuste le contenu au cadre, puis revérifie au tour suivant que sa hauteur minimale est stable."""
        if self._apply():
            self._rechecks_left = self._MAX_RECHECKS
            self._recheck_timer.start()

    def _recheck(self) -> None:
        if self._rechecks_left <= 0:
            return
        self._rechecks_left -= 1
        if self._apply() and self._rechecks_left > 0:
            self._recheck_timer.start()

    def _apply(self) -> bool:
        """Donne au contenu la largeur du cadre et la plus grande des deux hauteurs (cadre ou contenu)."""
        content = self.widget()
        if content is None or self._fitting:
            return False
        vp = self.viewport().size()
        target_h = max(vp.height(), content.minimumSizeHint().height())
        if content.width() == vp.width() and content.height() == target_h:
            return False
        self._fitting = True
        try:
            content.resize(vp.width(), target_h)
        finally:
            self._fitting = False
        return True


class _PreviewLabel(QFrame):
    """Aperçu d'image qui se redimensionne automatiquement pour tenir dans son cadre."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._source: QPixmap | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.lbl = label("", align=Qt.AlignmentFlag.AlignCenter)
        # Minimum bas : l'aperçu se compresse quand la fenêtre est petite au lieu de chevaucher
        # le texte d'information et les boutons placés sous le cadre.
        self.lbl.setMinimumHeight(110)
        self.lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        lay.addWidget(self.lbl, 1)

    def set_source(self, pm: QPixmap | None) -> None:
        self._source = pm if (pm is not None and not pm.isNull()) else None
        self._rescale()

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self) -> None:
        if self._source is None:
            self.lbl.clear()
            return
        w = max(60, self.width() - 8)
        h = max(60, self.height() - 8)
        scaled = self._source.scaled(QSize(w, h), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.lbl.setPixmap(scaled)


class _ThumbButton(QPushButton):
    """Vignette cliquable de la galerie."""

    def __init__(self, row: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.row = row
        self.setFixedSize(132, 132)
        self.setIconSize(QSize(THUMB_SIZE, THUMB_SIZE))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "QPushButton { background: #0D1116; border: 2px solid #212733; border-radius: 12px; padding: 4px; }"
            "QPushButton:hover { border-color: #3A4559; background: #12171F; }"
            'QPushButton[selected="true"] { border: 2px solid #6D7CFF; background: rgba(109, 124, 255, 0.12); }'
        )
        pm = QPixmap(str(row.get("file_path") or ""))
        if pm.isNull():
            self.setIcon(icon("image", COLORS["text3"], 42))
            self.setToolTip("Fichier introuvable")
        else:
            scaled = pm.scaled(QSize(THUMB_SIZE, THUMB_SIZE), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation)
            x = max(0, (scaled.width() - THUMB_SIZE) // 2)
            y = max(0, (scaled.height() - THUMB_SIZE) // 2)
            square = scaled.copy(x, y, THUMB_SIZE, THUMB_SIZE)
            self.setIcon(QIcon(square))
            kind_lbl = IMAGE_KINDS.get(str(row.get("kind")), {}).get("label", str(row.get("kind") or "Image"))
            self.setToolTip(f"{kind_lbl} — {row.get('model') or ''}\n{human_datetime(row.get('created_at'))}")
        self.setProperty("selected", "false")

    def set_selected(self, selected: bool) -> None:
        value = "true" if selected else "false"
        if self.property("selected") != value:
            self.setProperty("selected", value)
            refresh_style(self)


class GraphicsPage(QWidget):
    """Générateur d'images : moteur IA NVIDIA NIM ou générateur local, aperçu, galerie et icône de serveur."""

    _HOLDER_MIN_H = 150  # hauteur minimale du cadre d'aperçu quand une image est affichée

    def __init__(self, main: Any, parent: QWidget | None = None):
        super().__init__(parent)
        self.main = main
        self.ctx = main.ctx
        self._workers: list[FnWorker] = []
        self._busy = False
        self._refreshing = False
        self._selected_row: dict[str, Any] | None = None
        self._selected_extra = ""
        self._thumbs: dict[int, _ThumbButton] = {}
        self._engine = str(self.ctx.settings.get("last_image_engine") or "nim")
        if self._engine not in ("nim", "local"):
            self._engine = "nim"
        self._build_ui()
        self._apply_saved_form_prefs()
        self._set_engine(self._engine, persist=False, update_emblem=True)
        self._sync_state()
        self._refresh_gallery()

    # ------------------------------------------------------------------ construction
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(14)

        has_key = self.ctx.has_nvidia_key()
        self.ai_pill = Pill("NVIDIA prêt" if has_key else "Clé NVIDIA absente", "ok" if has_key else "warn", "sparkles")
        header = PageHeader(
            "Générateur graphique",
            "Créez logos, icônes, bannières et visuels pour vos serveurs : par IA NVIDIA NIM ou localement, sans connexion.",
            [self.ai_pill],
        )
        root.addWidget(header)

        cols = QHBoxLayout()
        cols.setSpacing(16)
        root.addLayout(cols, 1)

        cols.addWidget(self._build_form_card())

        # Colonne de droite défilante : si la fenêtre est trop basse pour les deux cartes, une barre
        # de défilement apparaît au lieu de comprimer les cartes et de faire chevaucher leur contenu.
        self.right_scroll = _RightScroll()
        right_box = QWidget()
        right_box.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        right = QVBoxLayout(right_box)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(14)
        self.right_scroll.setWidget(right_box)
        cols.addWidget(self.right_scroll, 1)
        right.addWidget(self._build_preview_card(), 1)
        right.addWidget(self._build_gallery_card())

    @staticmethod
    def _field_label(text: str) -> Any:
        return label(text, size=12.5, weight=600, color=COLORS["text2"], wrap=False)

    def _build_form_card(self) -> Card:
        left = Card(padding=14)
        left.setFixedWidth(420)
        self.form_scroll = ScrollArea(spacing=0, margins=(4, 4, 10, 6))
        left.add(self.form_scroll)

        form = QWidget()
        fl = QVBoxLayout(form)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(12)
        self.form_scroll.add(form)

        # --- Moteur
        fl.addWidget(section_label("Moteur de génération"))
        seg_wrap = QFrame()
        seg_wrap.setObjectName("inset")
        seg = QHBoxLayout(seg_wrap)
        seg.setContentsMargins(4, 4, 4, 4)
        seg.setSpacing(4)
        self.eng_nim = btn("NVIDIA NIM (IA)", "sparkles", "seg", checkable=True)
        self.eng_local = btn("Générateur local", "cpu", "seg", checkable=True)
        for b in (self.eng_nim, self.eng_local):
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            seg.addWidget(b)
        self._engine_group = QButtonGroup(self)
        self._engine_group.setExclusive(True)
        self._engine_group.addButton(self.eng_nim)
        self._engine_group.addButton(self.eng_local)
        self.eng_nim.clicked.connect(lambda checked=False: self._set_engine("nim"))
        self.eng_local.clicked.connect(lambda checked=False: self._set_engine("local"))
        fl.addWidget(seg_wrap)

        self.engine_hint = label("", name="small", wrap=True)
        fl.addWidget(self.engine_hint)

        # --- Bandeau clé API manquante (moteur IA uniquement)
        self.key_banner = QFrame()
        self.key_banner.setObjectName("banner")
        kb = QVBoxLayout(self.key_banner)
        kb.setContentsMargins(12, 10, 12, 10)
        kb.setSpacing(6)
        kb.addWidget(_wrapped_label(
            "Aucune clé API NVIDIA n'est enregistrée. Le moteur IA a besoin d'une clé pour générer des images.",
            width=300, size=12.5, weight=500, color="#F2BC6B",
        ))
        kb.addWidget(
            btn("Configurer l'IA dans les paramètres", "key", "link", size="sm",
                on_click=lambda: self.main.navigate("settings", section="ai")),
            0, Qt.AlignmentFlag.AlignLeft,
        )
        fl.addWidget(self.key_banner)

        # --- Type de visuel
        fl.addWidget(section_label("Visuel"))
        self.kind_combo = QComboBox()
        for key, info in IMAGE_KINDS.items():
            self.kind_combo.addItem(info["label"], key)
        fl.addWidget(self._with_label("Type de visuel", self.kind_combo))

        self.style_combo = QComboBox()
        for key, info in IMAGE_STYLES.items():
            self.style_combo.addItem(info["label"], key)
        self.style_combo.currentIndexChanged.connect(self._on_style_changed)
        fl.addWidget(self._with_label("Style", self.style_combo))

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Ex. : Forces Armées Françaises")
        self.title_edit.setMaxLength(80)
        fl.addWidget(self._with_label("Titre (optionnel)", self.title_edit))

        self.subtitle_edit = QLineEdit()
        self.subtitle_edit.setPlaceholderText("Ex. : Military RP — Rejoignez-nous")
        self.subtitle_edit.setMaxLength(120)
        fl.addWidget(self._with_label("Sous-titre (optionnel)", self.subtitle_edit))

        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setFixedHeight(88)
        self.prompt_edit.setPlaceholderText("Décrivez le visuel : emblème doré, étoile, couronne de laurier, fond sombre, ambiance tactique…")
        fl.addWidget(self._with_label("Description / prompt", self.prompt_edit))

        # --- Emblème (générateur local)
        self.emblem_box = QWidget()
        eb = QVBoxLayout(self.emblem_box)
        eb.setContentsMargins(0, 0, 0, 0)
        eb.setSpacing(6)
        self.emblem_combo = QComboBox()
        for key, txt in LOCAL_EMBLEMS.items():
            self.emblem_combo.addItem(txt, key)
        eb.addWidget(self._field_label("Emblème"))
        eb.addWidget(self.emblem_combo)
        eb.addWidget(_wrapped_label("Le générateur local dessine un emblème vectoriel, un dégradé et votre titre lisible.", name="small"))
        fl.addWidget(self.emblem_box)

        # --- Modèle NVIDIA (moteur IA)
        self.model_box = QWidget()
        mb = QVBoxLayout(self.model_box)
        mb.setContentsMargins(0, 0, 0, 0)
        mb.setSpacing(6)
        self.model_combo = QComboBox()
        for info in IMAGE_MODELS:
            self.model_combo.addItem(info["label"], info["id"])
        mb.addWidget(self._field_label("Modèle d'image NVIDIA"))
        mb.addWidget(self.model_combo)
        mb.addWidget(_wrapped_label("Services hébergés par NVIDIA (ai.api.nvidia.com). FLUX.1 schnell est le plus rapide ; FLUX.1 dev privilégie la qualité.", name="small"))
        fl.addWidget(self.model_box)

        # --- Génération
        self.gen_btn = btn("Générer l'image", "sparkles", "primary", size="lg", on_click=self._generate)
        fl.addWidget(self.gen_btn)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.progress.setVisible(False)
        fl.addWidget(self.progress)
        self.stage_lbl = label("", name="small", wrap=True)
        self.stage_lbl.setVisible(False)
        fl.addWidget(self.stage_lbl)
        self.target_lbl = label("", name="small", wrap=True)
        fl.addWidget(self.target_lbl)
        fl.addStretch(1)
        return left

    def _with_label(self, text: str, widget: QWidget) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(self._field_label(text))
        lay.addWidget(widget)
        return box

    def _build_preview_card(self) -> Card:
        card = Card(padding=16, spacing=10)
        self.preview_pill = Pill("Aucun aperçu", "muted", "image")
        card.add_row(h3("Aperçu"), None, self.preview_pill, spacing=8)

        holder = QFrame()
        holder.setObjectName("inset")
        holder.setMinimumHeight(self._HOLDER_MIN_H)
        holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.preview_holder = holder
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(10, 10, 10, 10)
        hl.setSpacing(0)
        self.preview_stack = QStackedWidget()
        self.preview_stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")
        self.preview_empty = EmptyState(
            "image", "Aucune image à afficher",
            "Choisissez un type de visuel, décrivez ce que vous voulez, puis lancez la génération. Le résultat apparaîtra ici.",
            color=COLORS["cyan"],
        )
        # Marges verticales réduites et hauteur minimale imposée (voir _fit_empty_state) :
        # le texte de l'état vide ne doit jamais être coupé par un cadre trop court.
        self.preview_empty.layout().setContentsMargins(24, 14, 24, 14)
        self.preview_empty.installEventFilter(self)
        self.preview_label = _PreviewLabel()
        self.preview_stack.addWidget(self.preview_empty)
        self.preview_stack.addWidget(self.preview_label)
        hl.addWidget(self.preview_stack)
        card.lay.addWidget(holder, 1)

        self.info_lbl = label("", name="muted", wrap=True, size=12.5)
        self.info_lbl.setMinimumHeight(18)
        # La hauteur minimale du libellé suit son texte et sa largeur (voir _fit_info_label).
        self.info_lbl.installEventFilter(self)
        card.add(self.info_lbl)

        self.icon_btn = btn("Définir comme icône du serveur", "check", "primary", size="sm", on_click=self._set_as_icon)
        self.save_btn = btn("Enregistrer sous…", "download", size="sm", on_click=self._save_as)
        self.folder_btn = btn("Ouvrir le dossier", "folder", "ghost", size="sm", on_click=self._open_folder)
        self.delete_btn = icon_button("trash", "Supprimer cette image", variant="ghost", color=COLORS["red"], on_click=self._delete_selected)
        # Deux rangées : les quatre boutons ne tiennent pas sur une seule ligne dans une colonne étroite.
        card.add_row(self.icon_btn, None, self.delete_btn, spacing=8)
        card.add_row(self.save_btn, self.folder_btn, None, spacing=8)
        return card

    def _build_gallery_card(self) -> Card:
        card = Card(padding=16, spacing=8)
        self.gallery_count = label("", name="small", wrap=False, align=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.gallery_count.setMinimumWidth(84)
        card.add_row(h3("Galerie"), muted("Vos visuels récents", wrap=False), None, self.gallery_count, spacing=8)
        self.gallery_scroll = QScrollArea()
        self.gallery_scroll.setWidgetResizable(True)
        self.gallery_scroll.setFixedHeight(160)
        self.gallery_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.gallery_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.gallery_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.gallery_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }")
        self.gallery_scroll.viewport().setAutoFillBackground(False)
        gi = QWidget()
        gi.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.gallery_lay = QHBoxLayout(gi)
        self.gallery_lay.setContentsMargins(2, 4, 2, 8)
        self.gallery_lay.setSpacing(10)
        self.gallery_lay.addStretch(1)
        self.gallery_scroll.setWidget(gi)
        card.add(self.gallery_scroll)
        return card

    # ------------------------------------------------------------------ préférences
    def _apply_saved_form_prefs(self) -> None:
        kind = self.ctx.settings.get("last_image_kind")
        idx = self.kind_combo.findData(kind)
        if idx >= 0:
            self.kind_combo.setCurrentIndex(idx)
        style = self.ctx.settings.get("last_image_style")
        idx = self.style_combo.findData(style)
        if idx >= 0:
            self.style_combo.blockSignals(True)
            self.style_combo.setCurrentIndex(idx)
            self.style_combo.blockSignals(False)
        idx = self.model_combo.findData(self.ctx.settings.image_model)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        srv = self.ctx.active_server()
        if srv and not self.title_edit.text().strip():
            self.title_edit.setText(str(srv["name"])[:80])
            self.title_edit.setCursorPosition(0)  # afficher le début du nom, pas sa fin

    def _sync_suggested_emblem(self) -> None:
        try:
            suggested = suggest_emblem(str(self.style_combo.currentData() or "militaire"))
        except Exception:
            suggested = "star"
        idx = self.emblem_combo.findData(suggested)
        if idx >= 0:
            self.emblem_combo.setCurrentIndex(idx)

    def _on_style_changed(self, _index: int) -> None:
        if self._engine == "local":
            self._sync_suggested_emblem()

    def _set_engine(self, engine: str, *, persist: bool = True, update_emblem: bool = True) -> None:
        self._engine = "local" if engine == "local" else "nim"
        (self.eng_nim if self._engine == "nim" else self.eng_local).setChecked(True)
        self.emblem_box.setVisible(self._engine == "local")
        self.model_box.setVisible(self._engine == "nim")
        if self._engine == "nim":
            self.engine_hint.setText(
                "L'IA NVIDIA NIM compose l'image à partir de votre description. Comptez 10 à 40 secondes selon le modèle."
            )
            self.prompt_edit.setPlaceholderText(
                "Décrivez le visuel : emblème doré, étoile, couronne de laurier, fond sombre, ambiance tactique…"
            )
        else:
            self.engine_hint.setText(
                "Le générateur local compose le visuel sur votre ordinateur, instantanément et sans clé API : dégradé, emblème et titre lisible."
            )
            self.prompt_edit.setPlaceholderText(
                "Décrivez le visuel (utilisé comme titre de secours si le titre est vide)…"
            )
        _fit_wrapped(self.engine_hint)
        if self._engine == "local" and update_emblem:
            self._sync_suggested_emblem()
        if persist:
            self.ctx.settings.set("last_image_engine", self._engine)
        self._sync_state()

    # ------------------------------------------------------------------ état
    def _sync_state(self) -> None:
        has_key = self.ctx.has_nvidia_key()
        if has_key:
            self.ai_pill.set("NVIDIA prêt", "ok", "sparkles")
        else:
            self.ai_pill.set("Clé NVIDIA absente", "warn", "sparkles")
        nim = self._engine == "nim"
        self.key_banner.setVisible(nim and not has_key)
        can_generate = (not self._busy) and (not nim or has_key)
        self.gen_btn.setEnabled(can_generate)
        if self._busy:
            self.gen_btn.setText("Génération en cours…")
            self.gen_btn.setIcon(icon("clock", "#FFFFFF", 17))
            self.gen_btn.setToolTip("Génération en cours…")
        else:
            self.gen_btn.setText("Générer l'image")
            self.gen_btn.setIcon(icon("sparkles" if nim else "wand", "#FFFFFF", 17))
            if nim and not has_key:
                self.gen_btn.setToolTip("Ajoutez une clé API NVIDIA dans Paramètres → Intelligence artificielle.")
            else:
                self.gen_btn.setToolTip("Lancer la génération de l'image")
        srv = self.ctx.active_server()
        if srv:
            self.target_lbl.setText(_soft_wrap(f"L'image sera associée au serveur actif « {srv['name']}\u00a0»."))
            self.icon_btn.setToolTip(f"Définir cette image comme icône du serveur actif « {srv['name']} ».")
        else:
            self.target_lbl.setText("Aucun serveur actif : l'image sera ajoutée à la galerie seulement.")
            self.icon_btn.setToolTip("Créez ou sélectionnez un serveur actif pour définir une icône.")
        _fit_wrapped(self.target_lbl)
        self._sync_selection_buttons()

    def eventFilter(self, obj: Any, event: Any) -> bool:
        if event.type() == QEvent.Type.Resize:
            # getattr : des événements arrivent pendant la construction, avant la création des attributs.
            if obj is getattr(self, "info_lbl", None):
                self._fit_info_label()
            elif obj is getattr(self, "preview_empty", None):
                self._fit_empty_state()
        return super().eventFilter(obj, event)

    def _fit_info_label(self) -> None:
        """Donne au texte d'information sa hauteur réelle pour qu'il ne recouvre jamais l'aperçu."""
        text = self.info_lbl.text()
        if not text:
            self.info_lbl.setMinimumHeight(18)
            return
        width = self.info_lbl.width()
        if width < 120:
            width = 420
        self.info_lbl.setMinimumHeight(_wrapped_height(self.info_lbl, text, width))

    def _fit_empty_state(self) -> None:
        """Impose au cadre la hauteur réelle de l'état vide (sinon son texte est coupé)."""
        holder = self.preview_holder
        es = self.preview_empty
        if self.preview_stack.currentWidget() is not es:
            holder.setMinimumHeight(self._HOLDER_MIN_H)
            return
        width = es.width() if es.width() >= 200 else 600
        need = es.heightForWidth(width)  # -1 si la disposition ne sait pas calculer la hauteur
        if need <= 0:
            need = es.sizeHint().height()
        margins = holder.layout().contentsMargins()
        holder.setMinimumHeight(need + margins.top() + margins.bottom() + 4)
        # Après un changement de page de la pile, Qt garde parfois la disposition périmée du texte.
        es.layout().invalidate()

    def _sync_selection_buttons(self) -> None:
        row = self._selected_row
        exists = bool(row and Path(str(row.get("file_path") or "")).exists())
        self.save_btn.setEnabled(exists and not self._busy)
        self.icon_btn.setEnabled(exists and not self._busy)
        self.delete_btn.setEnabled(row is not None and not self._busy)

    def _set_busy(self, busy: bool, stage: str = "") -> None:
        self._busy = busy
        self.progress.setVisible(busy)
        self.stage_lbl.setText(stage)
        _fit_wrapped(self.stage_lbl)
        self.stage_lbl.setVisible(busy and bool(stage))
        self._sync_state()

    # ------------------------------------------------------------------ galerie / sélection
    def _refresh_gallery(self, select_id: int | None = None, extra: str = "") -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            rows = self.ctx.db.list_images(40)
            clear_layout(self.gallery_lay)
            self._thumbs = {}
            for r in rows:
                t = _ThumbButton(r)
                t.clicked.connect(lambda checked=False, rr=r: self._select_row(rr))
                self._thumbs[int(r["id"])] = t
                self.gallery_lay.addWidget(t)
            if not rows:
                # Message replié dans la largeur de la galerie (pas de barre de défilement horizontale).
                empty_lbl = muted("Aucun visuel pour l'instant : votre première image générée apparaîtra ici.", wrap=True)
                empty_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                empty_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                self.gallery_lay.addWidget(empty_lbl, 1)
                self.gallery_count.setText("0 visuel")
            else:
                self.gallery_count.setText(f"{len(rows)} visuel{'s' if len(rows) > 1 else ''}")
                self.gallery_lay.addStretch(1)

            target: dict[str, Any] | None = None
            if select_id is not None:
                target = next((r for r in rows if int(r["id"]) == int(select_id)), None)
            elif self._selected_row is not None:
                target = next((r for r in rows if int(r["id"]) == int(self._selected_row.get("id", -1))), None)
            if target is None and self._selected_row is None:
                target = next((r for r in rows if Path(str(r.get("file_path") or "")).exists()), None)
            if target is not None:
                self._select_row(target, extra=extra)
            else:
                self._show_empty_preview(mark=True)
        finally:
            self._refreshing = False

    def _info_text(self, row: dict[str, Any], extra: str = "") -> str:
        parts: list[str] = []
        kind_lbl = IMAGE_KINDS.get(str(row.get("kind")), {}).get("label")
        if kind_lbl:
            parts.append(kind_lbl)
        w, h = row.get("width"), row.get("height")
        if w and h:
            parts.append(f"{w} × {h} px")
        model = str(row.get("model") or "")
        engine_lbl = "IA NVIDIA" if row.get("engine") == "nim" else "Générateur local"
        parts.append(f"{engine_lbl} · {model}" if model else engine_lbl)
        if extra:
            parts.append(extra)
        if row.get("created_at"):
            parts.append(human_datetime(row.get("created_at")))
        text = "  ·  ".join(parts)
        prompt = str(row.get("prompt") or "").strip()
        if prompt:
            text += f"\n« {prompt[:180]}\u00a0»"
        return _soft_wrap(text)

    def _mark_selected(self) -> None:
        sel_id = int(self._selected_row["id"]) if self._selected_row and self._selected_row.get("id") is not None else None
        for img_id, thumb in self._thumbs.items():
            thumb.set_selected(sel_id is not None and img_id == sel_id)

    def _select_row(self, row: dict[str, Any], extra: str = "") -> None:
        self._selected_row = row
        self._selected_extra = extra
        path = Path(str(row.get("file_path") or ""))
        pm = QPixmap(str(path)) if path.exists() else QPixmap()
        if pm.isNull():
            self.preview_label.set_source(None)
            self.preview_stack.setCurrentWidget(self.preview_empty)
            self.info_lbl.setText(_soft_wrap(f"Fichier introuvable sur le disque : {path}"))
            self.preview_pill.set("Fichier introuvable", "err", "warning")
        else:
            self.preview_stack.setCurrentWidget(self.preview_label)
            self.preview_label.set_source(pm)
            nim = row.get("engine") == "nim"
            self.preview_pill.set("IA NVIDIA" if nim else "Générateur local", "accent" if nim else "cyan",
                                  "sparkles" if nim else "cpu")
            self.info_lbl.setText(self._info_text(row, extra))
        self._fit_empty_state()
        self._fit_info_label()
        self._mark_selected()
        self._sync_selection_buttons()

    def _clear_selection(self) -> None:
        self._show_empty_preview(mark=True)

    def _show_empty_preview(self, *, mark: bool = True) -> None:
        self._selected_row = None
        self._selected_extra = ""
        self.preview_label.set_source(None)
        self.preview_stack.setCurrentWidget(self.preview_empty)
        self.info_lbl.setText("")
        self._fit_empty_state()
        self._fit_info_label()
        self.preview_pill.set("Aucun aperçu", "muted", "image")
        if mark:
            self._mark_selected()
        self._sync_selection_buttons()

    # ------------------------------------------------------------------ génération
    def _generate(self) -> None:
        if self._busy:
            return
        engine = self._engine
        if engine == "nim" and not self.ctx.has_nvidia_key():
            self.main.toast("Aucune clé API NVIDIA enregistrée : ajoutez-la dans Paramètres → Intelligence artificielle.", "warning")
            return
        title = self.title_edit.text().strip()
        subtitle = self.subtitle_edit.text().strip()
        prompt = self.prompt_edit.toPlainText().strip()
        kind = str(self.kind_combo.currentData() or "logo")
        style = str(self.style_combo.currentData() or "militaire")
        if not prompt and not title:
            self.main.toast("Décrivez le visuel ou donnez-lui un titre avant de générer.", "warning")
            (self.prompt_edit if engine == "nim" else self.title_edit).setFocus()
            return
        emblem = str(self.emblem_combo.currentData() or "star") if engine == "local" else None
        model_id = str(self.model_combo.currentData()) if engine == "nim" and self.model_combo.currentData() else None
        self.ctx.settings.set("last_image_engine", engine)
        self.ctx.settings.set("last_image_kind", kind)
        self.ctx.settings.set("last_image_style", style)
        if engine == "nim" and model_id:
            self.ctx.settings.set("nvidia_image_model", model_id)
        srv = self.ctx.active_server()
        server_id = int(srv["id"]) if srv else None
        self._set_busy(
            True,
            "Envoi de la demande à NVIDIA NIM (10 à 40 s)…" if engine == "nim" else "Composition du visuel en cours…",
        )
        worker = FnWorker(
            generate_image_task, self.ctx, engine=engine, kind=kind, title=title, subtitle=subtitle, style=style,
            prompt=prompt, emblem=emblem, model_id=model_id, server_id=server_id,
        )
        worker.done.connect(self._on_generation_done)
        worker.failed.connect(self._on_generation_failed)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        self._workers.append(worker)
        worker.start()

    def _cleanup_worker(self, worker: FnWorker) -> None:
        if worker in self._workers:
            self._workers.remove(worker)
        worker.deleteLater()

    def _on_generation_done(self, result: Any) -> None:
        self._set_busy(False)
        if not isinstance(result, dict):
            return
        image_id = result.get("image_id")
        elapsed = int(result.get("elapsed_ms") or 0)
        extra = f"{elapsed / 1000:.1f} s" if elapsed > 0 else ""
        row = self.ctx.db.get_image(int(image_id)) if image_id is not None else None
        if row is None:
            row = {
                "id": image_id, "kind": result.get("kind"), "prompt": "", "file_path": result.get("file_path", ""),
                "model": result.get("model", ""), "engine": result.get("engine", "nim"), "width": result.get("width"),
                "height": result.get("height"), "created_at": None, "server_id": None,
            }
        self._selected_row = None
        self._refresh_gallery(select_id=int(image_id) if image_id is not None else None, extra=extra)
        if self._selected_row is not None and int(self._selected_row.get("id", -1)) == int(image_id if image_id is not None else -2):
            self._select_row(self._selected_row, extra=extra)
        if elapsed > 0:
            self.main.toast(f"Image générée en {elapsed / 1000:.1f} s.", "success")
        else:
            self.main.toast("Image générée.", "success")

    def _on_generation_failed(self, message: str) -> None:
        self._set_busy(False)
        self.main.toast("La génération de l'image a échoué.", "error")
        alert(self, "Génération impossible", str(message or "Erreur inconnue."), kind="error")

    # ------------------------------------------------------------------ actions sur l'image
    def _set_as_icon(self) -> None:
        row = self._selected_row
        if not row:
            return
        src = Path(str(row.get("file_path") or ""))
        if not src.exists():
            alert(self, "Image introuvable", "Le fichier de cette image n'existe plus sur le disque.", kind="error")
            return
        srv = self.ctx.active_server()
        if not srv:
            self.main.toast("Aucun serveur actif : sélectionnez un serveur dans la barre supérieure.", "warning")
            return
        ok = confirm(
            self, "Définir l'icône du serveur",
            f"Utiliser cette image comme icône du serveur « {srv['name']} » ?",
            confirm_label="Définir l'icône", icon_name="image",
            details=(
                "L'icône sera appliquée au serveur Discord lors du prochain déploiement, si l'option "
                "« Mettre à jour l'icône du serveur » est cochée. Le bot doit disposer de la permission "
                "« Gérer le serveur »."
            ),
        )
        if not ok:
            return
        try:
            target_name = src.name
            images_dir = paths.images_dir()
            if src.parent.resolve() != images_dir.resolve():
                target_name = f"icon_{srv['id']}_{src.name}"
                (images_dir / target_name).write_bytes(src.read_bytes())
            plan = clone_plan(srv["plan"])
            plan.setdefault("server", {})["icon_file"] = target_name
            self.ctx.save_server_plan(int(srv["id"]), plan, log_action=f"Icône du serveur définie ({target_name})")
        except Exception as exc:
            alert(self, "Échec de la définition de l'icône", str(exc), kind="error")
            return
        self.main.toast(f"« {srv['name']} » utilisera cette image comme icône au prochain déploiement.", "success")

    def _save_as(self) -> None:
        row = self._selected_row
        if not row:
            return
        src = Path(str(row.get("file_path") or ""))
        if not src.exists():
            alert(self, "Image introuvable", "Le fichier de cette image n'existe plus sur le disque.", kind="error")
            return
        pictures = Path.home() / "Pictures"
        default_dir = pictures if pictures.exists() else Path.home()
        suggested = str(default_dir / f"nxdisbuild_{row.get('kind') or 'image'}_{row.get('id') or 'export'}.png")
        dest, _filter = QFileDialog.getSaveFileName(self, "Enregistrer l'image", suggested, "Image PNG (*.png)")
        if not dest:
            return
        dp = Path(dest)
        if dp.suffix.lower() != ".png":
            dp = dp.with_suffix(".png")
        try:
            dp.parent.mkdir(parents=True, exist_ok=True)
            dp.write_bytes(src.read_bytes())
        except OSError as exc:
            alert(self, "Enregistrement impossible", str(exc), kind="error")
            return
        self.main.toast(f"Image enregistrée : {dp.name}", "success")

    def _open_folder(self) -> None:
        try:
            open_in_explorer(paths.images_dir())
        except Exception as exc:
            self.main.toast(f"Dossier inaccessible : {exc}", "error")

    def _delete_selected(self) -> None:
        row = self._selected_row
        if not row:
            return
        path = Path(str(row.get("file_path") or ""))
        srv = self.ctx.active_server()
        in_use = bool(srv and (srv.get("plan", {}).get("server", {}).get("icon_file") == path.name))
        kind_lbl = IMAGE_KINDS.get(str(row.get("kind")), {}).get("label", "Image")
        details = "Le fichier image et son entrée dans la galerie seront supprimés définitivement."
        if in_use:
            details += f" Attention : ce fichier est actuellement l'icône du serveur « {srv['name']} »."
        if not confirm(self, "Supprimer cette image ?", f"Supprimer « {kind_lbl} » de la galerie ?",
                       confirm_label="Supprimer", danger=True, details=details):
            return
        try:
            self.ctx.db.delete_image(int(row["id"]))
            if path.exists():
                path.unlink()
        except Exception as exc:
            alert(self, "Suppression impossible", str(exc), kind="error")
            return
        self.ctx.log("ia", "Image supprimée", path.name, "success", {"image_id": row.get("id")})
        self._selected_row = None
        self._selected_extra = ""
        self._refresh_gallery()
        self.ctx.notify("images")
        self.main.toast("Image supprimée.", "success")

    # ------------------------------------------------------------------ hooks
    def on_show(self, **kwargs: Any) -> None:
        self._sync_state()
        self._refresh_gallery()

    def on_topic(self, topic: str) -> None:
        if topic in ("images", "generations"):
            self._refresh_gallery()
        elif topic in ("active_server", "servers", "vault", "nvidia"):
            self._sync_state()

    def on_close(self) -> None:
        for worker in list(self._workers):
            try:
                if worker.isRunning():
                    worker.wait(1500)
                if worker.isRunning():
                    # Laisse le thread vivre jusqu'à la fin du processus (évite sa destruction en pleine requête).
                    _ORPHAN_WORKERS.append(worker)
                else:
                    worker.wait(200)
            except Exception:
                pass
        self._workers.clear()
