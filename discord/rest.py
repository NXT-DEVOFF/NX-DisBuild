"""Opérations REST Discord via discord.py (connexion HTTP sans passerelle)."""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, TypeVar

import discord

TICKET_OPEN_CUSTOM_ID = "nx_ticket_open"
TICKET_CLOSE_CUSTOM_ID = "nx_ticket_close"
TICKET_CLAIM_CUSTOM_ID = "nx_ticket_claim"

T = TypeVar("T")

# Permissions demandées pour l'invitation du bot (hors administrateur)
RECOMMENDED_BOT_PERMS: list[str] = [
    "view_channel", "manage_channels", "manage_roles", "manage_guild", "manage_messages", "manage_threads",
    "manage_nicknames", "manage_emojis_and_stickers", "kick_members", "ban_members", "moderate_members",
    "view_audit_log", "send_messages", "send_messages_in_threads", "embed_links", "attach_files",
    "add_reactions", "read_message_history", "mention_everyone", "use_external_emojis", "add_reactions",
    "connect", "speak", "mute_members", "deafen_members", "move_members", "create_public_threads",
    "use_application_commands", "pin_messages",
]

# Permissions strictement nécessaires au déploiement d'un plan
DEPLOY_REQUIRED_PERMS: dict[str, str] = {
    "manage_roles": "Gérer les rôles",
    "manage_channels": "Gérer les salons",
    "view_channel": "Voir les salons",
    "send_messages": "Envoyer des messages",
    "embed_links": "Intégrer des liens",
    "read_message_history": "Voir l'historique",
}
DEPLOY_OPTIONAL_PERMS: dict[str, str] = {
    "manage_guild": "Gérer le serveur (renommage, icône)",
    "manage_messages": "Gérer les messages",
}


class DiscordError(Exception):
    """Erreur Discord avec un message clair en français."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.message = message
        self.detail = detail


def clean_token(token: str) -> str:
    t = (token or "").strip()
    if t.lower().startswith("bot "):
        t = t[4:].strip()
    if not t:
        raise DiscordError("Le jeton du bot est vide.")
    if any(c in t for c in "\r\n\t ") or len(t) < 30:
        raise DiscordError("Le jeton du bot est invalide. Copiez le jeton complet depuis le portail développeur Discord (Bot → Reset Token).")
    return t


def translate_error(exc: BaseException) -> DiscordError:
    """Traduit une exception discord.py / réseau en message utilisateur."""
    if isinstance(exc, DiscordError):
        return exc
    if isinstance(exc, discord.LoginFailure):
        return DiscordError("Jeton de bot invalide ou révoqué. Vérifiez le jeton dans le portail développeur Discord (Bot → Reset Token).")
    if isinstance(exc, discord.PrivilegedIntentsRequired):
        return DiscordError(
            "Le bot utilise des intents privilégiés (Server Members et Message Content) qui ne sont pas activés. "
            "Ouvrez le portail développeur Discord → votre application → Bot → Privileged Gateway Intents, "
            "activez « Server Members Intent » et « Message Content Intent », puis relancez le bot."
        )
    if isinstance(exc, discord.Forbidden):
        detail = getattr(exc, "text", "") or ""
        return DiscordError("Le bot n'a pas les permissions nécessaires pour cette action (403).", str(detail)[:300])
    if isinstance(exc, discord.NotFound):
        return DiscordError("Ressource Discord introuvable (404) : le serveur, le salon ou le message n'existe plus.")
    if isinstance(exc, discord.HTTPException):
        status = getattr(exc, "status", 0)
        detail = (getattr(exc, "text", "") or str(exc))[:300]
        if status == 429:
            return DiscordError("Limite de débit Discord atteinte (429). Patientez quelques instants avant de réessayer.", detail)
        if status == 401:
            return DiscordError("Authentification Discord refusée (401). Le jeton du bot est invalide.", detail)
        if status in (500, 502, 503, 504):
            return DiscordError(f"Les serveurs Discord sont temporairement indisponibles ({status}). Réessayez dans un instant.", detail)
        return DiscordError(f"Discord a refusé la requête ({status}).", detail)
    name = type(exc).__name__
    if "Timeout" in name:
        return DiscordError("Délai dépassé : les serveurs Discord n'ont pas répondu à temps.")
    if "ClientError" in name or "ConnectorError" in name or isinstance(exc, OSError):
        return DiscordError("Connexion aux serveurs Discord impossible. Vérifiez votre connexion Internet ou votre pare-feu.")
    return DiscordError(f"Erreur Discord inattendue : {exc}")


async def _with_client(token: str, action: Callable[[discord.Client], Awaitable[T]]) -> T:
    try:
        tok = clean_token(token)
    except DiscordError:
        raise
    client = discord.Client(intents=discord.Intents.none())
    try:
        await client.login(tok)
    except Exception as exc:
        try:
            await client.close()
        except Exception:
            pass
        raise translate_error(exc) from exc
    try:
        return await action(client)
    except DiscordError:
        raise
    except Exception as exc:
        raise translate_error(exc) from exc
    finally:
        try:
            await client.close()
        except Exception:
            pass


def run_coro(coro: Awaitable[T]) -> T:
    """Exécute une coroutine dans une boucle asyncio dédiée (à appeler depuis un thread de travail)."""
    return asyncio.run(coro)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Informations sur le bot
# ---------------------------------------------------------------------------
def _bot_info(client: discord.Client) -> dict[str, Any]:
    u = client.user
    return {
        "id": str(u.id), "name": u.name, "display_name": u.display_name,
        "avatar_url": str(u.display_avatar.url) if u.display_avatar else None,
    }


def fetch_bot_info(token: str) -> dict[str, Any]:
    """Valide le jeton et retourne les informations du bot : {id, name, display_name, avatar_url}."""
    async def action(client: discord.Client) -> dict[str, Any]:
        return _bot_info(client)
    return run_coro(_with_client(token, action))


# ---------------------------------------------------------------------------
# Serveurs (guildes) du bot
# ---------------------------------------------------------------------------
def fetch_guilds(token: str) -> list[dict[str, Any]]:
    """Liste les serveurs où le bot est présent."""
    async def action(client: discord.Client) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        async for g in client.fetch_guilds(limit=200, with_counts=True):
            out.append({
                "id": str(g.id), "name": g.name,
                "icon_url": str(g.icon.url) if getattr(g, "icon", None) else None,
                "owner": bool(getattr(g, "owner", False)),
            })
        out.sort(key=lambda g: (not g["owner"], g["name"].lower()))
        return out
    return run_coro(_with_client(token, action))


def fetch_guild_text_channels(token: str, guild_id: str) -> list[dict[str, Any]]:
    """Liste les salons textuels d'un serveur : [{id, name, category}]."""
    async def action(client: discord.Client) -> list[dict[str, Any]]:
        guild = await client.fetch_guild(int(guild_id))
        channels = await guild.fetch_channels()
        out = []
        for ch in channels:
            if isinstance(ch, discord.TextChannel):
                out.append({"id": str(ch.id), "name": ch.name, "category": ch.category.name if ch.category else "—"})
        out.sort(key=lambda c: (c["category"].lower(), c["name"].lower()))
        return out
    return run_coro(_with_client(token, action))


