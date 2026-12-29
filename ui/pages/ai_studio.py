"""Page Studio IA : génération d'un plan complet de serveur Discord avec NVIDIA NIM."""
from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMenu, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from core.plan import clone_plan, count_stats, validate_plan
from core.utils import human_datetime, relative_time, truncate
from ui.components import (
    Card, ElidedLabel, EmptyState, FlowLayout, PageHeader, Pill, ScrollArea, btn, confirm, label, muted, row,
    section_label, small, alert,
)
from ui.icons import icon
from ui.theme import COLORS, font, refresh_style
from ui.widgets_plan import ServerPreview, build_plan_tree
from ui.workers import FnWorker, generate_plan_task

EXAMPLES = [
    ("Serveur Military RP", "Crée un serveur Military RP français complet pour Garry's Mod : hiérarchie militaire (recrue, soldats, caporaux, sergents, lieutenants, commandement), plusieurs régiments, salons de briefing, d'opérations et de recrutement, tickets de candidature, règlement clair et modération."),
    ("Communauté gaming", "Crée un serveur Discord pour une communauté gaming multi-jeux : annonces, événements, recherche de coéquipiers (LFG), clips, suggestions, rôles pour chaque jeu, tickets de support et espace staff."),
    ("Serveur support produit", "Crée un serveur de support pour un produit SaaS : base de connaissances, FAQ, annonces de statut, tickets par catégorie (technique, facturation, commercial), espace équipe support et rôles adaptés."),
    ("Serveur SCP RP", "Crée un serveur SCP RP immersif : Classes-D, chercheurs, sécurité, équipes MTF, Conseil O5, salles de rapport, niveaux d'alerte, recrutement et règlement détaillé."),
]


