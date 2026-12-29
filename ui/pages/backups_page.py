"""Page Sauvegardes : création, import, export, restauration et suppression des sauvegardes de structure."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QRadioButton, QVBoxLayout, QWidget,
)

from backups.manager import (
    BackupError, backup_summary, create_backup, delete_backup, export_backup_file, import_backup_file,
    restore_backup,
)
from core import paths
from core.utils import format_bytes, human_datetime, now_iso, open_in_explorer
from ui.components import (
    AppDialog, Card, EmptyState, IconTile, PageHeader, Pill, ScrollArea, TextPromptDialog, alert, btn, confirm,
    label, muted, row, small,
)
from ui.icons import pixmap
from ui.theme import COLORS


def _safe_filename(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (name or "sauvegarde").strip()).strip("_")
    return (s or "sauvegarde")[:60]


class RestoreDialog(AppDialog):
    """Choix du mode de restauration : nouveau serveur ou remplacement d'un serveur existant."""

    def __init__(self, parent: QWidget | None, backup_name: str, servers: list[dict[str, Any]]):
        super().__init__(parent, "Restaurer la sauvegarde", icon_name="undo", width=540, icon_color=COLORS["accent"])
        self.mode: str = "new"
        self.target_server_id: int | None = None
        self.add_text(
            f"Restauration de « {backup_name} ». La sauvegarde contient uniquement la structure et la configuration "
            "du serveur : aucune donnée Discord (messages, membres) n'est copiée ni supprimée.",
            muted_style=True,
        )

        box = QFrame()
        box.setObjectName("inset")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(14, 12, 14, 12)
        bl.setSpacing(10)

        self.radio_new = QRadioButton("Créer un nouveau serveur configuré à partir de la sauvegarde")
        self.radio_new.setChecked(True)
        bl.addWidget(self.radio_new)

        self.radio_replace = QRadioButton("Remplacer le plan d'un serveur existant")
        self.radio_replace.setEnabled(bool(servers))
        bl.addWidget(self.radio_replace)

        self.combo = QComboBox()
        for srv in servers:
            self.combo.addItem(srv["name"], srv["id"])
        self.combo.setEnabled(False)
        bl.addWidget(self.combo)

        if not servers:
            bl.addWidget(small("Aucun serveur enregistré : seul un nouveau serveur peut être créé."))
        else:
            bl.addWidget(small("Le serveur choisi reçoit le plan restauré. Sa correspondance Discord existante (salons, rôles) est conservée."))

        self.body.addWidget(box)

        self._warn_lbl = label(
            "Le remplacement écrase la configuration NX-DisBuild actuelle du serveur cible. "
            "Aucune donnée Discord n'est modifiée tant que vous ne déployez pas.",
            size=12, color="#F2BC6B", wrap=True,
        )
        self._warn_lbl.setVisible(False)
        self.body.addWidget(self._warn_lbl)

        self.radio_new.toggled.connect(self._sync)
        self.radio_replace.toggled.connect(self._sync)

        self.add_footer("Annuler", "ghost", close_after=False, on_click=self.reject)
        self.add_footer("Continuer", "primary", icon_name="arrow-right", default=True, on_click=self._collect)

    def _sync(self) -> None:
        replace = self.radio_replace.isChecked()
        self.combo.setEnabled(replace)
        self._warn_lbl.setVisible(replace and self.combo.count() > 0)

    def _collect(self) -> None:
        if self.radio_replace.isChecked() and self.combo.count() > 0:
            self.mode = "replace"
            self.target_server_id = self.combo.currentData()
        else:
            self.mode = "new"
            self.target_server_id = None


