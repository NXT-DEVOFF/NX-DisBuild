"""Contexte applicatif : base de données, paramètres, coffre, opérations métier partagées."""
from __future__ import annotations

import copy
import json
import logging
import logging.handlers
import os
from typing import Any, Callable

from core import paths
from core.plan import (
    count_stats, find_channel, normalize_plan, plan_fingerprint, clone_plan,
)
from core.settings import Settings
from core.utils import now_iso
from database.db import Database
from security.vault import Vault, VaultError

NVIDIA_KEY = "nvidia_api_key"
BOT_TOKEN_PREFIX = "bot_token_"


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            from security.redact import redact
            record.msg = redact(record.getMessage())
            record.args = ()
        except Exception:
            pass
        return True


class AppContext:
    """Point d'accès unique aux services de l'application (indépendant de Qt)."""

    def __init__(self, data_dir: str | None = None):
        if data_dir:
            os.environ["NXDISBUILD_DATA_DIR"] = str(data_dir)
        paths.ensure_dirs()
        self.paths = paths
        self.db = Database(paths.db_path())
        self.settings = Settings(self.db)
        self.vault = Vault(paths.vault_dir())
        self._notifier: Callable[[str], None] | None = None
        self.logger = self._setup_logging()
        self._recover_state()

    # ------------------------------------------------------------- journalisation
    def _setup_logging(self) -> logging.Logger:
        logger = logging.getLogger("nxdisbuild")
        logger.setLevel(logging.INFO)
        if logger.handlers:
            return logger
        log_file = paths.logs_dir() / "nxdisbuild.log"
        handler = logging.handlers.RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        handler.addFilter(RedactFilter())
        logger.addHandler(handler)
        logger.propagate = False
        return logger

    # -------------------------------------------------------------- notifications
    def set_notifier(self, fn: Callable[[str], None] | None) -> None:
        self._notifier = fn

    def notify(self, topic: str) -> None:
        if self._notifier:
            try:
                self._notifier(topic)
            except Exception as exc:  # une page défaillante ne doit pas bloquer le reste
                self.logger.warning("Notification %s en échec : %s", topic, exc)

    # ------------------------------------------------------------------- démarrage
    def _recover_state(self) -> None:
        servers = self.db.list_servers()
        ids = {s["id"] for s in servers}
        active = self.settings.get("active_server_id")
        if active not in ids:
            self.settings.set("active_server_id", servers[0]["id"] if servers else None)

    # ----------------------------------------------------------- opérations (log)
    def log(self, category: str, action: str, target: str = "", status: str = "success", details: dict[str, Any] | None = None) -> None:
        try:
            self.db.add_operation(category, action, target, status, details or {})
        except Exception as exc:
            self.logger.error("Écriture du journal impossible : %s", exc)
        self.notify("operations")

    # ------------------------------------------------------------------- serveurs
    def _row_to_server(self, row: dict[str, Any] | None) -> dict[str, Any] | None:
        if not row:
            return None
        try:
            plan = json.loads(row["plan_json"])
        except (TypeError, ValueError):
            plan = None
        out = {
            "id": row["id"], "name": row["name"], "description": row.get("description") or "",
            "template": row.get("template"), "source": row.get("source") or "manual",
            "guild_id": row.get("guild_id"), "plan": plan,
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "last_deployed_at": row.get("last_deployed_at"),
        }
        if isinstance(plan, dict):
            out["stats"] = count_stats(plan)
        return out

    def list_servers(self) -> list[dict[str, Any]]:
        out = []
        for row in self.db.list_servers():
            srv = self._row_to_server(row)
            if srv and isinstance(srv.get("plan"), dict):
                out.append(srv)
        out.sort(key=lambda s: s["name"].lower())
        return out

    def get_server(self, server_id: int | None) -> dict[str, Any] | None:
        if server_id is None:
            return None
        return self._row_to_server(self.db.get_server(server_id))

    def active_server_id(self) -> int | None:
        sid = self.settings.get("active_server_id")
        if sid is not None and self.db.get_server(sid) is None:
            servers = self.db.list_servers()
            sid = servers[0]["id"] if servers else None
            self.settings.set("active_server_id", sid)
        return sid

    def active_server(self) -> dict[str, Any] | None:
        return self.get_server(self.active_server_id())

    def set_active_server(self, server_id: int | None) -> None:
        if server_id is not None and self.db.get_server(server_id) is None:
            return
        self.settings.set("active_server_id", server_id)
        self.notify("active_server")
        self.notify("servers")

    def _unique_server_name(self, name: str, exclude_id: int | None = None) -> str:
        existing = {s["name"].lower() for s in self.db.list_servers() if s["id"] != exclude_id}
        name = (name or "Serveur sans nom").strip()[:95] or "Serveur sans nom"
        if name.lower() not in existing:
            return name
        i = 2
        while f"{name} ({i})".lower() in existing:
            i += 1
        return f"{name} ({i})"

    def create_server(self, plan: dict[str, Any], *, template: str | None = None, source: str = "manual",
                      make_active: bool = True, log_action: str = "Serveur créé") -> int:
        norm, _warnings = normalize_plan(plan)
        name = self._unique_server_name(norm["server"]["name"])
        norm["server"]["name"] = name
        server_id = self.db.create_server(
            name=name, description=norm["server"].get("description", ""), template=template,
            source=source, plan_json=json.dumps(norm, ensure_ascii=False),
        )
        self.sync_ticket_systems(server_id, norm)
        if make_active or self.active_server_id() is None:
            self.settings.set("active_server_id", server_id)
            self.notify("active_server")
        self.log("serveur", log_action, name, "success", {"server_id": server_id, "source": source})
        self.notify("servers")
        return server_id

    def save_server_plan(self, server_id: int, plan: dict[str, Any], *, touch: bool = True,
                         log_action: str | None = None, notify: bool = True) -> dict[str, Any]:
        """Normalise, enregistre le plan et synchronise les systèmes de tickets et la configuration du bot."""
        norm, warnings = normalize_plan(plan)
        existing = self.db.get_server(server_id)
        if existing is None:
            raise ValueError("Serveur introuvable.")
        name = self._unique_server_name(norm["server"]["name"], exclude_id=server_id)
        norm["server"]["name"] = name
        self.db.update_server(
            server_id, name=name, description=norm["server"].get("description", ""),
            plan_json=json.dumps(norm, ensure_ascii=False), template=norm["meta"].get("template"),
            touch=touch,
        )
        self.sync_ticket_systems(server_id, norm)
        self.rebuild_guild_config(server_id, norm)
        if log_action:
            self.log("serveur", log_action, name, "success", {"server_id": server_id})
        if notify:
            self.notify("servers")
            self.notify(f"server:{server_id}")
        row = self.db.get_server(server_id)
        return {"plan": norm, "warnings": warnings, "updated_at": row["updated_at"] if row else None}

    def delete_server(self, server_id: int) -> None:
        srv = self.db.get_server(server_id)
        if not srv:
            return
        self.db.delete_server(server_id)
        if self.settings.get("active_server_id") == server_id:
            remaining = self.db.list_servers()
            self.settings.set("active_server_id", remaining[0]["id"] if remaining else None)
            self.notify("active_server")
        self.log("serveur", "Serveur supprimé", srv["name"], "success", {"server_id": server_id})
        self.notify("servers")

    def duplicate_server(self, server_id: int) -> int | None:
        srv = self.get_server(server_id)
        if not srv or not srv.get("plan"):
            return None
        plan = clone_plan(srv["plan"])
        plan["server"]["name"] = f"{srv['name']} (copie)"
        plan.setdefault("meta", {})["generator"] = "manual"
        return self.create_server(plan, template=srv.get("template"), source="duplicate", log_action="Configuration dupliquée")

    # -------------------------------------------------------------- tickets (sync)
    def sync_ticket_systems(self, server_id: int, plan: dict[str, Any]) -> None:
        systems = plan.get("ticket_systems", []) or []
        keys = [t["key"] for t in systems if t.get("key")]
        self.db.sync_ticket_system_keys(server_id, keys)
        for ts in systems:
            if not ts.get("key"):
                continue
            self.db.upsert_ticket_system(server_id, ts["key"], ts.get("name", ts["key"]), ts.get("type", "support"), ts)

    # ------------------------------------------------------- configuration du bot
    @staticmethod
    def build_guild_config(plan: dict[str, Any], channels_map: dict[str, str], guild_name: str) -> dict[str, Any]:
        welcome = dict(plan.get("welcome") or {})
        ck = welcome.get("channel_key")
        welcome["channel_id"] = channels_map.get(ck) if ck else None
        moderation = dict(plan.get("moderation") or {})
        lk = moderation.get("log_channel_key")
        moderation["log_channel_id"] = channels_map.get(lk) if lk else None
        autos = []
        for a in plan.get("auto_messages", []) or []:
            b = dict(a)
            b["channel_ids"] = [channels_map[k] for k in a.get("channel_keys", []) if k in channels_map]
            autos.append(b)
        return {
            "server_name": plan["server"]["name"],
            "guild_name": guild_name,
            "welcome": welcome,
            "moderation": moderation,
            "auto_messages": autos,
            "ticket_category_names": {t["key"]: t.get("category_name") or "TICKETS" for t in plan.get("ticket_systems", [])},
            "updated_at": now_iso(),
        }

    def rebuild_guild_config(self, server_id: int, plan: dict[str, Any] | None = None) -> None:
        srv_row = self.db.get_server(server_id)
        if not srv_row or not srv_row.get("guild_id"):
            return
        if plan is None:
            srv = self.get_server(server_id)
            plan = srv.get("plan") if srv else None
        if not plan:
            return
        guild_id = srv_row["guild_id"]
        existing = self.db.get_guild_config(guild_id)
        maps = {"channels": {}, "roles": {}}
        if existing:
            try:
                loaded = json.loads(existing.get("channels_json") or "{}")
                if isinstance(loaded, dict):
                    maps["channels"] = loaded.get("channels", {}) if "channels" in loaded else loaded
                    maps["roles"] = loaded.get("roles", {})
            except (TypeError, ValueError):
                pass
        config = self.build_guild_config(plan, maps["channels"], srv_row["name"])
        self.db.save_guild_config(guild_id, server_id, maps, config)

    def apply_deploy_report(self, server_id: int, report: dict[str, Any]) -> None:
        """Enregistre le résultat d'un déploiement : guild, correspondances salons/rôles, messages publiés."""
        guild_id = str(report["guild_id"])
        srv = self.get_server(server_id)
        if not srv:
            return
        plan = srv["plan"]
        self.db.update_server(server_id, guild_id=guild_id, last_deployed_at=now_iso())
        existing = self.db.get_guild_config(guild_id)
        maps = {"channels": {}, "roles": {}}
        if existing:
            try:
                loaded = json.loads(existing.get("channels_json") or "{}")
                maps = {"channels": dict(loaded.get("channels", {})), "roles": dict(loaded.get("roles", {}))}
            except (TypeError, ValueError):
                pass
        maps["channels"].update({str(k): str(v) for k, v in (report.get("channels_map") or {}).items()})
        maps["roles"].update({str(k): str(v) for k, v in (report.get("roles_map") or {}).items()})
        config = self.build_guild_config(plan, maps["channels"], report.get("guild_name") or srv["name"])
        self.db.save_guild_config(guild_id, server_id, maps, config)

        # Messages publiés (pour mise à jour idempotente)
        for msg in report.get("messages", []) or []:
            channel_id, channel_key, message_id = msg.get("channel_id"), msg.get("channel_key"), msg.get("message_id")
            if channel_id and channel_key and message_id:
                self.db.upsert_deploy_message(server_id, guild_id, str(channel_id), channel_key, msg.get("content_hash", ""), str(message_id))
                if msg.get("ticket_key"):
                    ts = next((t for t in self.db.list_ticket_systems(server_id) if t["key"] == msg["ticket_key"]), None)
                    if ts:
                        self.db.update_ticket_panel(ts["id"], guild_id, str(channel_id), str(message_id))
        self.notify("servers")
        self.notify(f"server:{server_id}")
        self.notify("tickets")

    # ----------------------------------------------------------------------- IA
    def has_nvidia_key(self) -> bool:
        return self.vault.has_secret(NVIDIA_KEY)

    def get_nvidia_key(self) -> str | None:
        try:
            return self.vault.get_secret(NVIDIA_KEY)
        except VaultError:
            return None

    def set_nvidia_key(self, value: str) -> None:
        self.vault.set_secret(NVIDIA_KEY, value)
        self.notify("vault")
        self.notify("nvidia")

    def delete_nvidia_key(self) -> None:
        self.vault.delete_secret(NVIDIA_KEY)
        self.notify("vault")
        self.notify("nvidia")

    def nim_client(self):
        from ai.nim_client import NimClient, NimError
        key = self.get_nvidia_key()
        if not key:
            raise NimError("missing_key", "Aucune clé API NVIDIA n'est enregistrée. Ajoutez-la dans Paramètres → Intelligence artificielle.")
        return NimClient(key, self.settings.api_url)

    def image_client(self):
        from ai.image_client import ImageClient, ImageError
        key = self.get_nvidia_key()
        if not key:
            raise ImageError("missing_key", "Aucune clé API NVIDIA n'est enregistrée. Ajoutez-la dans Paramètres → Intelligence artificielle.")
        return ImageClient(key, self.settings.image_base_url)

    # ------------------------------------------------------------------- divers
    def server_name_for(self, server_id: int | None) -> str:
        srv = self.get_server(server_id)
        return srv["name"] if srv else "—"

    def close(self) -> None:
        self.db.close()
