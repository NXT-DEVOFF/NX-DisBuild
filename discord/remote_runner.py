#!/usr/bin/env python3
"""Bot Discord NX-DisBuild autonome, hébergé sur un VPS (service systemd).

Lit `config.json` (configuration exportée par NX-DisBuild, avec le jeton du bot) et stocke
tickets, avertissements, sanctions et opérations dans `state.db` (SQLite local).
Le comportement du bot est identique à celui lancé depuis NX-DisBuild sur un PC : même moteur
(nx_discord.runtime) : tickets, bienvenue, messages automatiques, auto-modération, journaux.
Il écrit aussi `status.json` (état du service et état réel de connexion à Discord, avec un battement
de cœur toutes les 5 secondes) : NX-DisBuild le lit par SSH pour afficher l'état de connexion du bot.
"""
from __future__ import annotations

import json
import os
import signal
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent
CONFIG_PATH = BASE / "config.json"
STATE_PATH = BASE / "state.db"
STATUS_PATH = BASE / "status.json"
STATUS_HEARTBEAT_SECONDS = 5.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, server_id INTEGER, guild_id TEXT, channel_id TEXT, panel_key TEXT,
    type TEXT, subject TEXT, opener_id TEXT, opener_name TEXT, status TEXT, claimed_by TEXT, closed_at TEXT,
    closed_by TEXT, notes TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT, server_id INTEGER, guild_id TEXT, member_id TEXT, member_name TEXT,
    moderator TEXT, reason TEXT, source TEXT, active INTEGER, created_at TEXT, revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS sanctions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, server_id INTEGER, guild_id TEXT, member_id TEXT, member_name TEXT,
    type TEXT, reason TEXT, duration_minutes INTEGER, moderator TEXT, source TEXT, status TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT, action TEXT, target TEXT, status TEXT,
    details_json TEXT, created_at TEXT
);
"""


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def status_payload(host: Any, bot_id: int, bot_name: str) -> dict[str, Any]:
    """Instantané de l'état du bot : service et état réel de la connexion à la passerelle Discord."""
    return {
        "bot_id": int(bot_id or 0),
        "bot_name": str(bot_name or ""),
        "state": str(getattr(host, "state", "") or ""),
        "message": str(getattr(host, "state_message", "") or ""),
        "connection": str(getattr(host, "connection", "disconnected") or "disconnected"),
        "connected": bool(getattr(host, "connected", False)),
        "user": str(getattr(host, "discord_user", "") or ""),
        "pid": os.getpid(),
        "updated_at": time.time(),
    }


def write_status(payload: dict[str, Any], path: str | Path = STATUS_PATH) -> None:
    """Écrit status.json atomiquement (lecture sûre par NX-DisBuild via SSH)."""
    target = Path(path)
    tmp = target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, target)