def preflight(token: str, guild_id: str) -> dict[str, Any]:
    """Vérifie que le bot est sur le serveur et liste ses permissions effectives."""
    async def action(client: discord.Client) -> dict[str, Any]:
        guild = await client.fetch_guild(int(guild_id))
        me = await guild.fetch_member(client.user.id)
        gp = me.guild_permissions
        perms = {k: bool(getattr(gp, k, False)) for k in list(DEPLOY_REQUIRED_PERMS) + list(DEPLOY_OPTIONAL_PERMS) + ["administrator", "kick_members", "ban_members", "add_reactions", "attach_files", "manage_nicknames"]}
        missing = [] if gp.administrator else [label for k, label in DEPLOY_REQUIRED_PERMS.items() if not perms.get(k)]
        missing_optional = [] if gp.administrator else [label for k, label in DEPLOY_OPTIONAL_PERMS.items() if not perms.get(k)]
        return {
            "guild_id": str(guild.id), "guild_name": guild.name,
            "bot_id": str(client.user.id), "bot_name": str(client.user),
            "top_role_position": me.top_role.position if me.top_role else 0,
            "roles_count": len(guild.roles),
            "permissions": perms, "missing": missing, "missing_optional": missing_optional,
            "ok": len(missing) == 0,
        }
    return run_coro(_with_client(token, action))


# ---------------------------------------------------------------------------
# Liens d'invitation
# ---------------------------------------------------------------------------
def permissions_value(perms: list[str] | None = None, administrator: bool = False) -> int:
    if administrator:
        return 8
    valid = discord.Permissions.VALID_FLAGS
    kwargs = {p: True for p in (perms or RECOMMENDED_BOT_PERMS) if p in valid}
    return discord.Permissions(**kwargs).value


def build_invite_url(client_id: str, administrator: bool = True, perms: list[str] | None = None) -> str:
    cid = str(client_id or "").strip()
    if not cid.isdigit():
        return ""
    value = permissions_value(perms, administrator=administrator)
    return f"https://discord.com/oauth2/authorize?client_id={cid}&permissions={value}&integration_type=0&scope=bot+applications.commands"


# ---------------------------------------------------------------------------
# Emojis & vues de panneaux
# ---------------------------------------------------------------------------
def parse_emoji(emoji: str | None) -> Any:
    e = (emoji or "").strip()
    if not e:
        return None
    if e.startswith("<") and e.endswith(">") and ":" in e:
        try:
            return discord.PartialEmoji.from_str(e)
        except Exception:
            return None
    return e[:8]


def build_panel_view(system: dict[str, Any]) -> discord.ui.View:
    """Vue persistante du panneau de tickets (bouton d'ouverture)."""
    view = discord.ui.View(timeout=None)
    label = (system.get("button_label") or "Ouvrir un ticket").strip()[:80] or "Ouvrir un ticket"
    emoji = parse_emoji(system.get("button_emoji") or "🎫")
    button = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.primary, custom_id=TICKET_OPEN_CUSTOM_ID)
    view.add_item(button)
    return view


def post_ticket_panel(token: str, channel_id: str, system: dict[str, Any], server_name: str, old_message_id: str | None = None) -> dict[str, Any]:
    """Publie (ou remplace) un panneau de tickets dans un salon textuel. Retourne {channel_id, message_id}."""
    from generators.content import ticket_panel_message

    async def action(client: discord.Client) -> dict[str, Any]:
        channel = await client.fetch_channel(int(channel_id))
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            raise DiscordError("Le salon choisi n'est pas un salon textuel.")
        payload = ticket_panel_message(system, server_name)
        embed = discord.Embed.from_dict(payload["embeds"][0])
        view = build_panel_view(system)
        if old_message_id:
            try:
                old = await channel.fetch_message(int(old_message_id))
                await old.delete()
            except Exception:
                pass
        msg = await channel.send(embed=embed, view=view)
        return {"channel_id": str(channel.id), "message_id": str(msg.id)}
    return run_coro(_with_client(token, action))
