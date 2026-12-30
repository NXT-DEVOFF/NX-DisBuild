"""Base de données SQLite de NX-DisBuild (fil d'exécution sécurisé par verrou)."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

from core.utils import now_iso

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS servers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    template TEXT,
    source TEXT DEFAULT 'manual',
    guild_id TEXT,
    plan_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_deployed_at TEXT
);
CREATE TABLE IF NOT EXISTS generations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL DEFAULT 'plan',
    prompt TEXT DEFAULT '',
    model TEXT DEFAULT '',
    parameters_json TEXT DEFAULT '{}',
    status TEXT DEFAULT 'success',
    error TEXT,
    duration_ms INTEGER DEFAULT 0,
    tokens INTEGER DEFAULT 0,
    server_id INTEGER,
    result_ref TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS backups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    name TEXT NOT NULL,
    file_path TEXT NOT NULL,
    schema_version INTEGER DEFAULT 1,
    size_bytes INTEGER DEFAULT 0,
    notes TEXT DEFAULT '',
    summary_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    token_ref TEXT,
    application_id TEXT,
    username TEXT,
    enabled INTEGER DEFAULT 1,
    config_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ticket_systems (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL,
    guild_id TEXT,
    key TEXT NOT NULL,
    name TEXT DEFAULT '',
    type TEXT DEFAULT 'support',
    config_json TEXT DEFAULT '{}',
    panel_guild_id TEXT,
    panel_channel_id TEXT,
    panel_message_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(server_id, key)
);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    guild_id TEXT,
    channel_id TEXT,
    panel_key TEXT,
    type TEXT DEFAULT 'support',
    subject TEXT DEFAULT '',
    opener_id TEXT,
    opener_name TEXT,
    status TEXT DEFAULT 'open',
    claimed_by TEXT,
    created_at TEXT NOT NULL,
    closed_at TEXT,
    closed_by TEXT,
    notes TEXT,
    source_bot_id INTEGER,
    remote_id INTEGER
);
CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    guild_id TEXT,
    member_id TEXT,
    member_name TEXT DEFAULT '',
    moderator TEXT DEFAULT 'Système',
    reason TEXT DEFAULT '',
    source TEXT DEFAULT 'manuel',
    active INTEGER DEFAULT 1,
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    source_bot_id INTEGER,
    remote_id INTEGER
);
CREATE TABLE IF NOT EXISTS sanctions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    guild_id TEXT,
    member_id TEXT,
    member_name TEXT DEFAULT '',
    type TEXT DEFAULT 'warn',
    reason TEXT DEFAULT '',
    duration_minutes INTEGER DEFAULT 0,
    moderator TEXT DEFAULT 'Manuel',
    source TEXT DEFAULT 'manuel',
    status TEXT DEFAULT 'Appliquée',
    created_at TEXT NOT NULL,
    source_bot_id INTEGER,
    remote_id INTEGER
);
CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    kind TEXT DEFAULT 'logo',
    prompt TEXT DEFAULT '',
    file_path TEXT DEFAULT '',
    model TEXT DEFAULT '',
    engine TEXT DEFAULT 'nim',
    width INTEGER DEFAULT 0,
    height INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT DEFAULT 'system',
    action TEXT DEFAULT '',
    target TEXT DEFAULT '',
    status TEXT DEFAULT 'success',
    details_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deploy_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER,
    guild_id TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    channel_key TEXT NOT NULL,
    content_hash TEXT DEFAULT '',
    message_id TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE(server_id, guild_id, channel_id, channel_key)
);
CREATE TABLE IF NOT EXISTS guild_configs (
    guild_id TEXT PRIMARY KEY,
    server_id INTEGER,
    channels_json TEXT DEFAULT '{}',
    config_json TEXT DEFAULT '{}',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS known_guilds (
    guild_id TEXT PRIMARY KEY,
    name TEXT,
    icon_url TEXT,
    owner INTEGER DEFAULT 0,
    bot_id INTEGER,
    fetched_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_operations_created ON operations(created_at);
CREATE INDEX IF NOT EXISTS idx_generations_created ON generations(created_at);
CREATE INDEX IF NOT EXISTS idx_tickets_guild ON tickets(guild_id);
"""


