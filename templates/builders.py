"""Constructeurs déclaratifs pour les modèles de serveurs (rôles, salons, contenus)."""
from __future__ import annotations

import copy
from typing import Any, Iterable

from core.plan import (
    DEFAULT_EVERYONE_PERMS, SCHEMA_VERSION, default_content, default_everyone_role,
    default_moderation, default_welcome, normalize_plan,
)
from core.permissions import ADMIN_PERMS, MEMBER_PERMS, MODERATOR_PERMS

# Jeux de permissions usuels
P_MEMBER = list(MEMBER_PERMS)
P_MOD = list(MODERATOR_PERMS) + ["manage_threads"]
P_ADMIN = list(ADMIN_PERMS) + ["pin_messages", "bypass_slowmode", "manage_threads", "manage_events", "create_public_threads"]
P_ADMIN_NO_BAN = [p for p in P_ADMIN if p != "ban_members"]
P_FOUNDER = ["administrator"]
P_BOT = ["view_channel", "send_messages", "embed_links", "attach_files", "read_message_history", "add_reactions",
         "use_application_commands", "manage_messages", "manage_channels", "manage_roles"]
P_READ_ONLY = ["view_channel", "read_message_history", "add_reactions", "use_application_commands"]
P_VOICE = ["view_channel", "connect", "speak", "use_voice_activation", "stream"]

# Permissions accordées aux rôles staff dans les salons privés
STAFF_ALLOW = ["view_channel", "send_messages", "read_message_history", "attach_files", "embed_links",
               "add_reactions", "use_application_commands", "send_messages_in_threads"]
STAFF_READ = ["view_channel", "read_message_history", "add_reactions", "use_application_commands"]
MEMBER_ALLOW = ["view_channel", "send_messages", "read_message_history", "attach_files", "embed_links",
                "add_reactions", "use_application_commands", "send_messages_in_threads", "create_public_threads"]
VOICE_ALLOW = ["view_channel", "connect", "speak", "use_voice_activation", "stream"]
VOICE_STAGE_ALLOW = ["view_channel", "connect", "request_to_speak", "use_voice_activation"]
READONLY_DENY = ["send_messages", "send_messages_in_threads", "create_public_threads", "attach_files", "embed_links"]


# ---------------------------------------------------------------------------
# Briques de base
# ---------------------------------------------------------------------------
def E(*perms: Any) -> list[str]:
    """Concatène et déduplique des permissions (listes ou chaînes)."""
    out: list[str] = []
    for p in perms:
        items = p if isinstance(p, (list, tuple, set)) else [p]
        for item in items:
            if item and item not in out:
                out.append(item)
    return out


def without(perms: Iterable[str], *remove: str) -> list[str]:
    rem = set(remove)
    return [p for p in perms if p not in rem]


def R(key: str, name: str, color: str, perms: Iterable[str] = (), *, hoist: bool = False, mentionable: bool = False,
      desc: str = "") -> dict[str, Any]:
    return {"key": key, "name": name, "color": color, "permissions": list(perms), "hoist": hoist,
            "mentionable": mentionable, "description": desc}


def OW(target: str, allow: Iterable[str] = (), deny: Iterable[str] = ()) -> dict[str, Any]:
    return {"target": target, "allow": list(allow), "deny": list(deny)}


def public_readonly(*staff_keys: str) -> list[dict[str, Any]]:
    """@everyone lit sans écrire ; les rôles staff peuvent écrire."""
    ows = [OW("@everyone", allow=P_READ_ONLY, deny=READONLY_DENY)]
    for k in staff_keys:
        ows.append(OW(f"role:{k}", allow=STAFF_ALLOW))
    return ows


