"""Modèle de plan de serveur Discord : schéma, normalisation, validation et statistiques.

Un « plan » est un dictionnaire JSON-sérialisable qui décrit toute la structure d'un serveur :
rôles, catégories, salons, permissions, contenus, tickets, bienvenue, modération.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from typing import Any

from core.permissions import (
    ADMIN_PERMS, EVERYONE, MEMBER_PERMS, MODERATOR_PERMS, PERM_KEYS_SET, clean_perm_dict,
    clean_perm_list, normalize_target, set_overwrite,
)

SCHEMA_VERSION = 1
CHANNEL_TYPES = ("text", "voice")
CONTENT_KINDS = ("none", "rules", "welcome", "announcement", "info", "ticket_panel", "custom")
TICKET_TYPES = ("support", "recruitment", "application", "report", "admin")
SANCTION_ACTIONS = ("warn", "mute", "kick", "ban")

CONTENT_KIND_LABELS = {
    "none": "Aucun message",
    "rules": "Règlement",
    "welcome": "Message de bienvenue",
    "announcement": "Annonce",
    "info": "Information",
    "ticket_panel": "Panneau de tickets",
    "custom": "Message personnalisé",
}
TICKET_TYPE_LABELS = {
    "support": "Support",
    "recruitment": "Recrutement",
    "application": "Candidature",
    "report": "Signalement",
    "admin": "Administratif",
}
TICKET_TYPE_EMOJI = {"support": "🛠️", "recruitment": "🎯", "application": "📝", "report": "🚨", "admin": "📁"}
SANCTION_LABELS = {"warn": "Avertissement", "mute": "Exclusion temporaire (timeout)", "kick": "Expulsion", "ban": "Bannissement"}

NAMED_COLORS: dict[str, str] = {
    "rouge": "#E74C3C", "rouge fonce": "#992D22", "orange": "#E67E22", "jaune": "#F1C40F",
    "vert": "#2ECC71", "vert fonce": "#1E8449", "turquoise": "#1ABC9C", "bleu": "#3498DB",
    "bleu fonce": "#206694", "indigo": "#5865F2", "violet": "#9B59B6", "rose": "#E91E63",
    "gris": "#99AAB5", "gris fonce": "#607D8B", "noir": "#010101", "blanc": "#FFFFFF",
    "or": "#D4AF37", "dore": "#D4AF37", "argent": "#C0C0C0", "bordeaux": "#800020",
    "kaki": "#8B7D4B", "marine": "#1F3A5F", "cyan": "#00BCD4", "magenta": "#FF00FF",
    "red": "#E74C3C", "green": "#2ECC71", "blue": "#3498DB", "yellow": "#F1C40F",
    "orange": "#E67E22", "purple": "#9B59B6", "pink": "#E91E63", "black": "#010101",
    "white": "#FFFFFF", "gray": "#99AAB5", "grey": "#99AAB5", "gold": "#D4AF37",
}

DEFAULT_EVERYONE_PERMS = {
    "view_channel": True, "send_messages": True, "read_message_history": True,
    "add_reactions": True, "attach_files": True, "embed_links": True,
    "connect": True, "speak": True, "use_application_commands": True,
}


# ---------------------------------------------------------------------------
# Utilitaires de base
# ---------------------------------------------------------------------------
def _deaccent(text: str) -> str:
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")


def slugify(text: str, prefix: str = "el", max_len: int = 40) -> str:
    s = _deaccent(str(text or "")).lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    s = re.sub(r"_{2,}", "_", s)
    if not s:
        s = prefix
    if not s[0].isalpha():
        s = f"{prefix}_{s}"
    return s[:max_len]


def unique_key(base: str, used: set[str]) -> str:
    key = base
    i = 2
    while key in used:
        key = f"{base}_{i}"
        i += 1
    used.add(key)
    return key


def new_key(plan: dict, prefix: str) -> str:
    used = all_keys(plan)
    i = 1
    while f"{prefix}_{i}" in used:
        i += 1
    return f"{prefix}_{i}"


def all_keys(plan: dict) -> set[str]:
    keys: set[str] = set()
    for r in plan.get("roles", []):
        keys.add(r.get("key", ""))
    for c in plan.get("categories", []):
        keys.add(c.get("key", ""))
        for ch in c.get("channels", []):
            keys.add(ch.get("key", ""))
    for t in plan.get("ticket_systems", []):
        keys.add(t.get("key", ""))
    for a in plan.get("auto_messages", []):
        keys.add(a.get("key", ""))
    return keys


def sanitize_text_channel_name(name: Any) -> str:
    s = _deaccent(str(name or "")).lower().strip()
    s = s.replace("'", "").replace(" ", "-")
    s = re.sub(r"[^a-z0-9\-_]", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-_")
    return (s or "salon")[:100]


def sanitize_voice_channel_name(name: Any) -> str:
    s = str(name or "").strip()
    s = re.sub(r"[\x00-\x1f\x7f]", "", s)
    s = re.sub(r"\s{2,}", " ", s)
    return (s or "Vocal")[:100]


def sanitize_role_name(name: Any) -> str:
    s = str(name or "").strip().lstrip("@").strip()
    s = re.sub(r"[\x00-\x1f\x7f]", "", s)
    s = re.sub(r"\s{2,}", " ", s)
    return (s or "Rôle")[:100]


def normalize_color(value: Any, default: str | None = "#99AAB5") -> str | None:
    """Normalise une couleur en '#RRGGBB'. Retourne `default` (None possible) si invalide."""
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, int):
        return f"#{value & 0xFFFFFF:06X}"
    s = str(value).strip().lower()
    if not s:
        return default
    s_clean = _deaccent(s).strip()
    if s_clean in NAMED_COLORS:
        return NAMED_COLORS[s_clean]
    if re.fullmatch(r"[0-9a-f]{6}", s):
        return "#" + s.upper()
    if re.fullmatch(r"#[0-9a-f]{6}", s):
        return s.upper()
    if re.fullmatch(r"#[0-9a-f]{3}", s):
        return "#" + "".join(c * 2 for c in s[1:]).upper()
    if re.fullmatch(r"0x[0-9a-f]{1,6}", s):
        return f"#{int(s, 16) & 0xFFFFFF:06X}"
    m = re.fullmatch(r"rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)", s)
    if m:
        r, g, b = (max(0, min(255, int(x))) for x in m.groups())
        return f"#{r:02X}{g:02X}{b:02X}"
    return default


def hex_to_int(color: str | None, default: int = 0x5865F2) -> int:
    c = normalize_color(color, None)
    if not c:
        return default
    try:
        return int(c[1:], 16)
    except ValueError:
        return default


def _as_int(value: Any, default: int, lo: int | None = None, hi: int | None = None) -> int:
    try:
        v = int(float(value))
    except (TypeError, ValueError):
        v = default
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    s = str(value).strip().lower()
    if s in ("true", "1", "oui", "yes", "on", "vrai"):
        return True
    if s in ("false", "0", "non", "no", "off", "faux", ""):
        return False
    return default


def _as_str(value: Any, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return default
    return str(value)


# ---------------------------------------------------------------------------
# Fabriques
# ---------------------------------------------------------------------------
def default_everyone_role() -> dict[str, Any]:
    return {
        "key": "everyone", "name": "@everyone", "color": "#99AAB5", "hoist": False,
        "mentionable": False, "position": 0, "description": "Rôle de base attribué à tous les membres.",
        "permissions": dict(DEFAULT_EVERYONE_PERMS), "everyone": True,
    }


def default_content() -> dict[str, Any]:
    return {"kind": "none", "title": "", "body": "", "embed": True, "color": "#5865F2", "ticket_key": None}


def default_welcome() -> dict[str, Any]:
    return {"enabled": False, "channel_key": None, "title": "Bienvenue !", "message": "", "embed": True, "color": "#5865F2"}


def default_moderation() -> dict[str, Any]:
    return {"enabled": False, "forbidden_words": [], "warn_message": "", "log_channel_key": None, "sanctions": []}


def default_ticket_system(key: str, ttype: str = "support", name: str | None = None) -> dict[str, Any]:
    label = name or TICKET_TYPE_LABELS.get(ttype, "Support")
    return {
        "key": key, "type": ttype, "name": label,
        "title": f"{label} — Ouvrir un ticket",
        "description": "Cliquez sur le bouton ci-dessous pour ouvrir un ticket. Un membre de l'équipe vous répondra dès que possible.",
        "color": "#5865F2", "button_label": "Ouvrir un ticket", "button_emoji": TICKET_TYPE_EMOJI.get(ttype, "🎫"),
        "support_role_keys": [], "category_name": "TICKETS", "welcome_message": "",
        "questions": [],
    }


def new_role(plan: dict, name: str = "Nouveau rôle") -> dict[str, Any]:
    key = new_key(plan, "role")
    pos = max([r.get("position", 0) for r in plan.get("roles", [])] + [0]) + 1
    return {
        "key": key, "name": sanitize_role_name(name), "color": "#99AAB5", "hoist": False,
        "mentionable": False, "position": pos, "description": "", "permissions": {},
    }


def new_category(plan: dict, name: str = "NOUVELLE CATÉGORIE") -> dict[str, Any]:
    return {
        "key": new_key(plan, "cat"), "name": str(name).strip() or "NOUVELLE CATÉGORIE",
        "position": len(plan.get("categories", [])), "overwrites": [], "channels": [],
    }


def new_channel(plan: dict, ctype: str = "text", name: str | None = None) -> dict[str, Any]:
    if ctype == "voice":
        nm = sanitize_voice_channel_name(name or "Nouveau vocal")
    else:
        nm = sanitize_text_channel_name(name or "nouveau-salon")
    return {
        "key": new_key(plan, "ch"), "name": nm, "type": ctype, "topic": "", "nsfw": False,
        "slowmode": 0, "user_limit": 0, "bitrate": 64, "overwrites": [],
        "content": default_content(), "ticket_system_key": None,
    }


def new_plan(name: str = "Nouveau serveur", description: str = "") -> dict[str, Any]:
    """Crée un plan vide valide (avec @everyone et une catégorie de départ)."""
    plan: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "meta": {"template": None, "generator": "manual", "prompt": ""},
        "server": {"name": (name or "Nouveau serveur").strip()[:100], "description": description or "", "icon_file": None},
        "roles": [default_everyone_role()],
        "categories": [],
        "ticket_systems": [],
        "welcome": default_welcome(),
        "auto_messages": [],
        "moderation": default_moderation(),
        "notes": [],
    }
    cat = new_category(plan, "GÉNÉRAL")
    ch = new_channel(plan, "text", "général")
    ch["topic"] = "Salon de discussion général."
    cat["channels"].append(ch)
    plan["categories"].append(cat)
    return plan


# ---------------------------------------------------------------------------
# Accès
# ---------------------------------------------------------------------------
def find_role(plan: dict, key: str | None) -> dict | None:
    if not key:
        return None
    for r in plan.get("roles", []):
        if r.get("key") == key:
            return r
    return None


def find_everyone(plan: dict) -> dict:
    for r in plan.get("roles", []):
        if r.get("everyone"):
            return r
    r = default_everyone_role()
    plan.setdefault("roles", []).insert(0, r)
    return r


def find_category(plan: dict, key: str | None) -> dict | None:
    if not key:
        return None
    for c in plan.get("categories", []):
        if c.get("key") == key:
            return c
    return None


def find_channel(plan: dict, key: str | None) -> tuple[dict | None, dict | None]:
    """Retourne (catégorie, salon) pour une clé de salon."""
    if not key:
        return None, None
    for c in plan.get("categories", []):
        for ch in c.get("channels", []):
            if ch.get("key") == key:
                return c, ch
    return None, None


def find_container(plan: dict, key: str | None) -> dict | None:
    """Retourne une catégorie ou un salon par sa clé."""
    cat, ch = find_channel(plan, key)
    if ch is not None:
        return ch
    return find_category(plan, key)


def iter_channels(plan: dict):
    for cat in plan.get("categories", []):
        for ch in cat.get("channels", []):
            yield cat, ch


def text_channels(plan: dict) -> list[tuple[dict, dict]]:
    return [(c, ch) for c, ch in iter_channels(plan) if ch.get("type", "text") == "text"]


def ordered_roles(plan: dict) -> list[dict]:
    """Rôles triés du plus bas au plus haut (tout le monde d'abord)."""
    roles = list(plan.get("roles", []))
    everyone = [r for r in roles if r.get("everyone")]
    others = [r for r in roles if not r.get("everyone")]
    others.sort(key=lambda r: (r.get("position", 0), r.get("name", "")))
    for i, r in enumerate(others):
        r["position"] = i + 1
    if everyone:
        everyone[0]["position"] = 0
    return everyone + others


def reorder_roles(plan: dict) -> None:
    ordered_roles(plan)


def sort_positions(plan: dict) -> None:
    """Réindexe les positions des catégories et des rôles."""
    for i, cat in enumerate(plan.get("categories", [])):
        cat["position"] = i
        for j, ch in enumerate(cat.get("channels", [])):
            ch["position"] = j if "position" in ch else ch.get("position", j)
    reorder_roles(plan)


def duplicate_category(plan: dict, cat_key: str) -> dict | None:
    """Duplique une catégorie et tous ses salons (avec contenus et permissions)."""
    cat = find_category(plan, cat_key)
    if not cat:
        return None
    new_cat = copy.deepcopy(cat)
    new_cat["key"] = new_key(plan, "cat")
    new_cat["name"] = _unique_name(cat["name"] + " (copie)", [c["name"] for c in plan["categories"]], 100)
    # Les contenus de type panneau de tickets sont conservés tels quels ;
    # les nouveaux salons reçoivent de nouvelles clés.
    for ch in new_cat["channels"]:
        ch["key"] = new_key(plan, "ch")
        _dedupe_channel_name_in_cat(ch, new_cat)
    idx = plan["categories"].index(cat)
    plan["categories"].insert(idx + 1, new_cat)
    sort_positions(plan)
    return new_cat


def duplicate_channel(plan: dict, ch_key: str) -> dict | None:
    cat, ch = find_channel(plan, ch_key)
    if not cat or not ch:
        return None
    new_ch = copy.deepcopy(ch)
    new_ch["key"] = new_key(plan, "ch")
    base = ch["name"]
    if ch.get("type") == "voice":
        new_ch["name"] = _unique_name(base + " (copie)", [c["name"].lower() for c in cat["channels"]], 100)
    else:
        cand = sanitize_text_channel_name(base + "-copie")
        new_ch["name"] = _unique_name(cand, [c["name"].lower() for c in cat["channels"]], 100, sep="-")
    idx = cat["channels"].index(ch)
    cat["channels"].insert(idx + 1, new_ch)
    return new_ch


def duplicate_role(plan: dict, role_key: str) -> dict | None:
    role = find_role(plan, role_key)
    if not role or role.get("everyone"):
        return None
    new_role_obj = copy.deepcopy(role)
    new_role_obj["key"] = new_key(plan, "role")
    new_role_obj["name"] = _unique_name(role["name"] + " (copie)", [r["name"].lower() for r in plan["roles"]], 100)
    new_role_obj["position"] = role.get("position", 1)
    # Décale les rôles au-dessus
    for r in plan["roles"]:
        if not r.get("everyone") and r is not new_role_obj and r.get("position", 0) >= role.get("position", 1):
            r["position"] = r.get("position", 1) + 1
    plan["roles"].append(new_role_obj)
    reorder_roles(plan)
    return new_role_obj


def _unique_name(name: str, existing: list[str], max_len: int = 100, sep: str = " ") -> str:
    name = name[:max_len]
    if name.lower() not in existing:
        return name
    i = 2
    while True:
        suffix = f"{sep}{i}"
        cand = name[: max_len - len(suffix)] + suffix
        if cand.lower() not in existing:
            return cand
        i += 1


def _dedupe_channel_name_in_cat(ch: dict, cat: dict) -> None:
    others = [c["name"].lower() for c in cat.get("channels", []) if c is not ch]
    ch["name"] = _unique_name(ch["name"], others, 100, sep="-" if ch.get("type") != "voice" else " ")


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------
def normalize_plan(raw: Any) -> tuple[dict[str, Any], list[str]]:
    """Normalise et répare un plan brut (issu de l'IA, d'un modèle ou d'une sauvegarde)."""
    warnings: list[str] = []
    if isinstance(raw, str):
        raw = json.loads(raw)
    if not isinstance(raw, dict):
        raise ValueError("Le plan doit être un objet JSON.")

    # Certains modèles enveloppent le plan : {"plan": {...}} ou {"server_plan": {...}}
    for wrapper in ("plan", "server_plan", "serveur"):
        if wrapper in raw and isinstance(raw[wrapper], dict) and "categories" in raw[wrapper]:
            raw = raw[wrapper]
            break

    plan: dict[str, Any] = {"schema_version": SCHEMA_VERSION}

    # --- meta
    meta_raw = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    plan["meta"] = {
        "template": _as_str(meta_raw.get("template") or raw.get("template")) or None,
        "generator": _as_str(meta_raw.get("generator") or raw.get("generator"), "manual") or "manual",
        "prompt": _as_str(meta_raw.get("prompt") or raw.get("prompt")),
    }

    # --- server
    server_raw = raw.get("server")
    if isinstance(server_raw, str):
        server_raw = {"name": server_raw}
    if not isinstance(server_raw, dict):
        server_raw = {}
    srv_name = _as_str(server_raw.get("name") or raw.get("server_name") or raw.get("name"), "Serveur sans nom").strip()
    srv_name = srv_name[:100] or "Serveur sans nom"
    desc = _as_str(server_raw.get("description"), "").strip()[:1000]
    icon = server_raw.get("icon_file")
    plan["server"] = {"name": srv_name, "description": desc, "icon_file": _as_str(icon) or None}

    # --- rôles
    used_role_keys: set[str] = set()
    roles_out: list[dict[str, Any]] = []
    raw_roles = raw.get("roles") if isinstance(raw.get("roles"), list) else []
    everyone_seen: dict[str, Any] | None = None
    role_names_used: list[str] = []
    for i, rr in enumerate(raw_roles):
        if isinstance(rr, str):
            rr = {"name": rr}
        if not isinstance(rr, dict):
            continue
        rname_raw = _as_str(rr.get("name"), "").strip()
        is_everyone = _as_bool(rr.get("everyone"), False) or rname_raw.lower() in ("@everyone", "everyone") or _as_str(rr.get("key")).lower() == "everyone"
        if is_everyone:
            if everyone_seen is None:
                everyone_seen = rr
            continue
        name = sanitize_role_name(rname_raw or f"Rôle {i + 1}")
        if name.lower() in role_names_used:
            base = name
            j = 2
            while name.lower() in role_names_used:
                name = f"{base} {j}"[:100]
                j += 1
            warnings.append(f"Rôle dupliqué renommé : « {rname_raw} » → « {name} ».")
        role_names_used.append(name.lower())
        key = slugify(rr.get("key") or name, "role")
        key = unique_key(key, used_role_keys)
        perms_raw = rr.get("permissions")
        if isinstance(perms_raw, list):
            # liste de permissions OU liste de {name: bool}?
            perms: dict[str, bool] = {}
            for item in perms_raw:
                if isinstance(item, dict):
                    for k, v in item.items():
                        if isinstance(v, bool) and v and k.strip().lower() in PERM_KEYS_SET:
                            perms[k.strip().lower()] = True
                        elif isinstance(v, str) and v.strip().lower() in PERM_KEYS_SET:
                            perms[v.strip().lower()] = True
                        elif k.strip().lower() in PERM_KEYS_SET and v in (1, "true", "oui"):
                            perms[k.strip().lower()] = True
                elif isinstance(item, str) and item.strip().lower() in PERM_KEYS_SET:
                    perms[item.strip().lower()] = True
        else:
            perms = clean_perm_dict(perms_raw)
        roles_out.append({
            "key": key, "name": name, "color": normalize_color(rr.get("color"), "#99AAB5") or "#99AAB5",
            "hoist": _as_bool(rr.get("hoist"), False), "mentionable": _as_bool(rr.get("mentionable"), False),
            "position": _as_int(rr.get("position"), i + 1, 1, 250), "description": _as_str(rr.get("description"))[:300],
            "permissions": perms,
        })
    if everyone_seen is None and raw.get("everyone_permissions") is not None:
        everyone_seen = {"permissions": raw.get("everyone_permissions")}
    if everyone_seen is not None:
        ev_perms = everyone_seen.get("permissions")
        if isinstance(ev_perms, list):
            ev_dict = clean_perm_dict(ev_perms)
        elif isinstance(ev_perms, dict):
            ev_dict = {str(k).strip().lower(): bool(v) for k, v in ev_perms.items() if str(k).strip().lower() in PERM_KEYS_SET and v}
        else:
            ev_dict = dict(DEFAULT_EVERYONE_PERMS)
        everyone_role = {
            "key": "everyone", "name": "@everyone", "color": "#99AAB5", "hoist": False, "mentionable": False,
            "position": 0, "description": "Rôle de base attribué à tous les membres.", "permissions": ev_dict, "everyone": True,
        }
    else:
        everyone_role = default_everyone_role()
        if raw_roles:
            warnings.append("@everyone absent du plan : permissions par défaut appliquées.")
    used_role_keys.add("everyone")
    # tri + positions
    roles_out.sort(key=lambda r: (r["position"], r["name"]))
    for i, r in enumerate(roles_out):
        r["position"] = i + 1
    plan["roles"] = [everyone_role] + roles_out
    role_keys = {r["key"] for r in plan["roles"]}

    # --- systèmes de tickets (avant les salons pour valider les références)
    used_ticket_keys: set[str] = set()
    tickets_out: list[dict[str, Any]] = []
    raw_ts = raw.get("ticket_systems") if isinstance(raw.get("ticket_systems"), list) else []
    for i, ts in enumerate(raw_ts):
        if not isinstance(ts, dict):
            continue
        ttype = _as_str(ts.get("type"), "support").lower()
        if ttype not in TICKET_TYPES:
            ttype = "support"
        name = _as_str(ts.get("name"), TICKET_TYPE_LABELS[ttype]).strip()[:80] or TICKET_TYPE_LABELS[ttype]
        key = unique_key(slugify(ts.get("key") or f"ticket_{ttype}", "ticket"), used_ticket_keys)
        support = [k for k in (ts.get("support_role_keys") or []) if isinstance(k, str) and k in role_keys and k != "everyone"]
        if not support:
            # tentative de résolution par nom de rôle
            names = ts.get("support_roles") or ts.get("support_role_names") or []
            if isinstance(names, list):
                for nm in names:
                    for r in plan["roles"]:
                        if not r.get("everyone") and r["name"].lower() == str(nm).strip().lower():
                            if r["key"] not in support:
                                support.append(r["key"])
        questions = [_as_str(q).strip()[:200] for q in (ts.get("questions") or []) if _as_str(q).strip()][:5]
        emoji = _as_str(ts.get("button_emoji") or TICKET_TYPE_EMOJI.get(ttype), TICKET_TYPE_EMOJI.get(ttype))[:8]
        tickets_out.append({
            "key": key, "type": ttype, "name": name,
            "title": (_as_str(ts.get("title"), f"{name} — Ouvrir un ticket").strip() or f"{name} — Ouvrir un ticket")[:256],
            "description": (_as_str(ts.get("description"), "") or "Cliquez sur le bouton ci-dessous pour ouvrir un ticket.")[:2000],
            "color": normalize_color(ts.get("color"), "#5865F2") or "#5865F2",
            "button_label": (_as_str(ts.get("button_label"), "Ouvrir un ticket").strip() or "Ouvrir un ticket")[:80],
            "button_emoji": emoji,
            "support_role_keys": support,
            "category_name": (_as_str(ts.get("category_name"), "TICKETS").strip() or "TICKETS")[:100],
            "welcome_message": _as_str(ts.get("welcome_message"), "")[:2000],
            "questions": questions,
        })
    plan["ticket_systems"] = tickets_out
    ticket_keys = {t["key"] for t in tickets_out}

    # --- catégories et salons
    used_cat_keys: set[str] = set()
    used_ch_keys: set[str] = set()
    cats_out: list[dict[str, Any]] = []
    raw_cats = raw.get("categories") if isinstance(raw.get("categories"), list) else []
    # Certains modèles placent directement des salons à la racine : on les regroupe.
    if not raw_cats and isinstance(raw.get("channels"), list):
        raw_cats = [{"name": "GÉNÉRAL", "channels": raw["channels"]}]

    def _norm_overwrites(items: Any, owner_label: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if isinstance(items, dict):
            items = [{"target": k, "allow": v} for k, v in items.items()]
        if not isinstance(items, list):
            return out
        for ow in items:
            if not isinstance(ow, dict):
                continue
            target = normalize_target(ow.get("target") or ow.get("role") or ow.get("id"))
            rk = target[5:] if target.startswith("role:") else "everyone"
            if rk not in role_keys:
                warnings.append(f"Surcharge ignorée dans « {owner_label} » : rôle « {rk} » inconnu.")
                continue
            allow = ow.get("allow") if isinstance(ow.get("allow"), list) else []
            deny = ow.get("deny") if isinstance(ow.get("deny"), list) else []
            # discord.py-style {"allow": int, "deny": int} non géré ici : on ignore les entiers.
            allow = clean_perm_list([a for a in allow if isinstance(a, str)])
            deny = clean_perm_list([d for d in deny if isinstance(d, str)])
            if not allow and not deny:
                continue
            existing = next((o for o in out if o["target"] == target), None)
            if existing:
                for p in allow:
                    if p not in existing["allow"]:
                        existing["allow"].append(p)
                    if p in existing["deny"]:
                        existing["deny"].remove(p)
                for p in deny:
                    if p not in existing["deny"]:
                        existing["deny"].append(p)
                    if p in existing["allow"]:
                        existing["allow"].remove(p)
            else:
                deny = [p for p in deny if p not in allow]
                out.append({"target": target, "allow": allow, "deny": deny})
        return out

    for ci, cr in enumerate(raw_cats):
        if not isinstance(cr, dict):
            continue
        cname = _as_str(cr.get("name"), f"CATÉGORIE {ci + 1}").strip()[:100] or f"CATÉGORIE {ci + 1}"
        ckey = unique_key(slugify(cr.get("key") or cname, "cat"), used_cat_keys)
        if ckey == "everyone":
            ckey = unique_key("cat", used_cat_keys)
        cat_out: dict[str, Any] = {
            "key": ckey, "name": cname, "position": _as_int(cr.get("position"), ci, 0, 500),
            "overwrites": _norm_overwrites(cr.get("overwrites"), cname), "channels": [],
        }
        names_in_cat: list[str] = []
        raw_channels = cr.get("channels") if isinstance(cr.get("channels"), list) else []
        for chi, chr_ in enumerate(raw_channels):
            if not isinstance(chr_, dict):
                continue
            ctype = _as_str(chr_.get("type"), "text").lower().strip()
            if ctype in ("vocal", "voice_channel", "voice channel", "audio"):
                ctype = "voice"
            elif ctype in ("txt", "text_channel", "text channel", "forum", "annonce", "news", "stage"):
                ctype = "text"
            if ctype not in CHANNEL_TYPES:
                ctype = "text"
            raw_name = _as_str(chr_.get("name"), "")
            nm = sanitize_voice_channel_name(raw_name) if ctype == "voice" else sanitize_text_channel_name(raw_name)
            if nm.lower() in names_in_cat:
                base_nm = nm
                j = 2
                while nm.lower() in names_in_cat:
                    suffix = f"-{j}" if ctype != "voice" else f" {j}"
                    nm = (base_nm[: 100 - len(suffix)] + suffix)
                    j += 1
                warnings.append(f"Salon dupliqué renommé dans « {cname} » : « {raw_name} » → « {nm} ».")
            names_in_cat.append(nm.lower())
            ch_key = unique_key(slugify(chr_.get("key") or nm, "ch"), used_ch_keys)
            if ch_key == "everyone":
                ch_key = unique_key("ch", used_ch_keys)

            # contenu
            content_raw = chr_.get("content")
            content = default_content()
            if isinstance(content_raw, dict):
                kind = _as_str(content_raw.get("kind") or content_raw.get("type"), "none").lower().strip()
                alias = {"regles": "rules", "règles": "rules", "rule": "rules", "bienvenue": "welcome", "annonce": "announcement",
                         "ticket": "ticket_panel", "tickets": "ticket_panel", "panel": "ticket_panel", "message": "custom", "texte": "custom"}
                kind = alias.get(kind, kind)
                if kind not in CONTENT_KINDS:
                    kind = "custom"
                tkey = content_raw.get("ticket_key") or chr_.get("ticket_system_key") or content_raw.get("ticket_system_key")
                if kind == "ticket_panel":
                    if tkey not in ticket_keys:
                        if len(tickets_out) == 1:
                            tkey = tickets_out[0]["key"]
                        else:
                            warnings.append(f"Panneau de tickets dans « {nm} » sans système valide : converti en message d'information.")
                            kind = "info"
                            tkey = None
                content = {
                    "kind": kind, "title": _as_str(content_raw.get("title"))[:256],
                    "body": _as_str(content_raw.get("body") or content_raw.get("text") or content_raw.get("message"))[:6000],
                    "embed": _as_bool(content_raw.get("embed"), True),
                    "color": normalize_color(content_raw.get("color"), "#5865F2") or "#5865F2",
                    "ticket_key": tkey if kind == "ticket_panel" else None,
                }
            ch_out: dict[str, Any] = {
                "key": ch_key, "name": nm, "type": ctype,
                "topic": _as_str(chr_.get("topic") or chr_.get("description"), "")[:1024],
                "nsfw": _as_bool(chr_.get("nsfw"), False),
                "slowmode": _as_int(chr_.get("slowmode") or chr_.get("slowmode_delay") or chr_.get("slowmode_seconds"), 0, 0, 21600),
                "user_limit": _as_int(chr_.get("user_limit"), 0, 0, 99),
                "bitrate": _as_int(chr_.get("bitrate"), 64, 8, 384),
                "overwrites": _norm_overwrites(chr_.get("overwrites"), nm),
                "content": content,
                "ticket_system_key": content["ticket_key"],
                "position": chi,
            }
            if ctype == "voice":
                ch_out["topic"] = ""
                ch_out["nsfw"] = False
                ch_out["slowmode"] = 0
                ch_out["content"] = default_content()
                ch_out["ticket_system_key"] = None
            cat_out["channels"].append(ch_out)
        cats_out.append(cat_out)
    cats_out.sort(key=lambda c: (c["position"], c["name"]))
    for i, c in enumerate(cats_out):
        c["position"] = i
    plan["categories"] = cats_out

    # --- bienvenue
    w_raw = raw.get("welcome") if isinstance(raw.get("welcome"), dict) else {}
    w_channel = w_raw.get("channel_key") or w_raw.get("channel")
    _, w_ch = find_channel(plan, w_channel)
    if w_ch is not None and w_ch.get("type") != "text":
        w_ch = None
    if w_channel and w_ch is None:
        warnings.append("Salon de bienvenue introuvable : aucun salon sélectionné.")
    plan["welcome"] = {
        "enabled": _as_bool(w_raw.get("enabled"), False),
        "channel_key": w_ch["key"] if w_ch else None,
        "title": (_as_str(w_raw.get("title"), "Bienvenue !") or "Bienvenue !")[:256],
        "message": _as_str(w_raw.get("message"))[:2000],
        "embed": _as_bool(w_raw.get("embed"), True),
        "color": normalize_color(w_raw.get("color"), "#5865F2") or "#5865F2",
    }

    # --- messages automatiques
    used_auto_keys: set[str] = set()
    autos_out: list[dict[str, Any]] = []
    raw_autos = raw.get("auto_messages") if isinstance(raw.get("auto_messages"), list) else []
    for a in raw_autos:
        if not isinstance(a, dict):
            continue
        trigger = _as_str(a.get("trigger") or a.get("keyword") or a.get("mot")).strip()[:100]
        response = _as_str(a.get("response") or a.get("reply") or a.get("reponse")).strip()[:1500]
        if not trigger or not response:
            continue
        match = _as_str(a.get("match"), "contains").lower()
        if match not in ("contains", "exact"):
            match = "contains"
        ckeys = []
        for k in (a.get("channel_keys") or []):
            _, chx = find_channel(plan, k)
            if chx is not None and chx.get("type") == "text" and chx["key"] not in ckeys:
                ckeys.append(chx["key"])
        autos_out.append({
            "key": unique_key(slugify(a.get("key") or f"auto_{trigger}", "auto"), used_auto_keys),
            "trigger": trigger, "response": response, "match": match, "channel_keys": ckeys,
        })
    plan["auto_messages"] = autos_out[:40]

    # --- modération
    m_raw = raw.get("moderation") if isinstance(raw.get("moderation"), dict) else {}
    words_raw = m_raw.get("forbidden_words") if isinstance(m_raw.get("forbidden_words"), list) else []
    words: list[str] = []
    for w in words_raw:
        wl = _as_str(w).strip().lower()
        if wl and wl not in words:
            words.append(wl[:60])
    log_channel = m_raw.get("log_channel_key") or m_raw.get("log_channel")
    _, log_ch = find_channel(plan, log_channel)
    if log_ch is not None and log_ch.get("type") != "text":
        log_ch = None
    sanctions: list[dict[str, Any]] = []
    raw_sanctions = m_raw.get("sanctions") if isinstance(m_raw.get("sanctions"), list) else []
    for s in raw_sanctions:
        if not isinstance(s, dict):
            continue
        violation = _as_str(s.get("violation") or s.get("rule") or s.get("trigger")).strip()[:100]
        action = _as_str(s.get("action"), "warn").lower().strip()
        if action in ("timeout", "exclusion", "exclure", "silence"):
            action = "mute"
        if action in ("expulsion", "expulser"):
            action = "kick"
        if action in ("bannissement", "bannir"):
            action = "ban"
        if action not in SANCTION_ACTIONS:
            action = "warn"
        if not violation:
            continue
        sanctions.append({"violation": violation, "action": action, "duration_minutes": _as_int(s.get("duration_minutes") or s.get("duration"), 0, 0, 40320)})
    plan["moderation"] = {
        "enabled": _as_bool(m_raw.get("enabled"), False),
        "forbidden_words": words[:200],
        "warn_message": _as_str(m_raw.get("warn_message"))[:500],
        "log_channel_key": log_ch["key"] if log_ch else None,
        "sanctions": sanctions[:30],
    }

    # --- notes
    notes_raw = raw.get("notes") if isinstance(raw.get("notes"), list) else []
    plan["notes"] = [_as_str(n).strip()[:500] for n in notes_raw if _as_str(n).strip()][:20]
    return plan, warnings


# ---------------------------------------------------------------------------
# Validation (avant déploiement)
# ---------------------------------------------------------------------------
def validate_plan(plan: dict) -> tuple[list[str], list[str]]:
    """Retourne (erreurs bloquantes, avertissements)."""
    errors: list[str] = []
    warnings: list[str] = []

    name = (plan.get("server") or {}).get("name", "").strip()
    if not name:
        errors.append("Le nom du serveur est vide.")
    elif len(name) > 100:
        errors.append("Le nom du serveur dépasse 100 caractères.")

    roles = plan.get("roles", [])
    if not any(r.get("everyone") for r in roles):
        warnings.append("@everyone est absent : les permissions de base ne seront pas modifiées.")
    if len([r for r in roles if not r.get("everyone")]) == 0:
        warnings.append("Aucun rôle personnalisé : le serveur n'aura que @everyone.")
    seen_names: set[str] = set()
    seen_keys: set[str] = set()
    for r in roles:
        key = r.get("key", "")
        if not key or key in seen_keys:
            errors.append(f"Clé de rôle manquante ou dupliquée : « {key} ».")
        seen_keys.add(key)
        nm = r.get("name", "").strip()
        if not nm:
            errors.append("Un rôle n'a pas de nom.")
        elif nm.lower() in seen_names:
            errors.append(f"Nom de rôle dupliqué : « {nm} ».")
        seen_names.add(nm.lower())
        perms = r.get("permissions") or {}
        unknown = [k for k in perms if k not in PERM_KEYS_SET]
        if unknown:
            errors.append(f"Permissions inconnues pour « {nm} » : {', '.join(unknown[:5])}.")

    cats = plan.get("categories", [])
    if not cats:
        errors.append("Le plan ne contient aucune catégorie.")
    total_channels = 0
    for cat in cats:
        cn = cat.get("name", "").strip()
        if not cn:
            errors.append("Une catégorie n'a pas de nom.")
        elif len(cn) > 100:
            errors.append(f"Le nom de catégorie « {cn[:30]}… » dépasse 100 caractères.")
        ch_names: set[str] = set()
        for ch in cat.get("channels", []):
            total_channels += 1
            nm = ch.get("name", "").strip()
            ctype = ch.get("type", "text")
            if not nm:
                errors.append(f"Un salon de « {cn} » n'a pas de nom.")
                continue
            if nm.lower() in ch_names:
                errors.append(f"Nom de salon dupliqué dans « {cn} » : « {nm} ».")
            ch_names.add(nm.lower())
            if ctype == "text" and (nm != sanitize_text_channel_name(nm)):
                warnings.append(f"Le nom du salon « {nm} » sera normalisé en « {sanitize_text_channel_name(nm)} » lors du déploiement.")
            if ctype == "text" and len(ch.get("topic", "")) > 1024:
                errors.append(f"Le sujet de « #{nm} » dépasse 1024 caractères.")
            content = ch.get("content") or {}
            if content.get("kind", "none") not in ("none", "ticket_panel"):
                if not content.get("title") and not content.get("body"):
                    warnings.append(f"Le message du salon « #{nm} » est vide.")
            if content.get("kind", "none") != "none":
                if content.get("kind") == "ticket_panel":
                    tkey = content.get("ticket_key")
                    if tkey not in {t["key"] for t in plan.get("ticket_systems", [])}:
                        errors.append(f"Le panneau de tickets du salon « #{nm} » référence un système inexistant.")
    if total_channels == 0:
        errors.append("Le plan ne contient aucun salon.")
    if total_channels > 200:
        warnings.append("Le plan contient plus de 200 salons : le déploiement peut être long et atteindre les limites de débit Discord.")

    had_created = sum(1 for _ in iter_channels(plan))
    if had_created > 500:
        errors.append("Le plan dépasse 500 salons : réduisez-le avant de déployer.")

    # Références de rôles dans les overwrites
    role_keys = {r.get("key") for r in roles}
    for cat in cats:
        containers = [cat] + list(cat.get("channels", []))
        for c in containers:
            for ow in c.get("overwrites", []):
                t = ow.get("target", "")
                rk = "everyone" if t == EVERYONE else (t[5:] if t.startswith("role:") else None)
                if rk not in role_keys:
                    errors.append(f"Surcharge de permissions vers un rôle inconnu dans « {c.get('name')} ».")
    return errors, warnings


# ---------------------------------------------------------------------------
# Statistiques et empreintes
# ---------------------------------------------------------------------------
def count_stats(plan: dict) -> dict[str, int]:
    roles = plan.get("roles", [])
    cats = plan.get("categories", [])
    text = voice = contents = perms = 0
    for cat in cats:
        for ch in cat.get("channels", []):
            if ch.get("type") == "voice":
                voice += 1
            else:
                text += 1
            if (ch.get("content") or {}).get("kind", "none") != "none":
                contents += 1
    for r in roles:
        perms += sum(1 for v in (r.get("permissions") or {}).values() if v)
    return {
        "roles": len([r for r in roles if not r.get("everyone")]),
        "categories": len(cats),
        "channels": text + voice,
        "text": text,
        "voice": voice,
        "contents": contents,
        "permissions": perms,
        "ticket_systems": len(plan.get("ticket_systems", [])),
        "auto_messages": len(plan.get("auto_messages", [])),
    }


def content_hash(payload: Any) -> str:
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()[:16]


def plan_fingerprint(plan: dict) -> str:
    data = json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def clone_plan(plan: dict) -> dict[str, Any]:
    return copy.deepcopy(plan)