def _activity_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _activity_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text.strip() != "" else None


class Database:
    """Accès SQLite centralisé. Toutes les méthodes sont sûres entre threads."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=15)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(_SCHEMA)
            self._migrate_activity_columns()
            self._conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            self._conn.commit()

    def _migrate_activity_columns(self) -> None:
        """Ajoute les colonnes d'origine VPS (source_bot_id, remote_id) aux bases existantes."""
        for table in ("tickets", "warnings", "sanctions"):
            cols = {str(r["name"]) for r in self._conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if "source_bot_id" not in cols:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN source_bot_id INTEGER")
            if "remote_id" not in cols:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN remote_id INTEGER")
            self._conn.execute(
                f"CREATE UNIQUE INDEX IF NOT EXISTS idx_{table}_remote ON {table}(source_bot_id, remote_id)"
            )

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.commit()
                self._conn.close()
            except sqlite3.Error:
                pass

    # ------------------------------------------------------------------ socle
    def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return cur.lastrowid or 0

    def execute_many(self, sql: str, seq: Iterable[Iterable[Any]]) -> None:
        with self._lock:
            self._conn.executemany(sql, [tuple(p) for p in seq])
            self._conn.commit()

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            return [dict(r) for r in cur.fetchall()]

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            row = cur.fetchone()
            return dict(row) if row is not None else None

    # --------------------------------------------------------------- settings
    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.query_one("SELECT value FROM settings WHERE key=?", (key,))
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except (TypeError, ValueError):
            return row["value"]

    def set_setting(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    def all_settings(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for row in self.query("SELECT key, value FROM settings"):
            try:
                out[row["key"]] = json.loads(row["value"])
            except (TypeError, ValueError):
                out[row["key"]] = row["value"]
        return out

    # ---------------------------------------------------------------- servers
    def list_servers(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM servers ORDER BY updated_at DESC, id DESC")

    def get_server(self, server_id: int | None) -> dict[str, Any] | None:
        if server_id is None:
            return None
        return self.query_one("SELECT * FROM servers WHERE id=?", (server_id,))

    def create_server(self, name: str, plan_json: str, description: str = "", template: str | None = None,
                      source: str = "manual", guild_id: str | None = None) -> int:
        now = now_iso()
        return self.execute(
            "INSERT INTO servers(name, description, template, source, guild_id, plan_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (name, description, template, source, guild_id, plan_json, now, now),
        )

    def update_server(self, server_id: int, *, name: str | None = None, description: str | None = None,
                      plan_json: str | None = None, template: str | None = None, guild_id: str | None = None,
                      touch: bool = True, last_deployed_at: str | None = None) -> None:
        sets: list[str] = []
        params: list[Any] = []
        if name is not None:
            sets.append("name=?")
            params.append(name)
        if description is not None:
            sets.append("description=?")
            params.append(description)
        if plan_json is not None:
            sets.append("plan_json=?")
            params.append(plan_json)
        if template is not None:
            sets.append("template=?")
            params.append(template)
        if guild_id is not None:
            sets.append("guild_id=?")
            params.append(guild_id or None)
        if last_deployed_at is not None:
            sets.append("last_deployed_at=?")
            params.append(last_deployed_at)
        if touch:
            sets.append("updated_at=?")
            params.append(now_iso())
        if not sets:
            return
        params.append(server_id)
        self.execute(f"UPDATE servers SET {', '.join(sets)} WHERE id=?", params)

    def delete_server(self, server_id: int) -> None:
        self.execute("DELETE FROM servers WHERE id=?", (server_id,))
        self.execute("DELETE FROM ticket_systems WHERE server_id=?", (server_id,))
        self.execute("DELETE FROM deploy_messages WHERE server_id=?", (server_id,))
        self.execute("DELETE FROM guild_configs WHERE server_id=?", (server_id,))

    # ------------------------------------------------------------ generations
    def add_generation(self, kind: str, prompt: str, model: str, parameters: dict[str, Any] | None = None,
                       status: str = "success", error: str | None = None, duration_ms: int = 0,
                       tokens: int = 0, server_id: int | None = None, result_ref: str | None = None) -> int:
        return self.execute(
            "INSERT INTO generations(kind, prompt, model, parameters_json, status, error, duration_ms, tokens, server_id, result_ref, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (kind, prompt, model, json.dumps(parameters or {}, ensure_ascii=False), status, error, duration_ms,
             tokens, server_id, result_ref, now_iso()),
        )

    def list_generations(self, kind: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if kind:
            return self.query("SELECT * FROM generations WHERE kind=? ORDER BY id DESC LIMIT ?", (kind, limit))
        return self.query("SELECT * FROM generations ORDER BY id DESC LIMIT ?", (limit,))

    def count_generations(self, kind: str | None = None, status: str | None = None) -> int:
        sql = "SELECT COUNT(*) AS n FROM generations WHERE 1=1"
        params: list[Any] = []
        if kind:
            sql += " AND kind=?"
            params.append(kind)
        if status:
            sql += " AND status=?"
            params.append(status)
        row = self.query_one(sql, params)
        return int(row["n"]) if row else 0

    def clear_generations(self) -> None:
        self.execute("DELETE FROM generations")

    # ---------------------------------------------------------------- backups
    def add_backup(self, name: str, file_path: str, schema_version: int, size_bytes: int,
                   server_id: int | None, notes: str = "", summary: dict[str, Any] | None = None) -> int:
        return self.execute(
            "INSERT INTO backups(server_id, name, file_path, schema_version, size_bytes, notes, summary_json, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (server_id, name, file_path, schema_version, size_bytes, notes, json.dumps(summary or {}, ensure_ascii=False), now_iso()),
        )

    def list_backups(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM backups ORDER BY id DESC")

    def get_backup(self, backup_id: int) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM backups WHERE id=?", (backup_id,))

    def delete_backup(self, backup_id: int) -> None:
        self.execute("DELETE FROM backups WHERE id=?", (backup_id,))

    # ------------------------------------------------------------------- bots
    def list_bots(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM bots ORDER BY id")
    def get_bot(self, bot_id: int | None) -> dict[str, Any] | None:
        if bot_id is None:
            return None
        return self.query_one("SELECT * FROM bots WHERE id=?", (bot_id,))

    def add_bot(self, name: str, token_ref: str | None = None) -> int:
        now = now_iso()
        return self.execute(
            "INSERT INTO bots(name, token_ref, enabled, config_json, created_at, updated_at) VALUES(?,?,?,?,?,?)",
            (name, token_ref, 1, "{}", now, now),
        )

    def update_bot(self, bot_id: int, **fields: Any) -> None:
        allowed = {"name", "token_ref", "application_id", "username", "enabled", "config_json"}
        sets, params = [], []
        for k, v in fields.items():
            if k in allowed:
                sets.append(f"{k}=?")
                params.append(v)
        if not sets:
            return
        sets.append("updated_at=?")
        params.append(now_iso())
        params.append(bot_id)
        self.execute(f"UPDATE bots SET {', '.join(sets)} WHERE id=?", params)

    def delete_bot(self, bot_id: int) -> None:
        self.execute("DELETE FROM bots WHERE id=?", (bot_id,))

    # --------------------------------------------------------- ticket systems
    def list_ticket_systems(self, server_id: int | None = None) -> list[dict[str, Any]]:
        if server_id is not None:
            return self.query("SELECT * FROM ticket_systems WHERE server_id=? ORDER BY id", (server_id,))
        return self.query("SELECT * FROM ticket_systems ORDER BY id")

    def upsert_ticket_system(self, server_id: int, key: str, name: str, ttype: str, config: dict[str, Any],
                             guild_id: str | None = None) -> int:
        now = now_iso()
        existing = self.query_one("SELECT id FROM ticket_systems WHERE server_id=? AND key=?", (server_id, key))
        payload = json.dumps(config, ensure_ascii=False)
        if existing:
            self.execute(
                "UPDATE ticket_systems SET name=?, type=?, config_json=?, guild_id=COALESCE(?, guild_id), updated_at=? WHERE id=?",
                (name, ttype, payload, guild_id, now, existing["id"]),
            )
            return int(existing["id"])
        return self.execute(
            "INSERT INTO ticket_systems(server_id, guild_id, key, name, type, config_json, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (server_id, guild_id, key, name, ttype, payload, now, now),
        )

    def update_ticket_panel(self, ts_id: int, guild_id: str | None, channel_id: str | None, message_id: str | None) -> None:
        self.execute(
            "UPDATE ticket_systems SET panel_guild_id=?, panel_channel_id=?, panel_message_id=?, updated_at=? WHERE id=?",
            (guild_id, channel_id, message_id, now_iso(), ts_id),
        )

    def sync_ticket_system_keys(self, server_id: int, keys: list[str], guild_id: str | None = None) -> None:
        rows = self.list_ticket_systems(server_id)
        existing = {r["key"]: r for r in rows}
        for r in rows:
            if r["key"] not in keys:
                self.execute("DELETE FROM ticket_systems WHERE id=?", (r["id"],))
        for k in keys:
            if k not in existing:
                self.upsert_ticket_system(server_id, k, k, "support", {}, guild_id)

    def find_ticket_system_by_panel(self, message_id: str) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM ticket_systems WHERE panel_message_id=?", (message_id,))

    def list_ticket_systems_by_guild(self, guild_id: str) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM ticket_systems WHERE panel_guild_id=? OR guild_id=?", (guild_id, guild_id))

    # ---------------------------------------------------------------- tickets
    def add_ticket(self, server_id: int | None, guild_id: str, channel_id: str, panel_key: str, ttype: str,
                   subject: str, opener_id: str, opener_name: str) -> int:
        return self.execute(
            "INSERT INTO tickets(server_id, guild_id, channel_id, panel_key, type, subject, opener_id, opener_name, status, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (server_id, guild_id, channel_id, panel_key, ttype, subject, opener_id, opener_name, "open", now_iso()),
        )

    def update_ticket(self, ticket_id: int, **fields: Any) -> None:
        allowed = {"status", "claimed_by", "closed_at", "closed_by", "notes", "subject", "channel_id"}
        sets, params = [], []
        for k, v in fields.items():
            if k in allowed:
                sets.append(f"{k}=?")
                params.append(v)
        if not sets:
            return
        params.append(ticket_id)
        self.execute(f"UPDATE tickets SET {', '.join(sets)} WHERE id=?", params)

    def get_ticket(self, ticket_id: int) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM tickets WHERE id=?", (ticket_id,))

    def find_open_ticket_by_channel(self, channel_id: str) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM tickets WHERE channel_id=? AND status='open'", (channel_id,))

    def find_open_ticket_for_user(self, guild_id: str, opener_id: str) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM tickets WHERE guild_id=? AND opener_id=? AND status='open' ORDER BY id DESC", (guild_id, opener_id))

    def list_tickets(self, limit: int = 300, guild_id: str | None = None) -> list[dict[str, Any]]:
        if guild_id:
            return self.query("SELECT * FROM tickets WHERE guild_id=? ORDER BY id DESC LIMIT ?", (guild_id, limit))
        return self.query("SELECT * FROM tickets ORDER BY id DESC LIMIT ?", (limit,))

    # --------------------------------------------------------------- warnings
    def add_warning(self, server_id: int | None, guild_id: str | None, member_id: str | None, member_name: str,
                    moderator: str, reason: str, source: str = "manuel") -> int:
        return self.execute(
            "INSERT INTO warnings(server_id, guild_id, member_id, member_name, moderator, reason, source, active, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (server_id, guild_id, member_id, member_name, moderator, reason, source, 1, now_iso()),
        )

    def list_warnings(self, limit: int = 300) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM warnings ORDER BY id DESC LIMIT ?", (limit,))

    def revoke_warning(self, warning_id: int) -> None:
        self.execute("UPDATE warnings SET active=0, revoked_at=? WHERE id=?", (now_iso(), warning_id))

    # -------------------------------------------------------------- sanctions
    def add_sanction(self, server_id: int | None, guild_id: str | None, member_id: str | None, member_name: str,
                     stype: str, reason: str, duration_minutes: int, moderator: str, source: str = "manuel",
                     status: str = "Appliquée") -> int:
        return self.execute(
            "INSERT INTO sanctions(server_id, guild_id, member_id, member_name, type, reason, duration_minutes, moderator, source, status, created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (server_id, guild_id, member_id, member_name, stype, reason, duration_minutes, moderator, source, status, now_iso()),
        )

    def list_sanctions(self, limit: int = 300) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM sanctions ORDER BY id DESC LIMIT ?", (limit,))

    # ------------------------------------------------ activité des bots VPS
    def _resolve_activity_server(self, raw_server_id: Any, guild_id: Any,
                                 cache: dict[tuple[str, str], int | None] | None = None) -> int | None:
        """Serveur local correspondant à une ligne distante : par identifiant, sinon par guilde."""
        key = (str(raw_server_id), str(guild_id))
        if cache is not None and key in cache:
            return cache[key]
        resolved: int | None = None
        sid = _activity_int(raw_server_id)
        if sid is not None and self.get_server(sid) is not None:
            resolved = sid
        else:
            gid = _activity_text(guild_id)
            if gid:
                srv = self.query_one("SELECT id FROM servers WHERE guild_id=?", (gid,))
                if srv is not None:
                    resolved = int(srv["id"])
                else:
                    gc = self.query_one("SELECT server_id FROM guild_configs WHERE guild_id=?", (gid,))
                    if gc is not None:
                        sid2 = _activity_int(gc.get("server_id"))
                        if sid2 is not None and self.get_server(sid2) is not None:
                            resolved = sid2
        if cache is not None:
            cache[key] = resolved
        return resolved

    def apply_vps_activity(self, bot_id: int | str, activity: dict[str, Any],
                           new_items: list[dict[str, Any]] | None = None) -> dict[str, dict[str, int]]:
        """Importe les tickets, avertissements et sanctions enregistrés par un bot hébergé sur le VPS.

        L'import est idempotent : chaque ligne distante est reliée à son bot et à son identifiant distant
        (`source_bot_id`, `remote_id`) ; une ligne déjà connue est mise à jour sans doublon.
        Une révocation locale d'avertissement n'est jamais annulée par une synchronisation.
        Si `new_items` est fourni, chaque ligne nouvellement insérée y est ajoutée (résumé pour les alertes).
        """
        counts: dict[str, dict[str, int]] = {
            "tickets": {"added": 0, "updated": 0},
            "warnings": {"added": 0, "updated": 0},
            "sanctions": {"added": 0, "updated": 0},
        }
        bid = _activity_int(bot_id)
        if bid is None or not isinstance(activity, dict):
            return counts
        server_cache: dict[tuple[str, str], int | None] = {}
        with self._lock:
            try:
                for key, handler in (("tickets", self._apply_remote_ticket),
                                     ("warnings", self._apply_remote_warning),
                                     ("sanctions", self._apply_remote_sanction)):
                    rows = activity.get(key)
                    if not isinstance(rows, list):
                        continue
                    for item in rows:
                        if isinstance(item, dict):
                            handler(bid, item, counts[key], server_cache, new_items)
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
        return counts

    def _apply_remote_ticket(self, bot_id: int, item: dict[str, Any], counter: dict[str, int],
                             server_cache: dict[tuple[str, str], int | None],
                             new_items: list[dict[str, Any]] | None = None) -> None:
        remote_id = _activity_int(item.get("id"))
        if remote_id is None:
            return
        fields = {
            "server_id": self._resolve_activity_server(item.get("server_id"), item.get("guild_id"), server_cache),
            "guild_id": _activity_text(item.get("guild_id")),
            "channel_id": _activity_text(item.get("channel_id")),
            "panel_key": _activity_text(item.get("panel_key")),
            "type": str(item.get("type") or "support"),
            "subject": str(item.get("subject") or ""),
            "opener_id": _activity_text(item.get("opener_id")),
            "opener_name": str(item.get("opener_name") or ""),
            "status": str(item.get("status") or "open"),
            "claimed_by": _activity_text(item.get("claimed_by")),
            "closed_at": _activity_text(item.get("closed_at")),
            "closed_by": _activity_text(item.get("closed_by")),
            "notes": str(item.get("notes") or ""),
        }
        cols = list(fields)
        existing = self._conn.execute(
            "SELECT * FROM tickets WHERE source_bot_id=? AND remote_id=?", (bot_id, remote_id)
        ).fetchone()
        if existing is None:
            created_at = str(item.get("created_at") or "") or now_iso()
            self._conn.execute(
                "INSERT INTO tickets(server_id, guild_id, channel_id, panel_key, type, subject, opener_id, opener_name, "
                "status, claimed_by, closed_at, closed_by, notes, created_at, source_bot_id, remote_id) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                tuple(fields[c] for c in cols) + (created_at, bot_id, remote_id),
            )
            counter["added"] += 1
            if new_items is not None:
                new_items.append({
                    "kind": "tickets", "bot_id": bot_id, "remote_id": remote_id,
                    "subject": fields["subject"], "opener_name": fields["opener_name"], "opener_id": fields["opener_id"],
                })
        elif any(existing[c] != fields[c] for c in cols):
            self._conn.execute(
                f"UPDATE tickets SET {', '.join(f'{c}=?' for c in cols)} WHERE id=?",
                tuple(fields[c] for c in cols) + (existing["id"],),
            )
            counter["updated"] += 1

    def _apply_remote_warning(self, bot_id: int, item: dict[str, Any], counter: dict[str, int],
                              server_cache: dict[tuple[str, str], int | None],
                              new_items: list[dict[str, Any]] | None = None) -> None:
        remote_id = _activity_int(item.get("id"))
        if remote_id is None:
            return
        fields = {
            "server_id": self._resolve_activity_server(item.get("server_id"), item.get("guild_id"), server_cache),
            "guild_id": _activity_text(item.get("guild_id")),
            "member_id": _activity_text(item.get("member_id")),
            "member_name": str(item.get("member_name") or ""),
            "moderator": str(item.get("moderator") or "Système"),
            "reason": str(item.get("reason") or ""),
            "source": str(item.get("source") or "manuel"),
            "active": 1 if _activity_int(item.get("active")) else 0,
            "revoked_at": _activity_text(item.get("revoked_at")),
        }
        cols = list(fields)
        existing = self._conn.execute(
            "SELECT * FROM warnings WHERE source_bot_id=? AND remote_id=?", (bot_id, remote_id)
        ).fetchone()
        if existing is None:
            created_at = str(item.get("created_at") or "") or now_iso()
            self._conn.execute(
                "INSERT INTO warnings(server_id, guild_id, member_id, member_name, moderator, reason, source, active, "
                "revoked_at, created_at, source_bot_id, remote_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                tuple(fields[c] for c in cols) + (created_at, bot_id, remote_id),
            )
            counter["added"] += 1
            if new_items is not None:
                new_items.append({
                    "kind": "warnings", "bot_id": bot_id, "remote_id": remote_id,
                    "member_name": fields["member_name"], "member_id": fields["member_id"], "reason": fields["reason"],
                })
            return
        # Une révocation faite dans l'application reste valable après synchronisation.
        local_active = 1 if existing["active"] else 0
        fields["active"] = 1 if (local_active and fields["active"]) else 0
        fields["revoked_at"] = existing["revoked_at"] or fields["revoked_at"]
        if any(existing[c] != fields[c] for c in cols):
            self._conn.execute(
                f"UPDATE warnings SET {', '.join(f'{c}=?' for c in cols)} WHERE id=?",
                tuple(fields[c] for c in cols) + (existing["id"],),
            )
            counter["updated"] += 1

    def _apply_remote_sanction(self, bot_id: int, item: dict[str, Any], counter: dict[str, int],
                               server_cache: dict[tuple[str, str], int | None],
                               new_items: list[dict[str, Any]] | None = None) -> None:
        remote_id = _activity_int(item.get("id"))
        if remote_id is None:
            return
        fields = {
            "server_id": self._resolve_activity_server(item.get("server_id"), item.get("guild_id"), server_cache),
            "guild_id": _activity_text(item.get("guild_id")),
            "member_id": _activity_text(item.get("member_id")),
            "member_name": str(item.get("member_name") or ""),
            "type": str(item.get("type") or "warn"),
            "reason": str(item.get("reason") or ""),
            "duration_minutes": max(0, _activity_int(item.get("duration_minutes")) or 0),
            "moderator": str(item.get("moderator") or "Manuel"),
            "source": str(item.get("source") or "manuel"),
            "status": str(item.get("status") or "Appliquée"),
        }
        cols = list(fields)
        existing = self._conn.execute(
            "SELECT * FROM sanctions WHERE source_bot_id=? AND remote_id=?", (bot_id, remote_id)
        ).fetchone()
        if existing is None:
            created_at = str(item.get("created_at") or "") or now_iso()
            self._conn.execute(
                "INSERT INTO sanctions(server_id, guild_id, member_id, member_name, type, reason, duration_minutes, "
                "moderator, source, status, created_at, source_bot_id, remote_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                tuple(fields[c] for c in cols) + (created_at, bot_id, remote_id),
            )
            counter["added"] += 1
            if new_items is not None:
                new_items.append({
                    "kind": "sanctions", "bot_id": bot_id, "remote_id": remote_id,
                    "member_name": fields["member_name"], "member_id": fields["member_id"],
                    "type": fields["type"], "reason": fields["reason"], "duration_minutes": fields["duration_minutes"],
                })
        elif any(existing[c] != fields[c] for c in cols):
            self._conn.execute(
                f"UPDATE sanctions SET {', '.join(f'{c}=?' for c in cols)} WHERE id=?",
                tuple(fields[c] for c in cols) + (existing["id"],),
            )
            counter["updated"] += 1

    # ----------------------------------------------------------------- images
    def add_image(self, kind: str, prompt: str, file_path: str, model: str, engine: str, width: int, height: int,
                  server_id: int | None = None) -> int:
        return self.execute(
            "INSERT INTO images(server_id, kind, prompt, file_path, model, engine, width, height, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (server_id, kind, prompt, file_path, model, engine, width, height, now_iso()),
        )

    def list_images(self, limit: int = 200) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM images ORDER BY id DESC LIMIT ?", (limit,))

    def get_image(self, image_id: int) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM images WHERE id=?", (image_id,))

    def delete_image(self, image_id: int) -> None:
        self.execute("DELETE FROM images WHERE id=?", (image_id,))

    # ------------------------------------------------------------- operations
    def add_operation(self, category: str, action: str, target: str = "", status: str = "success",
                      details: dict[str, Any] | None = None) -> int:
        return self.execute(
            "INSERT INTO operations(category, action, target, status, details_json, created_at) VALUES(?,?,?,?,?,?)",
            (category, action, target, status, json.dumps(details or {}, ensure_ascii=False), now_iso()),
        )

    def list_operations(self, limit: int = 200, categories: list[str] | None = None, search: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM operations WHERE 1=1"
        params: list[Any] = []
        if categories:
            sql += " AND category IN (%s)" % ",".join("?" for _ in categories)
            params.extend(categories)
        if search:
            sql += " AND (action LIKE ? OR target LIKE ? OR details_json LIKE ?)"
            like = f"%{search}%"
            params.extend([like, like, like])
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        return self.query(sql, params)

    def count_operations(self, category: str | None = None) -> int:
        if category:
            row = self.query_one("SELECT COUNT(*) AS n FROM operations WHERE category=?", (category,))
        else:
            row = self.query_one("SELECT COUNT(*) AS n FROM operations")
        return int(row["n"]) if row else 0

    def clear_operations(self, keep_last: int = 0) -> None:
        if keep_last <= 0:
            self.execute("DELETE FROM operations")
        else:
            row = self.query_one("SELECT id FROM operations ORDER BY id DESC LIMIT 1 OFFSET ?", (keep_last - 1,))
            if row:
                self.execute("DELETE FROM operations WHERE id < ?", (row["id"],))

    # -------------------------------------------------------- deploy messages
    def get_deploy_messages(self, server_id: int, guild_id: str) -> dict[tuple[str, str], dict[str, Any]]:
        rows = self.query("SELECT * FROM deploy_messages WHERE server_id=? AND guild_id=?", (server_id, guild_id))
        return {(r["channel_id"], r["channel_key"]): r for r in rows}

    def upsert_deploy_message(self, server_id: int, guild_id: str, channel_id: str, channel_key: str,
                              content_hash: str, message_id: str) -> None:
        self.execute(
            "INSERT INTO deploy_messages(server_id, guild_id, channel_id, channel_key, content_hash, message_id, updated_at) VALUES(?,?,?,?,?,?,?) "
            "ON CONFLICT(server_id, guild_id, channel_id, channel_key) DO UPDATE SET content_hash=excluded.content_hash, message_id=excluded.message_id, updated_at=excluded.updated_at",
            (server_id, guild_id, channel_id, channel_key, content_hash, message_id, now_iso()),
        )

    # ----------------------------------------------------------- guild configs
    def save_guild_config(self, guild_id: str, server_id: int | None, channels: dict[str, str], config: dict[str, Any]) -> None:
        self.execute(
            "INSERT INTO guild_configs(guild_id, server_id, channels_json, config_json, updated_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET server_id=excluded.server_id, channels_json=excluded.channels_json, config_json=excluded.config_json, updated_at=excluded.updated_at",
            (guild_id, server_id, json.dumps(channels, ensure_ascii=False), json.dumps(config, ensure_ascii=False), now_iso()),
        )

    def get_guild_config(self, guild_id: str) -> dict[str, Any] | None:
        return self.query_one("SELECT * FROM guild_configs WHERE guild_id=?", (guild_id,))

    def list_guild_configs(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM guild_configs")

    # ------------------------------------------------------------- known guilds
    def remember_guild(self, guild_id: str, name: str, icon_url: str | None, owner: bool, bot_id: int | None) -> None:
        self.execute(
            "INSERT INTO known_guilds(guild_id, name, icon_url, owner, bot_id, fetched_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET name=excluded.name, icon_url=excluded.icon_url, owner=excluded.owner, bot_id=excluded.bot_id, fetched_at=excluded.fetched_at",
            (guild_id, name, icon_url, 1 if owner else 0, bot_id, now_iso()),
        )

    def list_known_guilds(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM known_guilds ORDER BY name COLLATE NOCASE")

    def stats(self) -> dict[str, int]:
        def _c(table: str) -> int:
            row = self.query_one(f"SELECT COUNT(*) AS n FROM {table}")
            return int(row["n"]) if row else 0
        return {
            "servers": _c("servers"), "backups": _c("backups"), "generations": _c("generations"),
            "images": _c("images"), "operations": _c("operations"), "bots": _c("bots"),
            "tickets": _c("tickets"), "warnings": _c("warnings"), "sanctions": _c("sanctions"),
        }
