"""Gestion des sauvegardes : création, export, import, restauration.

Une sauvegarde contient uniquement la STRUCTURE d'un serveur (rôles, catégories, salons, permissions,
contenus rédigés, configuration des tickets). Elle ne contient jamais les messages, les membres ou
d'autres données auxquelles l'application n'a pas accès en dehors du plan qu'elle a conçu.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core import paths
from core.plan import count_stats, normalize_plan, plan_fingerprint
from core.utils import now_iso

BACKUP_FORMAT = "nxdisbuild.backup"
BACKUP_VERSION = 1
SCOPE_NOTE = (
    "Sauvegarde de structure uniquement : rôles, catégories, salons, permissions et contenus rédigés. "
    "Les messages existants, les membres et l'historique du serveur Discord ne sont pas copiés."
)


class BackupError(Exception):
    """Erreur de sauvegarde ou de restauration (message utilisateur)."""


def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "sauvegarde").lower()).strip("-")
    return (s or "sauvegarde")[:40]


def _stamp() -> str:
    return now_iso().replace("-", "").replace(":", "").replace(" ", "-")


def safe_backup_path(name: str, folder: Path | None = None) -> Path:
    folder = folder or paths.backups_dir()
    folder.mkdir(parents=True, exist_ok=True)
    base = f"nxdisbuild_{_stamp()}_{_slug(name)}"
    path = folder / f"{base}.json"
    i = 2
    while path.exists():
        path = folder / f"{base}_{i}.json"
        i += 1
    return path


def build_payload(server: dict[str, Any], name: str, notes: str = "") -> dict[str, Any]:
    plan = server.get("plan")
    if not isinstance(plan, dict):
        raise BackupError("Ce serveur n'a pas de plan valide à sauvegarder.")
    return {
        "app": "NX-DisBuild",
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "exported_at": now_iso(),
        "name": name,
        "server_name": plan.get("server", {}).get("name", server.get("name", "")),
        "template": server.get("template"),
        "notes": notes,
        "scope": "structure_only",
        "scope_note": SCOPE_NOTE,
        "stats": count_stats(plan),
        "checksum": plan_fingerprint(plan),
        "plan": plan,
    }


def create_backup(ctx, server_id: int, name: str | None = None, notes: str = "") -> dict[str, Any]:
    """Crée une sauvegarde JSON du serveur configuré et l'enregistre dans la base."""
    srv = ctx.get_server(server_id)
    if not srv:
        raise BackupError("Serveur introuvable.")
    bname = (name or f"{srv['name']} — {now_iso()[:16]}").strip()[:120]
    payload = build_payload(srv, bname, notes)
    path = safe_backup_path(bname)
    try:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        raise BackupError(f"Impossible d'écrire le fichier de sauvegarde : {exc}") from exc
    size = path.stat().st_size
    backup_id = ctx.db.add_backup(bname, str(path), BACKUP_VERSION, size, server_id, notes, payload["stats"])
    ctx.log("sauvegarde", "Sauvegarde créée", bname, "success", {"backup_id": backup_id, "serveur": srv["name"]})
    ctx.notify("backups")
    return ctx.db.get_backup(backup_id) or {}


def parse_backup_data(data: Any) -> tuple[dict[str, Any], list[str]]:
    """Valide le contenu d'une sauvegarde et retourne (plan normalisé, avertissements)."""
    if not isinstance(data, dict):
        raise BackupError("Fichier de sauvegarde invalide : un objet JSON est attendu.")
    plan_raw: Any = None
    if isinstance(data.get("plan"), dict):
        if data.get("app") not in (None, "NX-DisBuild") or data.get("format") not in (None, BACKUP_FORMAT):
            raise BackupError("Ce fichier provient d'une autre application ou d'un format inconnu.")
        plan_raw = data["plan"]
    elif "categories" in data and "server" in data:
        plan_raw = data  # plan brut exporté
    else:
        raise BackupError("Fichier de sauvegarde invalide : la clé « plan » est absente.")
    try:
        plan, warnings = normalize_plan(plan_raw)
    except Exception as exc:
        raise BackupError(f"Le plan de la sauvegarde est illisible : {exc}") from exc
    stats = count_stats(plan)
    if stats["categories"] == 0 and stats["channels"] == 0:
        raise BackupError("La sauvegarde ne contient aucune catégorie ni aucun salon exploitable.")
    return plan, warnings


def read_backup_file(path: str | Path) -> tuple[dict[str, Any] | None, dict[str, Any], list[str]]:
    """Lit un fichier de sauvegarde. Retourne (enveloppe ou None, plan normalisé, avertissements)."""
    p = Path(path)
    if not p.exists():
        raise BackupError(f"Fichier introuvable : {p}")
    try:
        raw_text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise BackupError(f"Lecture impossible du fichier : {exc}") from exc
    if len(raw_text) > 20_000_000:
        raise BackupError("Fichier trop volumineux (limite 20 Mo).")
    try:
        data = json.loads(raw_text)
    except ValueError as exc:
        raise BackupError(f"Le fichier n'est pas un JSON valide : {exc}") from exc
    plan, warnings = parse_backup_data(data)
    envelope = data if isinstance(data.get("plan"), dict) else None
    return envelope, plan, warnings


