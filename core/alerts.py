"""Règles des alertes NX-DisBuild (sans Qt) : bots VPS déconnectés ou en erreur, activité VPS importée.

Module sans dépendance Qt : les décisions sont testables hors interface. L'affichage Windows
(zone de notification) est géré par `ui/notifications.py`.
"""
from __future__ import annotations

from typing import Any

MAX_LINES = 3
_SANCTION_LABELS = {
    "warn": "Avertissement",
    "mute": "Exclusion temporaire",
    "kick": "Expulsion",
    "ban": "Bannissement",
    "tempban": "Bannissement temporaire",
}


def _clip(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def vps_bot_problem(state: Any, discord: Any) -> str | None:
    """Clé du problème en cours d'un bot hébergé sur le VPS.

    - "" : bot sain ou arrêté normalement ;
    - "service:error" : service systemd en erreur sur le VPS ;
    - "discord:error" : erreur de connexion Discord signalée par le bot (jeton refusé, intents manquants…),
      même si le service s'est arrêté après l'erreur ;
    - "discord:disconnected" : service actif mais passerelle Discord déconnectée ;
    - None : état du VPS inconnu (aucune observation : le problème mémorisé reste inchangé).
    """
    service = str(state or "").strip().lower()
    if service in ("", "unknown"):
        return None
    conn = str(discord.get("state") or "").strip().lower() if isinstance(discord, dict) else ""
    if service == "error":
        return "service:error"
    if conn == "error":
        return "discord:error"
    if service == "running" and conn == "disconnected":
        return "discord:disconnected"
    return ""


def vps_bot_alert(bot_name: str, state: Any, message: Any, discord: Any, problem: str) -> dict[str, str] | None:
    """Titre, texte et genre de l'alerte Windows pour un problème donné."""
    name = _clip(bot_name, 60) or "Bot"
    conn = discord if isinstance(discord, dict) else {}
    discord_msg = _clip(conn.get("message"), 180)
    if problem == "discord:disconnected":
        return {
            "title": "Bot VPS déconnecté",
            "body": _clip(f"« {name} » : {discord_msg or 'Déconnecté de Discord.'}", 300),
            "kind": "warning",
        }
    if problem == "discord:error":
        return {
            "title": "Bot VPS en erreur Discord",
            "body": _clip(f"« {name} » : {discord_msg or 'Erreur de connexion Discord.'}", 300),
            "kind": "error",
        }
    if problem == "service:error":
        detail = _clip(message, 180) or "Le service du bot est en erreur sur le VPS."
        if discord_msg and discord_msg not in detail:
            detail = f"{detail} {discord_msg}"
        return {"title": "Bot VPS en erreur", "body": _clip(f"« {name} » : {detail}", 300), "kind": "error"}
    if problem == "stopped:unexpected":
        return {
            "title": "Bot VPS arrêté",
            "body": _clip(f"« {name} » : Le bot s'est arrêté sur le VPS.", 300),
            "kind": "warning",
        }
    return None


def _bot_label(bot_id: Any, bot_names: dict[int, str] | None) -> str:
    try:
        bid = int(bot_id)
    except (TypeError, ValueError):
        bid = 0
    name = _clip((bot_names or {}).get(bid, ""), 40)
    return f" (VPS · {name})" if name else " (VPS)"


def _group_text(lines: list[str]) -> str:
    shown = lines[:MAX_LINES]
    text = " ; ".join(shown)
    rest = len(lines) - len(shown)
    if rest == 1:
        text += " ; + 1 autre"
    elif rest > 1:
        text += f" ; + {rest} autres"
    return _clip(text, 340)


def activity_alerts(result: Any, bot_names: dict[int, str] | None = None) -> list[dict[str, str]]:
    """Alertes Windows pour les tickets, avertissements et sanctions nouvellement importés du VPS."""
    out: list[dict[str, str]] = []
    if not isinstance(result, dict):
        return out
    new = result.get("new")
    if not isinstance(new, dict):
        return out

    tickets = [t for t in (new.get("tickets") or []) if isinstance(t, dict)]
    if tickets:
        lines: list[str] = []
        for item in tickets:
            subject = _clip(item.get("subject"), 70) or "Sans sujet"
            who = _clip(item.get("opener_name"), 40) or _clip(item.get("opener_id"), 40)
            line = f"« {subject} »" + (f" par {who}" if who else "") + _bot_label(item.get("bot_id"), bot_names)
            lines.append(line)
        count = len(tickets)
        out.append({
            "title": "Nouveau ticket" if count == 1 else f"{count} nouveaux tickets",
            "body": _group_text(lines),
            "kind": "info",
        })

    warnings = [w for w in (new.get("warnings") or []) if isinstance(w, dict)]
    if warnings:
        lines = []
        for item in warnings:
            who = _clip(item.get("member_name"), 40) or _clip(item.get("member_id"), 40) or "Membre inconnu"
            reason = _clip(item.get("reason"), 90)
            line = who + (f" — {reason}" if reason else "") + _bot_label(item.get("bot_id"), bot_names)
            lines.append(line)
        count = len(warnings)
        out.append({
            "title": "Nouvel avertissement" if count == 1 else f"{count} nouveaux avertissements",
            "body": _group_text(lines),
            "kind": "warning",
        })

    sanctions = [s for s in (new.get("sanctions") or []) if isinstance(s, dict)]
    if sanctions:
        lines = []
        for item in sanctions:
            who = _clip(item.get("member_name"), 40) or _clip(item.get("member_id"), 40) or "Membre inconnu"
            raw_type = str(item.get("type") or "warn").strip().lower()
            stype = _SANCTION_LABELS.get(raw_type, raw_type.capitalize() or "Sanction")
            reason = _clip(item.get("reason"), 80)
            line = f"{stype} : {who}" + (f" — {reason}" if reason else "") + _bot_label(item.get("bot_id"), bot_names)
            lines.append(line)
        count = len(sanctions)
        out.append({
            "title": "Nouvelle sanction" if count == 1 else f"{count} nouvelles sanctions",
            "body": _group_text(lines),
            "kind": "warning",
        })
    return out