class AIStudioPage(QWidget):
    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self.result: dict[str, Any] | None = None
        self.worker: FnWorker | None = None
        self._workers: list[FnWorker] = []
        self._result_plan: dict[str, Any] | None = None
        self._tab = "preview"
        self._model_loaded = False

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(12)
        self.header = PageHeader("Studio IA",
                                 "Décrivez le serveur Discord que vous souhaitez. L'IA NVIDIA rédige un plan complet, prêt à être personnalisé et déployé.")
        self.ai_pill = Pill("IA non configurée", "warn", "sparkles")
        self.header.add_action(self.ai_pill)
        self.header.add_action(btn("Paramètres IA", "settings", "ghost", on_click=lambda: self.main.navigate("settings", section="ai")))
        root.addWidget(self.header)

        self.banner: QFrame | None = None
        self.banner_holder = QWidget()
        self.banner_lay = QVBoxLayout(self.banner_holder)
        self.banner_lay.setContentsMargins(0, 0, 0, 0)
        self.banner_lay.setSpacing(0)
        root.addWidget(self.banner_holder)

        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)

        # ---------------------------------------------------------- colonne gauche
        left_card = Card(padding=0, spacing=0)
        left_card.setFixedWidth(420)
        left_scroll = ScrollArea(spacing=12, margins=(16, 16, 14, 16))
        left_card.lay.addWidget(left_scroll)
        body.addWidget(left_card)

        left_scroll.add(section_label("Votre demande"))
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText(
            "Exemple : « Crée un serveur de rôle-play médiéval avec une guilde marchande, une garde royale, "
            "des salons de quêtes et de recrutement, des tickets de candidature et un règlement clair. »"
        )
        self.prompt_edit.setFixedHeight(150)
        left_scroll.add(self.prompt_edit)

        ex_wrap = QWidget()
        ex_lay = FlowLayout(ex_wrap, h_spacing=6, v_spacing=6)
        for name, text in EXAMPLES:
            b = btn(name, None, "chip", size="sm", tooltip=truncate(text, 140))
            b.clicked.connect(lambda checked=False, t=text: self._use_example(t))
            ex_lay.addWidget(b)
        left_scroll.add(ex_wrap)
        left_scroll.add(small("Cliquez sur un exemple pour remplir la demande, puis adaptez-la librement."))

        # Options
        opt = Card(padding=14, spacing=10, variant="inset")
        opt.add_title("Options de génération", "sliders")
        opt.lay.addWidget(label("Modèle NVIDIA", size=12, weight=600, color=COLORS["text2"]))
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        opt.lay.addWidget(self.model_combo)
        nums = QHBoxLayout()
        nums.setSpacing(10)
        v1 = QVBoxLayout()
        v1.setSpacing(3)
        v1.addWidget(label("Température (créativité)", size=12, weight=600, color=COLORS["text2"]))
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 1.0)
        self.temp_spin.setSingleStep(0.05)
        self.temp_spin.setDecimals(2)
        v1.addWidget(self.temp_spin)
        nums.addLayout(v1, 1)
        v2 = QVBoxLayout()
        v2.setSpacing(3)
        v2.addWidget(label("Longueur max (jetons)", size=12, weight=600, color=COLORS["text2"]))
        self.tokens_spin = QSpinBox()
        self.tokens_spin.setRange(1024, 32000)
        self.tokens_spin.setSingleStep(512)
        v2.addWidget(self.tokens_spin)
        nums.addLayout(v2, 1)
        opt.lay.addLayout(nums)

        self.improve_chk = QCheckBox("Améliorer un serveur existant")
        self.improve_chk.setToolTip("L'IA repart du plan du serveur choisi et l'enrichit au lieu de repartir de zéro.")
        opt.lay.addWidget(self.improve_chk)
        self.improve_combo = QComboBox()
        self.improve_combo.setEnabled(False)
        self.improve_chk.toggled.connect(self.improve_combo.setEnabled)
        opt.lay.addWidget(self.improve_combo)
        left_scroll.add(opt)

        # Actions
        self.gen_btn = btn("Générer le plan", "sparkles", "primary", size="lg", on_click=self._generate)
        left_scroll.add(self.gen_btn)
        prog_row = QHBoxLayout()
        prog_row.setSpacing(8)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.progress.setVisible(False)
        prog_row.addWidget(self.progress, 1)
        self.cancel_btn = btn("Annuler", "stop", "danger", size="sm", on_click=self._cancel)
        self.cancel_btn.setVisible(False)
        prog_row.addWidget(self.cancel_btn)
        left_scroll.addLayout(prog_row)
        self.stage_lbl = small("Prêt. La génération prend généralement de 20 à 90 secondes selon le modèle.")
        left_scroll.add(self.stage_lbl)

        # Historique
        hist_head = QHBoxLayout()
        hist_head.addWidget(section_label("Historique des générations"))
        hist_head.addStretch(1)
        hist_head.addWidget(btn("Effacer", "trash", "ghost", size="xs", on_click=self._clear_history))
        left_scroll.addLayout(hist_head)
        self.history_box = QVBoxLayout()
        self.history_box.setSpacing(6)
        left_scroll.addLayout(self.history_box)
        left_scroll.addStretch(1)

        # ---------------------------------------------------------- colonne droite
        right = Card(padding=16, spacing=10)
        body.addWidget(right, 1)

        # En-tête : titre (tronqué avec « … » si besoin) puis onglets. Les pastilles et les actions
        # utilisent un FlowLayout : elles passent à la ligne au lieu d'être compressées sur les
        # fenêtres étroites (largeur utile ~590 px à 1372 px de fenêtre).
        self.result_head = QHBoxLayout()
        self.result_head.setSpacing(8)
        self.result_title = ElidedLabel("Résultat", name="h3")
        self.result_head.addWidget(self.result_title, 1)
        self.tab_buttons: dict[str, QPushButton] = {}
        for tid, text, ic in (("preview", "Aperçu", "eye"), ("tree", "Structure", "list"), ("json", "JSON", "file")):
            b = btn(text, ic, "seg", size="sm", checkable=True)
            b.clicked.connect(lambda checked=False, t=tid: self._set_tab(t))
            self.tab_buttons[tid] = b
            self.result_head.addWidget(b)
        right.lay.addLayout(self.result_head)

        self.pills_wrap = QWidget()
        self.pills_flow = FlowLayout(self.pills_wrap, h_spacing=6, v_spacing=6)
        self.pills_wrap.setVisible(False)
        right.lay.addWidget(self.pills_wrap)

        self.result_actions = QWidget()
        ra = FlowLayout(self.result_actions, h_spacing=8, v_spacing=6)
        self.create_btn = btn("Créer le serveur", "check", "primary", on_click=self._create_server)
        self.replace_btn = btn("Remplacer le plan…", "refresh")
        self.replace_menu = QMenu(self.replace_btn)
        self.replace_btn.setMenu(self.replace_menu)
        ra.addWidget(self.create_btn)
        ra.addWidget(self.replace_btn)
        ra.addWidget(btn("Copier le JSON", "copy", "ghost", size="sm", on_click=self._copy_json))
        ra.addWidget(btn("Exporter…", "download", "ghost", size="sm", on_click=self._export_json))
        ra.addWidget(btn("Fermer le résultat", "x", "ghost", size="sm", on_click=self._clear_result))
        right.lay.addWidget(self.result_actions)

        self.warn_holder = QWidget()
        self.warn_lay = QVBoxLayout(self.warn_holder)
        self.warn_lay.setContentsMargins(0, 0, 0, 0)
        self.warn_lay.setSpacing(4)
        right.lay.addWidget(self.warn_holder)

        self.result_stack = QWidget()
        self.result_stack_lay = QVBoxLayout(self.result_stack)
        self.result_stack_lay.setContentsMargins(0, 0, 0, 0)
        self.result_stack_lay.setSpacing(0)
        right.lay.addWidget(self.result_stack, 1)

        self.preview_w = ServerPreview()
        self.tree_scroll = ScrollArea(spacing=6)
        self.json_edit = QPlainTextEdit()
        self.json_edit.setReadOnly(True)
        self.json_edit.setFont(font(12, 400, mono=True))
        self._show_empty()

        self._refresh_dynamic()

    # ------------------------------------------------------------ état général
    def _refresh_dynamic(self) -> None:
        has_key = self.ctx.has_nvidia_key()
        if has_key:
            self.ai_pill.set("NVIDIA prêt", "ok", "sparkles")
        else:
            self.ai_pill.set("IA non configurée", "warn", "sparkles")
        # bannière clé
        while self.banner_lay.count():
            it = self.banner_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.banner = None
        if not has_key:
            fr = QFrame()
            fr.setObjectName("banner")
            bl = QHBoxLayout(fr)
            bl.setContentsMargins(14, 10, 14, 10)
            bl.setSpacing(10)
            ic = QLabel()
            ic.setPixmap(icon("key", COLORS["amber"], 16).pixmap(16, 16))
            bl.addWidget(ic)
            bl.addWidget(label("Aucune clé API NVIDIA enregistrée : la génération par IA est désactivée. La clé est stockée chiffrée dans le coffre Windows.",
                               size=12.5, color="#F2BC6B", wrap=True), 1)
            bl.addWidget(btn("Configurer la clé", "key", "soft", size="sm", on_click=lambda: self.main.navigate("settings", section="ai")))
            self.banner_lay.addWidget(fr)
        self.gen_btn.setEnabled(has_key and self.worker is None)
        # modèles
        if not self._model_loaded:
            self._load_models()
        # serveurs existants
        cur = self.improve_combo.currentData()
        self.improve_combo.blockSignals(True)
        self.improve_combo.clear()
        for s in self.ctx.list_servers():
            self.improve_combo.addItem(s["name"], s["id"])
        if cur is not None and self.improve_combo.findData(cur) >= 0:
            self.improve_combo.setCurrentIndex(self.improve_combo.findData(cur))
        if self.improve_combo.count() == 0:
            self.improve_combo.addItem("Aucun serveur existant", None)
            self.improve_chk.setEnabled(False)
            self.improve_chk.setChecked(False)
        else:
            self.improve_chk.setEnabled(True)
        self.improve_combo.blockSignals(False)
        self._refresh_history()

    def _load_models(self) -> None:
        models = self.ctx.settings.available_models()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for m in models:
            self.model_combo.addItem(m)
        idx = self.model_combo.findText(self.ctx.settings.model)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        self.model_combo.blockSignals(False)
        self.temp_spin.setValue(self.ctx.settings.temperature)
        self.tokens_spin.setValue(self.ctx.settings.max_tokens)
        self._model_loaded = True

    def _use_example(self, text: str) -> None:
        self.prompt_edit.setPlainText(text)
        self.prompt_edit.setFocus()

    # -------------------------------------------------------------- historique
    def _refresh_history(self) -> None:
        from ui.components import clear_layout
        clear_layout(self.history_box)
        rows = self.ctx.db.list_generations(limit=10)
        if not rows:
            self.history_box.addWidget(small("Aucune génération pour l'instant."))
            return
        for g in rows:
            kind = g.get("kind", "plan")
            fr = QFrame()
            fr.setObjectName("inset")
            fl = QVBoxLayout(fr)
            fl.setContentsMargins(10, 7, 10, 7)
            fl.setSpacing(2)
            top = QHBoxLayout()
            top.setSpacing(6)
            top.addWidget(Pill("Plan" if kind == "plan" else ("Image" if kind == "image" else kind), "accent" if kind == "plan" else "purple", "sparkles" if kind == "plan" else "image"))
            st = g.get("status", "success")
            ok = st == "success"
            top.addWidget(Pill("Réussie" if ok else "Échec", "ok" if ok else "err", "check" if ok else "x"))
            top.addStretch(1)
            top.addWidget(small(relative_time(g.get("created_at")), wrap=False))
            fl.addLayout(top)
            fl.addWidget(label(truncate(g.get("prompt") or "—", 70), size=12, weight=500, wrap=True))
            meta = f"{truncate(g.get('model') or '—', 34)} · {g.get('duration_ms', 0) / 1000:.1f} s"
            if g.get("tokens"):
                meta += f" · {g['tokens']} jetons"
            if not ok and g.get("error"):
                meta += f" · {truncate(g['error'], 40)}"
            fl.addWidget(small(meta, wrap=True))
            self.history_box.addWidget(fr)

    def _clear_history(self) -> None:
        if not confirm(self, "Effacer l'historique", "Effacer tout l'historique des générations (plans et images) ? Cette action est irréversible.",
                       confirm_label="Effacer", danger=True, icon_name="trash"):
            return
        self.ctx.db.clear_generations()
        self.ctx.log("ia", "Historique des générations effacé", "", "success")
        self.ctx.notify("generations")
        self._refresh_history()
        self.main.toast("Historique effacé.", "success")

    # -------------------------------------------------------------- génération
    def _generate(self) -> None:
        if self.worker is not None:
            return
        if not self.ctx.has_nvidia_key():
            self.main.navigate("settings", section="ai")
            return
        prompt = self.prompt_edit.toPlainText().strip()
        if len(prompt) < 12:
            alert(self, "Demande trop courte", "Décrivez votre serveur en quelques phrases (au moins 12 caractères) pour guider l'IA.", kind="warning")
            self.prompt_edit.setFocus()
            return
        model = self.model_combo.currentText().strip() or self.ctx.settings.model
        existing = None
        if self.improve_chk.isChecked() and self.improve_combo.currentData() is not None:
            srv = self.ctx.get_server(self.improve_combo.currentData())
            if srv and srv.get("plan"):
                existing = clone_plan(srv["plan"])
        self._set_running(True)
        self.stage_lbl.setText("Connexion à l'API NVIDIA…")
        w = FnWorker(generate_plan_task, self.ctx, prompt, model=model, existing_plan=existing,
                     temperature=self.temp_spin.value(), top_p=self.ctx.settings.top_p,
                     max_tokens=self.tokens_spin.value(), pass_progress=True)
        w.progress.connect(self._on_progress)
        w.done.connect(self._on_done)
        w.failed.connect(self._on_failed)
        self.worker = w
        self._workers.append(w)
        w.start()

    def _set_running(self, running: bool) -> None:
        self.gen_btn.setEnabled(not running and self.ctx.has_nvidia_key())
        self.gen_btn.setText("Génération en cours…" if running else "Générer le plan")
        self.progress.setVisible(running)
        self.cancel_btn.setVisible(running)
        for w in (self.prompt_edit, self.model_combo, self.temp_spin, self.tokens_spin, self.improve_chk, self.improve_combo):
            w.setEnabled(not running)
        if not running and self.improve_combo.count() and self.improve_combo.currentData() is None:
            self.improve_combo.setEnabled(False)
        elif not running:
            self.improve_combo.setEnabled(self.improve_chk.isChecked())

    def _cancel(self) -> None:
        if self.worker is not None:
            self.worker.cancel()
            self.stage_lbl.setText("Annulation demandée : la réponse en cours sera ignorée dès réception.")
            self.cancel_btn.setEnabled(False)

    def _on_progress(self, message: str) -> None:
        self.stage_lbl.setText(message)

    def _on_failed(self, msg: str) -> None:
        self.worker = None
        self.cancel_btn.setEnabled(True)
        self._set_running(False)
        self.stage_lbl.setText("La génération a échoué. Corrigez le problème puis réessayez.")
        alert(self, "Génération impossible", msg, kind="error")
        self._refresh_history()

    def _on_done(self, result: dict[str, Any]) -> None:
        was_cancelled = self.worker is not None and self.worker.is_cancelled()
        self.worker = None
        self.cancel_btn.setEnabled(True)
        self._set_running(False)
        self._refresh_history()
        if was_cancelled:
            self.stage_lbl.setText("Génération annulée. Le résultat reçu a été ignoré.")
            self.main.toast("Génération annulée.", "info")
            return
        self.result = result
        self._result_plan = result["plan"]
        dur = result.get("duration_ms", 0) / 1000
        self.stage_lbl.setText(f"Plan généré en {dur:.1f} s. Créez le serveur ou remplacez le plan d'un serveur existant.")
        self.main.toast("Plan généré par l'IA NVIDIA.", "success")
        self._show_result()

    # -------------------------------------------------------------- résultat
    def _clear_stack(self) -> None:
        """Vide la pile de résultat sans détruire les widgets permanents (aperçu, structure, JSON)."""
        permanent = (self.preview_w, self.tree_scroll, self.json_edit)
        while self.result_stack_lay.count():
            it = self.result_stack_lay.takeAt(0)
            w = it.widget()
            if w is None:
                continue
            # Détacher tout de suite : l'état vide ou l'ancien onglet ne reste pas peint sous le nouveau.
            w.setParent(None)
            if w not in permanent:
                w.deleteLater()

    def _show_empty(self) -> None:
        self._clear_stack()
        self.result_actions.setVisible(False)
        self._set_pills([])
        self.result_title.setText("Résultat")
        empty = EmptyState(
            "sparkles", "Votre plan apparaîtra ici",
            "Décrivez votre serveur à gauche, choisissez un modèle NVIDIA puis lancez la génération. "
            "Vous pourrez prévisualiser la structure, la modifier dans l'éditeur et la déployer avec votre bot.",
            color=COLORS["accent"],
        )
        self.result_stack_lay.addWidget(empty, 1)
        for tid, b in self.tab_buttons.items():
            b.setVisible(False)
        self._set_tab("preview", rebuild=False)

    def _show_result(self) -> None:
        from ui.components import clear_layout
        if not self.result or not self._result_plan:
            self._show_empty()
            return
        plan = self._result_plan
        st = count_stats(plan)
        self.result_title.setText(plan["server"]["name"])
        dur = self.result.get("duration_ms", 0) / 1000
        pills = [("accent", f"{st['roles']} rôles", "shield"), ("cyan", f"{st['categories']} catégories", "folder"),
                 ("purple", f"{st['channels']} salons", "hash"), ("muted", f"{truncate(self.result.get('model', 'IA'), 32)} · {dur:.1f} s", "cpu")]
        if self.result.get("tokens"):
            pills.append(("muted", f"{self.result['tokens']} jetons", "bolt"))
        self._set_pills(pills)
        self.result_actions.setVisible(True)
        self.replace_btn.setVisible(bool(self.ctx.list_servers()))
        self.replace_menu.clear()
        for srv in self.ctx.list_servers():
            act = self.replace_menu.addAction(f"Remplacer le plan de « {truncate(srv['name'], 40)} »")
            act.triggered.connect(lambda checked=False, sid=srv["id"]: self._replace_plan(sid))
        # Avertissements de normalisation + validation
        clear_layout(self.warn_lay)
        warnings = list(self.result.get("warnings") or [])
        errors, val_warnings = validate_plan(plan)
        all_warn = warnings + [w for w in val_warnings if w not in warnings]
        if errors or all_warn:
            txt = []
            if errors:
                txt.append("Le plan contient des points à corriger avant déploiement : " + " ; ".join(errors[:3]))
            if all_warn:
                txt.append("Ajustements : " + " ; ".join(all_warn[:4]))
            fr = QFrame()
            fr.setObjectName("banner")
            fl = QVBoxLayout(fr)
            fl.setContentsMargins(12, 8, 12, 8)
            fl.addWidget(label("  ".join(txt), size=12, color="#F2BC6B", wrap=True))
            self.warn_lay.addWidget(fr)
        self.warn_holder.setVisible(bool(errors or all_warn))

        for b in self.tab_buttons.values():
            b.setVisible(True)
        self.preview_w.set_plan(plan)
        self.tree_scroll.clear()
        self.tree_scroll.add(build_plan_tree(plan))
        self.json_edit.setPlainText(json.dumps(plan, ensure_ascii=False, indent=2))
        self._set_tab(self._tab, rebuild=False)
        self._render_tab()

    def _set_pills(self, pills: list[tuple[str, str, str]]) -> None:
        from ui.components import clear_layout
        clear_layout(self.pills_flow)
        for kind, text, ic in pills:
            self.pills_flow.addWidget(Pill(text, kind, ic))
        self.pills_wrap.setVisible(bool(pills))

    def _set_tab(self, tab: str, rebuild: bool = True) -> None:
        self._tab = tab
        for tid, b in self.tab_buttons.items():
            b.setChecked(tid == tab)
            refresh_style(b)
        if rebuild:
            self._render_tab()

    def _render_tab(self) -> None:
        if not self._result_plan:
            return
        self._clear_stack()
        if self._tab == "preview":
            self.result_stack_lay.addWidget(self.preview_w)
            self.preview_w.set_plan(self._result_plan)
        elif self._tab == "tree":
            self.result_stack_lay.addWidget(self.tree_scroll)
        else:
            self.result_stack_lay.addWidget(self.json_edit)

    def _clear_result(self) -> None:
        self.result = None
        self._result_plan = None
        self._tab = "preview"
        self.warn_holder.setVisible(False)
        self._show_empty()

    def _create_server(self) -> None:
        if not self._result_plan:
            return
        plan = clone_plan(self._result_plan)
        name = (plan["server"].get("name") or "Serveur IA").strip()
        try:
            plan["meta"]["generator"] = "ia"
            plan["meta"]["prompt"] = (self.ctx.db.list_generations(limit=1)[0].get("prompt") or "")[:2000] if self.ctx.db.list_generations(limit=1) else ""
            new_id = self.ctx.create_server(plan, template=plan.get("meta", {}).get("template"), source="ia",
                                            log_action="Serveur créé depuis le Studio IA")
        except Exception as exc:
            alert(self, "Création impossible", str(exc), kind="error")
            return
        self.main.toast(f"Serveur « {name} » créé à partir du plan IA.", "success")
        self.main.open_server(new_id, page="editor")

    def _replace_plan(self, server_id: int) -> None:
        if not self._result_plan:
            return
        srv = self.ctx.get_server(server_id)
        if not srv:
            return
        if not confirm(self, "Remplacer le plan du serveur",
                       f"Le plan actuel de « {srv['name']} » sera entièrement remplacé par le plan généré par l'IA. "
                       "Les données Discord (salons, rôles) ne sont pas modifiées tant que vous ne déployez pas. Cette action est irréversible.",
                       confirm_label="Remplacer le plan", danger=True, icon_name="warning",
                       details=f"Serveur : {srv['name']}\nLe plan existant ({srv['stats']['roles']} rôles, {srv['stats']['channels']} salons) sera écrasé."):
            return
        plan = clone_plan(self._result_plan)
        plan.setdefault("meta", {})["generator"] = "ia"
        try:
            self.ctx.save_server_plan(server_id, plan, log_action="Plan remplacé par un plan généré par l'IA")
        except Exception as exc:
            alert(self, "Remplacement impossible", str(exc), kind="error")
            return
        self.main.toast("Plan remplacé.", "success")
        self.main.open_server(server_id, page="editor")

    def _copy_json(self) -> None:
        if not self._result_plan:
            return
        QApplication.clipboard().setText(json.dumps(self._result_plan, ensure_ascii=False, indent=2))
        self.main.toast("JSON du plan copié dans le presse-papiers.", "success")

    def _export_json(self) -> None:
        if not self._result_plan:
            return
        default = f"{self._result_plan['server']['name'][:40]}.plan.json"
        path, _f = QFileDialog.getSaveFileName(self, "Exporter le plan (JSON)", default, "Plan JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(self._result_plan, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            alert(self, "Export impossible", str(exc), kind="error")
            return
        self.ctx.log("ia", "Plan exporté en JSON", path, "success")
        self.main.toast("Plan exporté.", "success")

    # -------------------------------------------------------------- hooks
    def on_show(self, **kwargs: Any) -> None:
        if kwargs.get("focus"):
            QTimer.singleShot(50, self.prompt_edit.setFocus)
        self._model_loaded = False
        self._refresh_dynamic()
        if not kwargs.get("focus"):
            self.prompt_edit.setFocus()

    def on_topic(self, topic: str) -> None:
        if topic in ("nvidia", "vault", "servers", "active_server", "generations"):
            if topic == "generations" and self.worker is not None:
                return
            self._refresh_dynamic()
            if self.result and topic in ("servers", "active_server") and self._result_plan:
                self._show_result()

    def on_close(self) -> None:
        for w in self._workers:
            w.cancel()