def import_backup_file(ctx, source_path: str | Path) -> dict[str, Any]:
    """Importe un fichier de sauvegarde externe dans la bibliothèque de l'application."""
    src = Path(source_path)
    envelope, plan, _warnings = read_backup_file(src)
    name = str((envelope or {}).get("name") or f"{plan['server']['name']} (importée)")[:120]
    dest = safe_backup_path(name)
    payload = build_payload(
        {"name": plan["server"]["name"], "template": plan.get("meta", {}).get("template"), "plan": plan},
        name, str((envelope or {}).get("notes") or "Importée depuis un fichier externe."),
    )
    try:
        dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        raise BackupError(f"Impossible d'enregistrer la sauvegarde importée : {exc}") from exc
    backup_id = ctx.db.add_backup(name, str(dest), BACKUP_VERSION, dest.stat().st_size, None,
                                  str((envelope or {}).get("notes") or "Importée depuis un fichier externe."), payload["stats"])
    ctx.log("sauvegarde", "Sauvegarde importée", name, "success", {"backup_id": backup_id, "source": src.name})
    ctx.notify("backups")
    return ctx.db.get_backup(backup_id) or {}


def load_backup_plan(backup_row: dict[str, Any]) -> dict[str, Any]:
    _env, plan, _warnings = read_backup_file(backup_row["file_path"])
    return plan


def export_backup_file(backup_row: dict[str, Any], destination: str | Path) -> Path:
    """Copie le fichier de sauvegarde vers un emplacement choisi par l'utilisateur."""
    src = Path(backup_row["file_path"])
    if not src.exists():
        raise BackupError("Le fichier de sauvegarde est introuvable sur le disque.")
    dest = Path(destination)
    if dest.suffix.lower() != ".json":
        dest = dest.with_suffix(".json")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src.read_bytes())
    except OSError as exc:
        raise BackupError(f"Export impossible : {exc}") from exc
    return dest


def restore_backup(ctx, backup_id: int, mode: str = "new", target_server_id: int | None = None) -> int:
    """Restaure une sauvegarde.

    mode = "new"     : crée un nouveau serveur configuré à partir de la sauvegarde ;
    mode = "replace" : remplace le plan du serveur `target_server_id` (après confirmation côté interface).
    Retourne l'identifiant du serveur créé ou mis à jour.
    """
    row = ctx.db.get_backup(backup_id)
    if not row:
        raise BackupError("Sauvegarde introuvable.")
    plan = load_backup_plan(row)
    if mode == "replace":
        if target_server_id is None or ctx.get_server(target_server_id) is None:
            raise BackupError("Serveur cible introuvable pour la restauration.")
        plan.setdefault("meta", {})
        ctx.save_server_plan(target_server_id, plan, log_action=f"Structure restaurée depuis « {row['name']} »")
        ctx.log("sauvegarde", "Sauvegarde restaurée", f"{row['name']} → serveur #{target_server_id}", "success", {"backup_id": backup_id, "mode": "replace"})
        ctx.notify("backups")
        return target_server_id
    orig_name = (plan["server"].get("name") or row["name"] or "Serveur restauré").strip()
    plan["server"]["name"] = f"{orig_name[:85]} (restauré)"
    new_id = ctx.create_server(plan, template=plan.get("meta", {}).get("template") or row.get("server_id") and None,
                               source="restauration", log_action=f"Structure restaurée depuis « {row['name']} »")
    ctx.log("sauvegarde", "Sauvegarde restaurée", f"{row['name']} → nouveau serveur", "success", {"backup_id": backup_id, "mode": "new", "server_id": new_id})
    ctx.notify("backups")
    return new_id


def delete_backup(ctx, backup_id: int, delete_file: bool = True) -> None:
    row = ctx.db.get_backup(backup_id)
    if not row:
        return
    if delete_file:
        try:
            Path(row["file_path"]).unlink(missing_ok=True)
        except OSError:
            pass
    ctx.db.delete_backup(backup_id)
    ctx.log("sauvegarde", "Sauvegarde supprimée", row["name"], "success", {"backup_id": backup_id})
    ctx.notify("backups")


def backup_summary(backup_row: dict[str, Any]) -> dict[str, Any]:
    """Résumé lisible d'une sauvegarde (sans lire le fichier si possible)."""
    try:
        summary = json.loads(backup_row.get("summary_json") or "{}")
    except (TypeError, ValueError):
        summary = {}
    exists = Path(backup_row["file_path"]).exists()
    return {"name": backup_row["name"], "created_at": backup_row["created_at"], "size_bytes": backup_row.get("size_bytes", 0),
            "notes": backup_row.get("notes") or "", "stats": summary, "file_exists": exists, "file_path": backup_row["file_path"]}