class RemoteStore:
    """Adaptateur local : expose les méthodes de la base NX-DisBuild utilisées par le moteur du bot."""

    def __init__(self, config: dict[str, Any], state_path: str | Path | None = None):
        self._config = config or {}
        self._guilds = self._config.get("guilds") if isinstance(self._config.get("guilds"), dict) else {}
        raw_systems = self._config.get("ticket_systems")
        self._systems = [s for s in raw_systems if isinstance(s, dict)] if isinstance(raw_systems, list) else []
        self._lock = threading.RLock()
        path = str(state_path or STATE_PATH)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    # ------------------------------------------------------------- requêtes (config)
    def get_guild_config(self, guild_id: str) -> dict[str, Any] | None:
        g = self._guilds.get(str(guild_id))
        if not isinstance(g, dict):
            return None
        return {
            "guild_id": str(guild_id), "server_id": g.get("server_id"),
            "channels_json": json.dumps(g.get("channels") or {}, ensure_ascii=False),
            "config_json": json.dumps(g.get("config") or {}, ensure_ascii=False),
            "updated_at": self._config.get("generated_at"),
        }

    def _ts_row(self, ts: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": ts.get("id"), "key": ts.get("key"), "name": ts.get("name"), "type": ts.get("type"),
            "server_id": ts.get("server_id"), "guild_id": ts.get("guild_id"),
            "panel_guild_id": ts.get("panel_guild_id"), "panel_channel_id": ts.get("panel_channel_id"),
            "panel_message_id": ts.get("panel_message_id"),
            "config_json": json.dumps(ts.get("config") or {}, ensure_ascii=False),
        }

    def find_ticket_system_by_panel(self, message_id: str) -> dict[str, Any] | None:
        for ts in self._systems:
            mid = ts.get("panel_message_id")
            if mid is not None and str(mid) == str(message_id):
                return self._ts_row(ts)
        return None

    def list_ticket_systems_by_guild(self, guild_id: str) -> list[dict[str, Any]]:
        gid = str(guild_id)
        out = []
        for ts in self._systems:
            if str(ts.get("guild_id") or "") == gid or str(ts.get("panel_guild_id") or "") == gid:
                out.append(self._ts_row(ts))
        return out

    def list_ticket_systems(self, server_id: int | None = None) -> list[dict[str, Any]]:
        out = []
        for ts in self._systems:
            if server_id is None or ts.get("server_id") == server_id:
                out.append(self._ts_row(ts))
        return out

    # ------------------------------------------------------------------- tickets
    def add_ticket(self, server_id: int | None, guild_id: str, channel_id: str, panel_key: str, ttype: str,
                   subject: str, opener_id: str, opener_name: str) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO tickets(server_id, guild_id, channel_id, panel_key, type, subject, opener_id, opener_name, status, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (server_id, guild_id, channel_id, panel_key, ttype, subject, opener_id, opener_name, "open", _now()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def update_ticket(self, ticket_id: int, **fields: Any) -> None:
        allowed = {"status", "claimed_by", "closed_at", "closed_by", "notes", "subject", "channel_id"}
        sets, params = [], []
        for key, value in fields.items():
            if key in allowed:
                sets.append(f"{key}=?")
                params.append(value)
        if not sets:
            return
        params.append(ticket_id)
        with self._lock:
            self._conn.execute(f"UPDATE tickets SET {', '.join(sets)} WHERE id=?", params)
            self._conn.commit()

    def _one(self, sql: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def find_open_ticket_by_channel(self, channel_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM tickets WHERE channel_id=? AND status='open'", (str(channel_id),))

    def find_open_ticket_for_user(self, guild_id: str, opener_id: str) -> dict[str, Any] | None:
        return self._one(
            "SELECT * FROM tickets WHERE guild_id=? AND opener_id=? AND status='open' ORDER BY id DESC LIMIT 1",
            (str(guild_id), str(opener_id)),
        )

    # --------------------------------------------------- avertissements / sanctions
    def add_warning(self, server_id: int | None, guild_id: str | None, member_id: str | None, member_name: str,
                    moderator: str, reason: str, source: str = "manuel") -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO warnings(server_id, guild_id, member_id, member_name, moderator, reason, source, active, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (server_id, guild_id, member_id, member_name, moderator, reason, source, 1, _now()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def add_sanction(self, server_id: int | None, guild_id: str | None, member_id: str | None, member_name: str,
                     stype: str, reason: str, duration_minutes: int, moderator: str, source: str = "manuel",
                     status: str = "Appliquée") -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO sanctions(server_id, guild_id, member_id, member_name, type, reason, duration_minutes, moderator, source, status, created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (server_id, guild_id, member_id, member_name, stype, reason, duration_minutes, moderator, source, status, _now()),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def add_operation(self, category: str, action: str, target: str = "", status: str = "success",
                      details: dict[str, Any] | None = None) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO operations(category, action, target, status, details_json, created_at) VALUES(?,?,?,?,?,?)",
                (category, action, target, status, json.dumps(details or {}, ensure_ascii=False), _now()),
            )
            self._conn.commit()
            return int(cur.lastrowid)


def _is_permanent_error(message: str) -> bool:
    """Erreurs qui ne disparaîtront pas en redémarrant (jeton refusé, intents manquants)."""
    low = (message or "").lower()
    return any(key in low for key in (
        "jeton de bot invalide", "jeton du bot est invalide", "authentification discord refusée",
        "intents privilégiés", "improper token",
    ))


def main() -> int:
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"[ERREUR] Configuration illisible ({CONFIG_PATH}) : {exc}", flush=True)
        return 2
    if not isinstance(config, dict):
        print("[ERREUR] Configuration invalide.", flush=True)
        return 2
    token = str(config.get("token") or "").strip()
    if not token:
        print("[ERREUR] Jeton de bot absent de config.json.", flush=True)
        return 2
    bot_name = str(config.get("bot_name") or "bot")
    bot_id = int(config.get("bot_id") or 0)

    sys.path.insert(0, str(BASE))
    try:
        from nx_discord.runtime import BotHost
    except Exception as exc:  # noqa: BLE001
        print(f"[ERREUR] Moteur du bot introuvable : {exc}", flush=True)
        return 2

    store = RemoteStore(config)
    status_lock = threading.Lock()
    status_ref: dict[str, Any] = {}

    def _write_status() -> None:
        host_obj = status_ref.get("host")
        if host_obj is None:
            return
        try:
            payload = status_payload(host_obj, bot_id, bot_name)
            with status_lock:
                write_status(payload)
        except Exception:
            pass

    def _on_state(_bot_id: int, state: str, message: str) -> None:
        print(f"[ETAT] {state} - {message}", flush=True)
        _write_status()

    def _on_log(_bot_id: int, level: str, message: str) -> None:
        print(f"[{str(level).upper()}] {message}", flush=True)

    host = BotHost(bot_id, bot_name, token, store, on_state=_on_state, on_log=_on_log, on_event=lambda _topic: None)
    status_ref["host"] = host
    stop = threading.Event()

    def _handle_signal(_signum: int, _frame: Any) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    print(f"NX-DisBuild - démarrage du bot « {bot_name} » (id {bot_id})…", flush=True)
    host.start()
    _write_status()
    exit_code = 0
    last_heartbeat = time.monotonic()
    try:
        while not stop.wait(1.0):
            if time.monotonic() - last_heartbeat >= STATUS_HEARTBEAT_SECONDS:
                last_heartbeat = time.monotonic()
                _write_status()
            if not host.is_running():
                # Thread arrêté : erreur définitive (jeton refusé…) → code 0, service arrêté proprement ;
                # erreur passagère (réseau, Discord indisponible) ou arrêt inattendu → code 1, systemd relance.
                if host.state != "error" or not _is_permanent_error(host.state_message):
                    exit_code = 1
                break
    finally:
        host.stop()
        _write_status()
        store.close()
        print("NX-DisBuild - bot arrêté.", flush=True)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