class BackupsPage(QWidget):
    def __init__(self, main: Any):
        super().__init__()
        self.main = main
        self.ctx = main.ctx
        self._refreshing = False

        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(22, 16, 22, 16)
        self.root.setSpacing(14)

        self.header = PageHeader(
            "Sauvegardes",
            "Créez, exportez, importez et restaurez des sauvegardes de la structure de vos serveurs.",
        )
        self.header.add_action(btn("Dossier", "folder", "ghost", tooltip="Ouvrir le dossier des sauvegardes", on_click=self._open_folder))
        self.header.add_action(btn("Importer un fichier…", "upload", "soft", on_click=self._import_file))
        self.header.add_action(btn("Sauvegarder le serveur actif", "archive", "primary", on_click=self._save_active))
        self.root.addWidget(self.header)

        self.root.addWidget(self._build_banner())

        self.scroll = ScrollArea(spacing=12)
        self.root.addWidget(self.scroll, 1)

    # ------------------------------------------------------------------ UI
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
            "Une sauvegarde contient la structure et la configuration du serveur : rôles, catégories, salons, "
            "permissions, contenus rédigés, tickets et modération. Elle ne copie jamais les messages, les membres "
            "ni aucune donnée hébergée par Discord.",
            size=12.5, color=COLORS["text2"], wrap=True,
        )
        lay.addWidget(txt, 1)
        return banner

    # -------------------------------------------------------------- hooks page
    def on_show(self, **kwargs: Any) -> None:
        self.refresh()

    def on_topic(self, topic: str) -> None:
        if topic in ("backups", "servers", "active_server"):
            self.refresh()

    def on_close(self) -> None:
        pass

    # ------------------------------------------------------------- rafraîchir
    def refresh(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            self._rebuild_list()
        finally:
            self._refreshing = False

    def _rebuild_list(self) -> None:
        self.scroll.clear()
        try:
            rows = self.ctx.db.list_backups()
        except Exception as exc:  # base indisponible : message clair plutôt qu'un crash
            self.scroll.add(EmptyState("warning", "Sauvegardes illisibles", f"Impossible de lire la liste des sauvegardes : {exc}", color=COLORS["red"]))
            return
        if not rows:
            action = btn("Sauvegarder le serveur actif", "archive", "primary", on_click=self._save_active)
            empty = EmptyState(
                "archive",
                "Aucune sauvegarde",
                "Sauvegardez la structure de votre serveur actif pour la retrouver, l'exporter ou la restaurer plus tard.",
                action,
            )
            for lb in empty.findChildren(QLabel):
                if isinstance(lb, QLabel) and lb.wordWrap() and lb.text():
                    lb.setFixedWidth(470)
            self.scroll.add(empty)
            self.scroll.add(None)
            return
        for b in rows:
            self.scroll.add(self._backup_card(b))
        self.scroll.add(None)

    def _backup_card(self, row_: dict[str, Any]) -> Card:
        bid = row_["id"]
        try:
            summary = backup_summary(row_)
        except Exception:
            summary = {"stats": {}, "file_exists": False, "notes": "", "size_bytes": row_.get("size_bytes", 0)}
        stats = summary.get("stats") if isinstance(summary.get("stats"), dict) else {}
        stats = stats.get("stats") if isinstance(stats.get("stats"), dict) else stats
        file_exists = bool(summary.get("file_exists", False))

        srv = self.ctx.get_server(row_.get("server_id")) if row_.get("server_id") is not None else None
        srv_name = srv["name"] if srv else "Serveur d'origine supprimé"

        card = Card(padding=16, spacing=10)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(IconTile("archive", COLORS["accent"], 42, 20), 0, Qt.AlignmentFlag.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(4)
        title_lbl = label(row_.get("name") or "Sauvegarde", size=14, weight=700, wrap=True)
        title_lbl.setWordWrap(True)
        info.addWidget(title_lbl)

        meta_parts: list[Any] = [
            Pill(srv_name[:42], "accent", "server"),
            small(human_datetime(row_.get("created_at")), wrap=False),
            small("·", wrap=False),
            small(format_bytes(summary.get("size_bytes", row_.get("size_bytes"))), wrap=False),
        ]
        if not file_exists:
            meta_parts.append(Pill("Fichier introuvable", "warn", "warning"))
        meta = row(*meta_parts, None, spacing=8)
        info.addWidget(meta)

        notes = (row_.get("notes") or "").strip()
        if notes:
            n_lbl = label(notes, size=12.5, color=COLORS["text2"], wrap=True)
            info.addWidget(n_lbl)

        stat_bits: list[str] = []
        if stats:
            stat_bits.append(f"{int(stats.get('roles', 0) or 0)} rôle(s)")
            stat_bits.append(f"{int(stats.get('categories', 0) or 0)} catégorie(s)")
            stat_bits.append(f"{int(stats.get('channels', 0) or 0)} salon(s)")
            stat_bits.append(f"{int(stats.get('ticket_systems', 0) or 0)} système(s) de tickets")
        if not file_exists:
            stat_bits.append("Le fichier .json a été déplacé ou supprimé du dossier des sauvegardes.")
        if stat_bits:
            info.addWidget(small("  ·  ".join(stat_bits)))
        top.addLayout(info, 1)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        restore_btn = btn("Restaurer", "undo", "primary", size="sm", tooltip="Restaurer cette sauvegarde", on_click=lambda checked=False, r=row_: self._restore(r))
        export_btn = btn("Exporter", "download", "ghost", size="sm", tooltip="Copier le fichier de sauvegarde vers un autre emplacement", on_click=lambda checked=False, r=row_: self._export(r))
        delete_btn = btn("Supprimer", "trash", "danger", size="sm", tooltip="Supprimer définitivement cette sauvegarde", on_click=lambda checked=False, r=row_: self._delete(r))
        if not file_exists:
            restore_btn.setEnabled(False)
            export_btn.setEnabled(False)
        actions.addWidget(restore_btn)
        actions.addWidget(export_btn)
        actions.addWidget(delete_btn)
        top.addLayout(actions)
        card.lay.addLayout(top)
        return card

    # ---------------------------------------------------------------- actions
    def _open_folder(self) -> None:
        try:
            open_in_explorer(paths.backups_dir())
        except Exception as exc:
            self.main.toast(f"Dossier des sauvegardes inaccessible : {exc}", "error")

    def _save_active(self) -> None:
        srv = self.ctx.active_server()
        if not srv or not srv.get("plan"):
            self.main.toast("Aucun serveur actif : créez ou sélectionnez un serveur d'abord.", "warning")
            return
        default_name = f"{srv['name']} — {now_iso()[:16]}"
        dlg = TextPromptDialog(
            self,
            "Nouvelle sauvegarde",
            fields=[
                {"key": "name", "label": "Nom de la sauvegarde", "default": default_name[:110], "placeholder": "Nom de la sauvegarde"},
                {"key": "notes", "label": "Notes (facultatif)", "type": "textarea", "default": "", "placeholder": "Ex. : version avant refonte des salons…", "height": 74},
            ],
            icon_name="archive",
            confirm_label="Sauvegarder",
            intro="La sauvegarde enregistre la structure du serveur actif (« " + srv["name"] + " ») dans un fichier JSON local.",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        name = (dlg.values.get("name") or "").strip() or default_name
        notes = (dlg.values.get("notes") or "").strip()
        try:
            row_ = create_backup(self.ctx, srv["id"], name=name, notes=notes)
        except BackupError as exc:
            alert(self, "Sauvegarde impossible", str(exc), kind="error")
            return
        except Exception as exc:
            alert(self, "Sauvegarde impossible", f"Erreur inattendue : {exc}", kind="error")
            return
        self.main.toast(f"Sauvegarde « {row_.get('name', name)} » créée.", "success")
        self.refresh()

    def _import_file(self) -> None:
        start_dir = str(Path.home())
        path, _filter = QFileDialog.getOpenFileName(
            self, "Importer une sauvegarde", start_dir, "Sauvegardes NX-DisBuild (*.json *.nxbackup);;Tous les fichiers (*)",
        )
        if not path:
            return
        try:
            row_ = import_backup_file(self.ctx, path)
        except BackupError as exc:
            alert(self, "Import impossible", str(exc), kind="error")
            return
        except Exception as exc:
            alert(self, "Import impossible", f"Erreur inattendue : {exc}", kind="error")
            return
        self.main.toast(f"Sauvegarde importée : « {row_.get('name', '—')} ».", "success")
        self.refresh()

    def _restore(self, row_: dict[str, Any]) -> None:
        if not Path(row_.get("file_path", "")).exists():
            alert(self, "Fichier introuvable", "Le fichier de sauvegarde est introuvable sur le disque. Il a peut-être été déplacé ou supprimé.", kind="warning")
            return
        servers = self.ctx.list_servers()
        dlg = RestoreDialog(self, row_.get("name") or "Sauvegarde", servers)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        if dlg.mode == "replace":
            target = self.ctx.get_server(dlg.target_server_id)
            if target is None:
                alert(self, "Serveur introuvable", "Le serveur cible n'existe plus.", kind="error")
                return
            ok = confirm(
                self,
                "Remplacer le plan du serveur",
                f"Le plan du serveur « {target['name']} » va être remplacé par la sauvegarde « {row_.get('name')} ».",
                confirm_label="Remplacer le plan",
                danger=True,
                details="La configuration actuelle de ce serveur dans NX-DisBuild sera écrasée. "
                        "Les salons et rôles déjà déployés sur Discord ne sont pas supprimés : ils seront mis à jour au prochain déploiement.",
            )
            if not ok:
                return
        else:
            ok = confirm(
                self,
                "Créer un serveur depuis la sauvegarde",
                f"Un nouveau serveur sera créé à partir de « {row_.get('name')} ».",
                confirm_label="Créer le serveur",
                details="La structure restaurée pourra être modifiée puis déployée sur Discord quand vous le souhaitez.",
            )
            if not ok:
                return
        try:
            server_id = restore_backup(self.ctx, row_["id"], mode=dlg.mode, target_server_id=dlg.target_server_id)
        except BackupError as exc:
            alert(self, "Restauration impossible", str(exc), kind="error")
            return
        except Exception as exc:
            alert(self, "Restauration impossible", f"Erreur inattendue : {exc}", kind="error")
            return
        srv = self.ctx.get_server(server_id)
        self.main.toast(f"Sauvegarde restaurée : « {srv['name'] if srv else '—'} ».", "success")
        self.refresh()
        try:
            self.main.open_server(server_id, page="editor")
        except Exception:
            pass

    def _export(self, row_: dict[str, Any]) -> None:
        src = Path(row_.get("file_path", ""))
        if not src.exists():
            alert(self, "Fichier introuvable", "Le fichier de sauvegarde est introuvable sur le disque.", kind="warning")
            return
        suggested = str(Path.home() / f"{_safe_filename(row_.get('name') or 'sauvegarde')}.json")
        dest, _filter = QFileDialog.getSaveFileName(self, "Exporter la sauvegarde", suggested, "Sauvegarde JSON (*.json)")
        if not dest:
            return
        try:
            out = export_backup_file(row_, dest)
        except BackupError as exc:
            alert(self, "Export impossible", str(exc), kind="error")
            return
        except Exception as exc:
            alert(self, "Export impossible", f"Erreur inattendue : {exc}", kind="error")
            return
        self.main.toast(f"Sauvegarde exportée vers {out}", "success")

    def _delete(self, row_: dict[str, Any]) -> None:
        ok = confirm(
            self,
            "Supprimer la sauvegarde",
            f"Supprimer définitivement la sauvegarde « {row_.get('name')} » ?",
            confirm_label="Supprimer",
            danger=True,
            details="Le fichier JSON sera effacé du dossier des sauvegardes. Les serveurs déjà restaurés depuis cette sauvegarde ne sont pas affectés.",
        )
        if not ok:
            return
        try:
            delete_backup(self.ctx, row_["id"], delete_file=True)
        except Exception as exc:
            alert(self, "Suppression impossible", f"Erreur inattendue : {exc}", kind="error")
            return
        self.main.toast("Sauvegarde supprimée.", "success")
        self.refresh()