def public_readonly_member(*member_keys: str, staff_keys: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """@everyone ne voit pas/écrit pas selon le besoin ; membres autorisés en lecture seule dans certains salons."""
    ows = [OW("@everyone", allow=P_READ_ONLY, deny=READONLY_DENY)]
    for k in member_keys:
        ows.append(OW(f"role:{k}", allow=STAFF_READ))
    for k in staff_keys:
        ows.append(OW(f"role:{k}", allow=STAFF_ALLOW))
    return ows


def staff_only(*role_keys: str, write_keys: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """Catégorie/salon privé : @everyone refusé, les rôles listés voient (et écrivent selon write_keys)."""
    write = set(write_keys) if write_keys is not None else set(role_keys)
    ows: list[dict[str, Any]] = [OW("@everyone", deny=["view_channel"])]
    for k in role_keys:
        ows.append(OW(f"role:{k}", allow=STAFF_ALLOW if k in write else STAFF_READ))
    return ows


def with_everyone(base: list[dict[str, Any]], *extra: dict[str, Any]) -> list[dict[str, Any]]:
    out = [base[0]] if base else []
    rest = list(base[1:]) + list(extra)
    # fusionne les overwrites de même cible
    merged: dict[str, dict[str, Any]] = {}
    for ow in out + rest:
        t = ow["target"]
        if t in merged:
            for p in ow.get("allow", []):
                if p not in merged[t]["allow"]:
                    merged[t]["allow"].append(p)
                if p in merged[t]["deny"]:
                    merged[t]["deny"].remove(p)
            for p in ow.get("deny", []):
                if p not in merged[t]["deny"]:
                    merged[t]["deny"].append(p)
                if p in merged[t]["allow"]:
                    merged[t]["allow"].remove(p)
        else:
            merged[t] = {"target": t, "allow": list(ow.get("allow", [])), "deny": list(ow.get("deny", []))}
    return list(merged.values())


def M(kind: str, title: str, body: str, *, color: str = "#5865F2", ticket_key: str | None = None, embed: bool = True) -> dict[str, Any]:
    c = default_content()
    c.update({"kind": kind, "title": title, "body": body.strip(), "color": color, "ticket_key": ticket_key, "embed": embed})
    return c


def NONE() -> dict[str, Any]:
    return default_content()


def T(key: str, name: str, topic: str = "", *, content: dict[str, Any] | None = None, overwrites: list[dict[str, Any]] | None = None,
      slowmode: int = 0, nsfw: bool = False) -> dict[str, Any]:
    ch = {
        "key": key, "name": name, "type": "text", "topic": topic, "nsfw": bool(nsfw), "slowmode": int(slowmode),
        "user_limit": 0, "bitrate": 64, "overwrites": overwrites or [],
        "content": content or NONE(), "ticket_system_key": (content or {}).get("ticket_key") if content else None,
    }
    return ch


def V(key: str, name: str, *, user_limit: int = 0, bitrate: int = 64, overwrites: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"key": key, "name": name, "type": "voice", "topic": "", "nsfw": False, "slowmode": 0,
            "user_limit": int(user_limit), "bitrate": int(bitrate), "overwrites": overwrites or [],
            "content": NONE(), "ticket_system_key": None}


def C(key: str, name: str, channels: list[dict[str, Any]], *, overwrites: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"key": key, "name": name, "overwrites": overwrites or [], "channels": channels}


def TS(key: str, ttype: str, name: str, *, title: str, description: str, support_roles: Iterable[str], category_name: str = "TICKETS",
       color: str = "#5865F2", button_label: str = "Ouvrir un ticket", emoji: str = "🎫", welcome: str = "",
       questions: Iterable[str] = ()) -> dict[str, Any]:
    return {
        "key": key, "type": ttype, "name": name, "title": title, "description": description.strip(), "color": color,
        "button_label": button_label, "button_emoji": emoji, "support_role_keys": list(support_roles),
        "category_name": category_name, "welcome_message": welcome.strip(), "questions": [q for q in questions if q],
    }


def AUTO(trigger: str, response: str, *, match: str = "contains", channels: Iterable[str] = ()) -> dict[str, Any]:
    return {"trigger": trigger, "response": response.strip(), "match": match, "channel_keys": list(channels)}


def SANCTION(violation: str, action: str, duration_minutes: int = 0) -> dict[str, Any]:
    return {"violation": violation, "action": action, "duration_minutes": duration_minutes}


def WELCOME(channel_key: str, title: str, message: str, *, enabled: bool = True, color: str = "#5865F2", embed: bool = True) -> dict[str, Any]:
    return {"enabled": enabled, "channel_key": channel_key, "title": title, "message": message.strip(), "embed": embed, "color": color}


def MODERATION(*, enabled: bool = True, words: Iterable[str] = (), warn_message: str = "", log_channel: str | None = None,
               sanctions: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    return {"enabled": enabled, "forbidden_words": [w.lower() for w in words], "warn_message": warn_message.strip(),
            "log_channel_key": log_channel, "sanctions": list(sanctions)}


def assemble(*, template_id: str, name: str, description: str, roles: list[dict[str, Any]], categories: list[dict[str, Any]],
             ticket_systems: list[dict[str, Any]] | None = None, welcome: dict[str, Any] | None = None,
             auto_messages: list[dict[str, Any]] | None = None, moderation: dict[str, Any] | None = None,
             everyone_permissions: Iterable[str] | None = None, notes: Iterable[str] = ()) -> dict[str, Any]:
    """Assemble un plan normalisé à partir des briques du modèle."""
    everyone = default_everyone_role()
    if everyone_permissions is not None:
        everyone["permissions"] = {p: True for p in E(everyone_permissions)}
    roles_raw: list[dict[str, Any]] = []
    for i, r in enumerate(roles):
        rr = copy.deepcopy(r)
        rr["position"] = i + 1
        roles_raw.append(rr)
    raw = {
        "schema_version": SCHEMA_VERSION,
        "meta": {"template": template_id, "generator": "template", "prompt": ""},
        "server": {"name": name, "description": description},
        "roles": roles_raw,
        "categories": copy.deepcopy(categories),
        "ticket_systems": copy.deepcopy(ticket_systems or []),
        "welcome": copy.deepcopy(welcome) if welcome else default_welcome(),
        "auto_messages": copy.deepcopy(auto_messages or []),
        "moderation": copy.deepcopy(moderation) if moderation else default_moderation(),
        "notes": list(notes),
    }
    raw["everyone_permissions"] = list(everyone["permissions"].keys())
    plan, _warnings = normalize_plan(raw)
    return plan
