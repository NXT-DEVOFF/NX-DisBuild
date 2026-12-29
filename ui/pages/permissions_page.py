"""Gestionnaire visuel des permissions : rôles, conflits détectés et accès par salon."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from core.permissions import (
    EVERYONE, PERMISSION_BY_KEY, PRESETS, access_info, apply_conflict_fix, detect_conflicts, effective_permissions,
    perm_label,
)
from core.plan import clone_plan, find_category, find_channel, find_role, ordered_roles, reorder_roles
from ui.components import (
    Card, ColorButton, EmptyState, FlowLayout, PageHeader, Pill, ScrollArea, Switch, btn, clear_layout, confirm,
    h3, icon_button, label, muted, row, section_label, small, alert,
)
from ui.icons import icon
from ui.theme import COLORS, refresh_style
from ui.widgets_plan import PermissionChecklist, edit_overwrite, role_color_pixmap

_SEV = {
    "danger": ("err", "x", "#FF858A"),
    "warning": ("warn", "warning", "#F2BC6B"),
    "info": ("muted", "info", COLORS["text2"]),
}
_ACCESS_KIND = {"allowed": ("ok", "check"), "denied": ("err", "lock"), "custom": ("accent", "edit"), "inherited": ("muted", "minus")}


class PermissionsPage(QWidget):
    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self.server_id: int | None = None
        self.plan: dict[str, Any] | None = None
        self.dirty = False
        self._loading = False
        self._saving = False
        self._body_built = False
        self.sel_role: str | None = None
        self._matrix_timer = QTimer(self)
        self._matrix_timer.setSingleShot(True)
        self._matrix_timer.setInterval(160)
        self._matrix_timer.timeout.connect(self._rebuild_matrix)
        self._conf_timer = QTimer(self)
        self._conf_timer.setSingleShot(True)
        self._conf_timer.setInterval(260)
        self._conf_timer.timeout.connect(self._rebuild_conflicts)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(12)
        self.header = PageHeader("Permissions", "Gérez les permissions des rôles, détectez les conflits et ajustez l'accès de chaque salon.")
        self.dirty_pill = Pill("Enregistré", "muted", "check")
        self.header.add_action(self.dirty_pill)
        self.header.add_action(btn("Annuler les modifications", "undo", "ghost", on_click=self._revert))
        self.header.add_action(btn("Enregistrer", "save", "primary", on_click=lambda: self._save(manual=True)))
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
            self.plan = None
            self._set_dirty(False)
            self.body_lay.addWidget(EmptyState(
                "shield", "Aucun serveur actif",
                "Créez ou sélectionnez un serveur pour gérer ses permissions.",
                btn("Ouvrir le Studio IA", "sparkles", "primary", on_click=lambda: self.main.navigate("studio")),
            ))
            return
        self.server_id = srv["id"]
        self.plan = clone_plan(srv["plan"])
        self.sel_role = next((r["key"] for r in self.plan["roles"] if not r.get("everyone")), "everyone")
        self._set_dirty(False)
        self._build_body()

    def _build_body(self) -> None:
        if self._body_built or self.plan is None:
            return
        self._body_built = True
        split = QHBoxLayout()
        split.setSpacing(12)
        self.body_lay.addLayout(split, 1)

        # gauche : rôles + conflits
        left = Card(padding=12, spacing=8)
        left.setFixedWidth(300)
        left.add_title("Rôles", "users")
        self.roles_scroll = ScrollArea(spacing=3, margins=(0, 0, 4, 0))
        left.lay.addWidget(self.roles_scroll, 1)
        self.role_info = small("")
        left.lay.addWidget(self.role_info)
        split.addWidget(left)

        # droite : conflits + permissions + accès par salon
        self.right_scroll = ScrollArea(spacing=12)
        split.addWidget(self.right_scroll, 1)

        # --- Conflits
        self.conf_card = Card(padding=16, spacing=8)
        ch = QHBoxLayout()
        ch.addWidget(h3("Conflits & points d'attention"))
        ch.addStretch(1)
        self.conf_summary = small("", wrap=False)
        ch.addWidget(self.conf_summary)
        self.conf_card.lay.addLayout(ch)
        self.conf_box = QVBoxLayout()
        self.conf_box.setSpacing(6)
        self.conf_card.lay.addLayout(self.conf_box)
        self.right_scroll.add(self.conf_card)

        # --- Permissions du rôle
        self.perm_card = Card(padding=16, spacing=10)
        ph = QHBoxLayout()
        self.perm_title = h3("Permissions du rôle")
        ph.addWidget(self.perm_title)
        ph.addStretch(1)
        self.perm_admin_pill = Pill("Administrateur", "warn", "warning")
        ph.addWidget(self.perm_admin_pill)
        self.perm_card.lay.addLayout(ph)
        from core.permissions import PRESETS as _P
        self.preset_info = small("Préréglages disponibles : " + " · ".join(k for k in _P if k != "Aucune") + ". L'option « Administrateur (permission Administrateur) » donne tous les droits au rôle : à réserver aux dirigeants.")
        self.perm_card.lay.addWidget(self.preset_info)
        self.checklist = PermissionChecklist(confirm_cb=self._confirm_perm)
        self.checklist.changed.connect(self._on_checklist_changed)
        self.perm_card.lay.addWidget(self.checklist)
        self.right_scroll.add(self.perm_card)

        # --- Accès par salon
        self.matrix_card = Card(padding=16, spacing=8)
        mh = QHBoxLayout()
        mh.addWidget(h3("Accès par salon"))
        mh.addStretch(1)
        mh.addWidget(small("Cliquez sur « Ajuster » pour créer ou modifier une surcharge.", wrap=False))
        self.matrix_card.lay.addLayout(mh)
        self.matrix_box = QVBoxLayout()
        self.matrix_box.setSpacing(4)
        self.matrix_card.lay.addLayout(self.matrix_box)
        self.right_scroll.add(self.matrix_card)
        self.right_scroll.add(None)

        self._rebuild_roles_list()
        self._show_role()
        self._rebuild_conflicts()

    # ------------------------------------------------------------ rôles
    def _rebuild_roles_list(self) -> None:
        self.roles_scroll.clear()
        if not self.plan:
            return
        roles = ordered_roles(self.plan)
        non_ev = sorted([r for r in roles if not r.get("everyone")], key=lambda r: r.get("position", 0), reverse=True)
        everyone = [r for r in roles if r.get("everyone")]
        for r in non_ev + everyone:
            selected = r["key"] == self.sel_role
            b = QPushButton()
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(36)
            b.setStyleSheet(
                "QPushButton { text-align: left; padding: 0 10px; border-radius: 8px; background: %s; border: 1px solid %s; color: %s; font-weight: 600; }"
                "QPushButton:hover { background: #1D2532; }"
                % ("rgba(109,124,255,0.16)" if selected else "transparent", COLORS["accent"] if selected else "transparent",
                   "#FFFFFF" if selected else "#C9D0DC")
            )
            b.setIcon(role_color_pixmap(r.get("color", "#99AAB5"), 10))
            b.setIconSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(12, 12))
            perms = r.get("permissions") or {}
            n = sum(1 for v in perms.values() if v)
            star = "  ·  Admin" if perms.get("administrator") and not r.get("everyone") else ""
            b.setText(f"  {r['name']}{star}    ({n})")
            b.clicked.connect(lambda checked=False, k=r["key"]: self._select_role(k))
            self.roles_scroll.add(b)

    def _current_role(self) -> dict[str, Any] | None:
        if not self.plan or not self.sel_role:
            return None
        return find_role(self.plan, self.sel_role)

    def _select_role(self, key: str) -> None:
        self.sel_role = key
        self._rebuild_roles_list()
        self._show_role()

    def _show_role(self) -> None:
        role = self._current_role()
        if role is None:
            return
        self._loading = True
        self.perm_title.setText(f"Permissions de « {role['name']} »")
        self.checklist.set_role(role)
        self._loading = False
        self.perm_admin_pill.setVisible(bool((role.get("permissions") or {}).get("administrator")))
        n = sum(1 for v in (role.get("permissions") or {}).values() if v)
        if role.get("everyone"):
            self.role_info.setText(f"@everyone : rôle de base, {n} permission(s). Les surcharges de salons s'ajoutent à ces permissions.")
        else:
            self.role_info.setText(f"{n} permission(s) accordée(s). Les surcharges de salons s'ajoutent à ces permissions.")
        self._rebuild_matrix()

    def _confirm_perm(self, key: str) -> bool:
        role = self._current_role()
        info = PERMISSION_BY_KEY.get(key, {})
        if not self.ctx.settings.get("confirm_sensitive", True) or role is None:
            return True
        return confirm(
            self, "Permission sensible",
            f"Autoriser « {info.get('label', key)} » pour le rôle « {role['name']} » ?",
            confirm_label="Autoriser", danger=info.get("danger", 0) >= 3, icon_name="warning",
            details=(info.get("desc", "") + "\n\nCette permission donne des droits étendus sur le serveur Discord.").strip(),
        )

    def _on_checklist_changed(self) -> None:
        if self._loading:
            return
        role = self._current_role()
        if role is None:
            return
        self.perm_admin_pill.setVisible(bool((role.get("permissions") or {}).get("administrator")))
        self._set_dirty(True)
        self._matrix_timer.start()
        self._conf_timer.start()

    # ------------------------------------------------------------ conflits
    def _rebuild_conflicts(self) -> None:
        if not self.plan or not self._body_built:
            return
        clear_layout(self.conf_box)
        conflicts = detect_conflicts(self.plan)
        n_d = len([c for c in conflicts if c["severity"] == "danger"])
        n_w = len([c for c in conflicts if c["severity"] == "warning"])
        n_i = len(conflicts) - n_d - n_w
        self.conf_summary.setText(f"{n_d} critique(s) · {n_w} avertissement(s) · {n_i} info(s)")
        if not conflicts:
            r = QHBoxLayout()
            r.setSpacing(8)
            ic = QLabel()
            ic.setPixmap(icon("check", COLORS["green"], 15).pixmap(15, 15))
            r.addWidget(ic)
            r.addWidget(label("Aucun conflit détecté : les permissions du serveur sont cohérentes.", size=12.5, color="#74E08E"))
            r.addStretch(1)
            self.conf_box.addLayout(r)
            return
        order = {"danger": 0, "warning": 1, "info": 2}
        for c in sorted(conflicts, key=lambda x: order.get(x["severity"], 3))[:12]:
            kind, icn, color = _SEV.get(c["severity"], _SEV["info"])
            fr = QFrame()
            fr.setObjectName("inset")
            fl = QHBoxLayout(fr)
            fl.setContentsMargins(10, 8, 10, 8)
            fl.setSpacing(10)
            ic = QLabel()
            ic.setPixmap(icon(icn, color, 15).pixmap(15, 15))
            ic.setFixedSize(18, 18)
            fl.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
            txt = QVBoxLayout()
            txt.setSpacing(2)
            txt.addWidget(label(c["title"], size=12.5, weight=700, wrap=True))
            txt.addWidget(small(c["detail"], wrap=True))
            if c.get("role_key"):
                rk = c["role_key"]
                txt.addWidget(btn("Voir le rôle", "arrow-right", "link", size="xs",
                                  on_click=lambda checked=False, k=rk: self._select_role(k if k == "everyone" else k)))
            fl.addLayout(txt, 1)
            if c.get("fix"):
                # Le bouton transmet son état (bool) au callback : le premier paramètre le reçoit.
                def _fix(_checked: bool = False, cc: dict[str, Any] = c) -> None:
                    if apply_conflict_fix(self.plan, cc):
                        self._set_dirty(True)
                        self._rebuild_roles_list()
                        self._show_role()
                        self._rebuild_conflicts()
                        self.main.toast("Conflit corrigé.", "success")
                    else:
                        self.main.toast("Impossible d'appliquer cette correction.", "warning")
                fl.addWidget(btn("Corriger", "wand", "soft", size="sm", on_click=_fix), 0, Qt.AlignmentFlag.AlignTop)
            self.conf_box.addWidget(fr)
        if len(conflicts) > 12:
            self.conf_box.addWidget(small(f"… et {len(conflicts) - 12} autre(s) point(s) d'attention."))

    # ------------------------------------------------------------ matrice d'accès
    def _rebuild_matrix(self) -> None:
        if not self.plan or not self._body_built:
            return
        clear_layout(self.matrix_box)
        role = self._current_role()
        if role is None:
            return
        rk = role["key"]
        for cat in self.plan.get("categories", []):
            cat_info = access_info(self.plan, rk, cat, None)
            row_w = QWidget()
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(4, 8, 4, 2)
            rl.setSpacing(8)
            ic = QLabel()
            ic.setPixmap(icon("folder", "#E8A33D", 14).pixmap(14, 14))
            rl.addWidget(ic)
            rl.addWidget(label(cat["name"], size=12, weight=700, color=COLORS["text2"], wrap=False), 1)
            self._add_access_widgets(rl, cat_info, cat, cat["name"])
            self.matrix_box.addWidget(row_w)
            for ch in cat.get("channels", []):
                info = access_info(self.plan, rk, cat, ch)
                row_w = QWidget()
                rl = QHBoxLayout(row_w)
                rl.setContentsMargins(22, 3, 4, 3)
                rl.setSpacing(8)
                ic = QLabel()
                ic.setPixmap(icon("hash" if ch.get("type") != "voice" else "volume", COLORS["text3"], 13).pixmap(13, 13))
                rl.addWidget(ic)
                nm = label(("# " if ch.get("type") != "voice" else "🔊 ") + ch["name"], size=12.5, wrap=False)
                nm.setToolTip(ch.get("topic") or "")
                rl.addWidget(nm, 1)
                self._add_access_widgets(rl, info, ch, ch["name"])
                self.matrix_box.addWidget(row_w)

    def _add_access_widgets(self, rl: QHBoxLayout, info: dict[str, Any], container: dict[str, Any], name: str) -> None:
        kind, icn = _ACCESS_KIND.get(info["status"], _ACCESS_KIND["inherited"])
        pill = Pill(info["label"], kind, icn)
        pill.setToolTip("Autorisé : le rôle voit le salon." if info["view"] else "Refusé : le rôle ne voit pas ce salon.")
        rl.addWidget(pill)
        write_pill = Pill("Écriture" if info["can_write"] else "Lecture seule", "cyan" if info["can_write"] else "muted", "edit" if info["can_write"] else "eye")
        write_pill.setVisible(bool(info["view"]))
        if not info["view"]:
            rl.addSpacing(74)
        rl.addWidget(write_pill)
        rl.addWidget(btn("Ajuster", "sliders", "ghost", size="xs", tooltip="Modifier la surcharge de ce rôle sur ce salon",
                         on_click=lambda checked=False, c=container, n=name: self._adjust(c, n)))

    def _adjust(self, container: dict[str, Any], name: str) -> None:
        role = self._current_role()
        if role is None or self.plan is None:
            return
        target = EVERYONE if role.get("everyone") else f"role:{role['key']}"
        label_txt = f"la catégorie « {name} »" if any(c is container for c in self.plan.get("categories", [])) else f"le salon « #{name} »"
        if edit_overwrite(self.window(), self.plan, container, target, label_txt):
            self._set_dirty(True)
            self._matrix_timer.start()
            self._conf_timer.start()

    # ------------------------------------------------------------ état / save
    def _set_dirty(self, dirty: bool) -> None:
        self.dirty = dirty
        if dirty:
            self.dirty_pill.set("Modifications non enregistrées", "warn", "edit")
        else:
            self.dirty_pill.set("Enregistré", "muted", "check")

    def _revert(self) -> None:
        if not self.dirty:
            self.main.toast("Aucune modification à annuler.", "info")
            return
        if not confirm(self, "Annuler les modifications", "Rétablir les permissions enregistrées du serveur ? Les modifications non enregistrées seront perdues.",
                       confirm_label="Annuler les modifications", danger=True, icon_name="undo"):
            return
        key = self.sel_role
        self._refresh_page()
        if key and self.plan and find_role(self.plan, key):
            self.sel_role = key
            self._rebuild_roles_list()
            self._show_role()
        self.main.toast("Modifications annulées.", "info")

    def _save(self, manual: bool = False) -> bool:
        if not self.server_id or self.plan is None or self._saving:
            return False
        self._saving = True
        try:
            res = self.ctx.save_server_plan(self.server_id, clone_plan(self.plan), log_action="Permissions enregistrées")
        except Exception as exc:
            alert(self, "Enregistrement impossible", str(exc), kind="error")
            return False
        finally:
            self._saving = False
        key = self.sel_role
        self.plan = res["plan"]
        self._set_dirty(False)
        self.sel_role = key if key and find_role(self.plan, key) else next((r["key"] for r in self.plan["roles"] if not r.get("everyone")), "everyone")
        self._rebuild_roles_list()
        self._show_role()
        self._rebuild_conflicts()
        if manual:
            self.main.toast("Permissions enregistrées.", "success")
        return True

    # ------------------------------------------------------------ hooks
    def on_show(self, **kwargs: Any) -> None:
        srv = self.ctx.active_server()
        new_id = srv["id"] if srv else None
        if new_id != self.server_id:
            if self.dirty:
                self.main.toast("Serveur changé : modifications non enregistrées ignorées.", "warning")
            self._refresh_page()
        elif self.plan is not None and not self.dirty:
            # Recharger si le plan a changé ailleurs (éditeur, IA…)
            fingerprint = __import__("core.plan", fromlist=["plan_fingerprint"]).plan_fingerprint(srv["plan"])
            import hashlib
            cur = hashlib.sha256(__import__("json").dumps(self.plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            if fingerprint != cur:
                key = self.sel_role
                self._refresh_page()
                if key and self.plan and find_role(self.plan, key):
                    self.sel_role = key
                    self._rebuild_roles_list()
                    self._show_role()
                    self._rebuild_conflicts()

    def on_topic(self, topic: str) -> None:
        if self._saving:
            return
        if topic in ("active_server", "servers"):
            srv = self.ctx.active_server()
            new_id = srv["id"] if srv else None
            if new_id != self.server_id:
                self._refresh_page()
        elif topic.startswith("server:"):
            return
