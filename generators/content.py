"""Construction des messages Discord (embeds, panneaux de tickets) à partir du plan.

Chaque fonction retourne des « payloads » prêts pour discord.py :
    {"content": str | None, "embeds": [dict, ...]}   (embeds au format Discord : couleur en entier)
"""
from __future__ import annotations

from typing import Any

from core.plan import CONTENT_KIND_LABELS, TICKET_TYPE_EMOJI, hex_to_int
from core.utils import truncate

FOOTER_TEXT = "NX-DisBuild"
MAX_EMBED_DESC = 4000
MAX_CONTENT = 1900
MAX_EMBEDS = 10


def _split_text(text: str, limit: int) -> list[str]:
    """Découpe un texte long en morceaux ≤ limit, de préférence aux sauts de ligne."""
    text = (text or "").strip()
    if len(text) <= limit:
        return [text] if text else []
    parts: list[str] = []
    remaining = text
    while len(remaining) > limit:
        cut = remaining.rfind("\n\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        parts.append(remaining)
    return parts


def render_placeholders(text: str, server_name: str, user_mention: str = "{user}") -> str:
    """Remplace les espaces réservés {{user}} / {{server}} (et {user} / {server})."""
    out = text or ""
    out = out.replace("{{user}}", user_mention).replace("{{server}}", server_name)
    out = out.replace("{user}", user_mention).replace("{server}", server_name)
    return out


def truncate_title(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def content_to_messages(content: dict[str, Any] | None, server_name: str, author_name: str | None = None) -> list[dict[str, Any]]:
    """Convertit un contenu de salon en payloads Discord : [{"content": ..., "embeds": [...]}]."""
    if not content:
        return []
    kind = content.get("kind") or "none"
    if kind == "none":
        return []
    title = render_placeholders((content.get("title") or "").strip(), server_name)
    body = render_placeholders((content.get("body") or "").strip(), server_name)
    if not title and not body:
        return []
    color = hex_to_int(content.get("color"), 0x5865F2)
    footer = {"text": f"{FOOTER_TEXT} • {CONTENT_KIND_LABELS.get(kind, 'Message')}"}
    if not bool(content.get("embed", True)):
        text = f"**{title}**\n{body}" if title else body
        return [{"content": chunk, "embeds": []} for chunk in _split_text(text, MAX_CONTENT)]
    chunks = _split_text(body, MAX_EMBED_DESC) or [""]
    truncated = False
    if len(chunks) > MAX_EMBEDS:
        chunks = chunks[:MAX_EMBEDS]
        truncated = True
    embeds: list[dict[str, Any]] = []
    for i, chunk in enumerate(chunks):
        embed: dict[str, Any] = {"color": color, "footer": footer}
        if title and i == 0:
            embed["title"] = truncate_title(title, 256)
            if author_name:
                embed["author"] = {"name": truncate_title(author_name, 256)}
        elif i > 0:
            embed["title"] = truncate_title(f"{title} (suite {i})" if title else f"Suite {i}", 256)
        if chunk:
            embed["description"] = chunk
        embeds.append(embed)
    if truncated and embeds:
        last = embeds[-1]
        last["description"] = (last.get("description") or "") + "\n\n*… Message tronqué (limite Discord de 10 embeds).*"
    return [{"content": None, "embeds": embeds}]


def ticket_panel_message(system: dict[str, Any], server_name: str) -> dict[str, Any]:
    """Construit le message du panneau de tickets : {content, embeds, button_label, button_emoji}."""
    title = render_placeholders((system.get("title") or f"{system.get('name', 'Support')} — Ouvrir un ticket").strip(), server_name)
    description = render_placeholders((system.get("description") or "").strip(), server_name)
    embed: dict[str, Any] = {
        "title": truncate_title(title, 256),
        "description": description[:MAX_EMBED_DESC] or "Cliquez sur le bouton ci-dessous pour ouvrir un ticket.",
        "color": hex_to_int(system.get("color"), 0x5865F2),
        "footer": {"text": f"{FOOTER_TEXT} • {system.get('name', 'Tickets')}"},
    }
    label = (system.get("button_label") or "Ouvrir un ticket").strip()[:80] or "Ouvrir un ticket"
    emoji = (system.get("button_emoji") or TICKET_TYPE_EMOJI.get(system.get("type", "support"), "🎫")).strip()
    return {"content": None, "embeds": [embed], "button_label": label, "button_emoji": emoji}


def welcome_message(welcome: dict[str, Any], server_name: str, user_mention: str, user_avatar: str | None = None) -> dict[str, Any] | None:
    """Construit le message de bienvenue envoyé à l'arrivée d'un membre."""
    if not welcome or not welcome.get("enabled"):
        return None
    title = render_placeholders(welcome.get("title") or "Bienvenue !", server_name, user_mention)
    body = render_placeholders(welcome.get("message") or "", server_name, user_mention).strip()
    if not body:
        body = f"Bienvenue sur **{server_name}**, {user_mention} ! Consulte le règlement et présente-toi à la communauté."
    if welcome.get("embed", True):
        embed: dict[str, Any] = {
            "title": truncate_title(title, 256), "description": body[:MAX_EMBED_DESC],
            "color": hex_to_int(welcome.get("color"), 0x5865F2),
        }
        if user_avatar:
            embed["thumbnail"] = {"url": user_avatar}
        return {"content": user_mention, "embed": embed, "title": title, "body": body}
    return {"content": f"{user_mention}\n**{title}**\n{body}"[:MAX_CONTENT], "embed": None, "title": title, "body": body}


def ticket_welcome_message(system: dict[str, Any], user_mention: str, server_name: str) -> dict[str, Any]:
    """Message affiché dans le salon de ticket fraîchement créé."""
    custom = render_placeholders((system.get("welcome_message") or "").strip(), server_name, user_mention)
    questions = [q for q in (system.get("questions") or []) if q]
    lines: list[str] = []
    if custom:
        lines.append(custom)
    else:
        lines.append(f"Bonjour {user_mention}, merci d'avoir ouvert un ticket **{system.get('name', 'Support')}**.")
        lines.append("Un membre de l'équipe va prendre en charge votre demande. Décrivez votre demande avec le plus de détails possible.")
    if questions:
        lines.append("")
        lines.append("**Merci de répondre aux questions suivantes :**")
        for i, q in enumerate(questions, 1):
            lines.append(f"{i}. {q}")
    lines.append("")
    lines.append("*Un membre de l'équipe peut réclamer ce ticket ou le fermer avec les boutons ci-dessous.*")
    embed = {
        "title": f"Ticket {system.get('name', 'Support')}",
        "description": "\n".join(lines)[:MAX_EMBED_DESC],
        "color": hex_to_int(system.get("color"), 0x5865F2),
        "footer": {"text": FOOTER_TEXT},
    }
    return {"content": user_mention, "embed": embed}


def describe_content(content: dict[str, Any] | None) -> str:
    if not content or (content.get("kind") or "none") == "none":
        return "Aucun message"
    kind = content.get("kind", "none")
    label = CONTENT_KIND_LABELS.get(kind, kind)
    title = (content.get("title") or "").strip()
    return f"{label} — {title}" if title else label
