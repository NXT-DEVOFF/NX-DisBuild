"""Bot Discord en ligne (passerelle) : tickets, bienvenue, messages automatiques, auto-modération, journaux.

Chaque bot configuré tourne dans un thread dédié avec sa propre boucle asyncio (BotHost).
Les gestionnaires d'interactions sont persistants : les boutons des panneaux de tickets
fonctionnent même après un redémarrage du bot.
"""
from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from datetime import timedelta
from typing import Any, Callable

import discord

from generators.content import ticket_welcome_message, welcome_message

from .rest import (
    TICKET_CLAIM_CUSTOM_ID, TICKET_CLOSE_CUSTOM_ID, TICKET_OPEN_CUSTOM_ID, DiscordError, clean_token, parse_emoji,
    translate_error,
)

LOG_COLOR = 0x5865F2
OK_COLOR = 0x57F287
WARN_COLOR = 0xFEE75C
ERR_COLOR = 0xED4245


def _sanitize_channel_part(text: str) -> str:
    s = re.sub(r"[^a-z0-9\-]+", "-", (text or "").lower()).strip("-")
    return s[:40] or "membre"


class TicketPanelView(discord.ui.View):
    """Vue persistante des panneaux de tickets (bouton d'ouverture)."""

    def __init__(self, runtime: "RuntimeClient"):
        super().__init__(timeout=None)
        self.runtime = runtime

    @discord.ui.button(label="Ouvrir un ticket", emoji="🎫", style=discord.ButtonStyle.primary, custom_id=TICKET_OPEN_CUSTOM_ID)
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):  # noqa: D401
        await self.runtime.handle_open_ticket(interaction)


class TicketControlView(discord.ui.View):
    """Vue persistante des boutons de gestion d'un ticket (réclamer / fermer)."""

    def __init__(self, runtime: "RuntimeClient"):
        super().__init__(timeout=None)
        self.runtime = runtime

    @discord.ui.button(label="Réclamer", emoji="📌", style=discord.ButtonStyle.secondary, custom_id=TICKET_CLAIM_CUSTOM_ID)
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.runtime.handle_claim_ticket(interaction)

    @discord.ui.button(label="Fermer le ticket", emoji="🔒", style=discord.ButtonStyle.danger, custom_id=TICKET_CLOSE_CUSTOM_ID)
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.runtime.handle_close_ticket(interaction)


class RuntimeClient(discord.Client):
    """Client de passerelle qui applique la configuration du serveur (tickets, accueil, modération)."""

    def __init__(self, bot_id: int, db: Any, host: "BotHost", **kwargs: Any):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(intents=intents, **kwargs)
        self.nx_bot_id = bot_id
        self.db = db
        self.host = host
        self._cfg_cache: dict[str, tuple[float, dict[str, Any] | None]] = {}
        self._auto_cooldown: dict[tuple[str, str], float] = {}
        self._ready_logged = False

    # ------------------------------------------------------------------ cycle
    async def setup_hook(self) -> None:
        self.add_view(TicketPanelView(self))
        self.add_view(TicketControlView(self))

    async def on_ready(self) -> None:
        self.host._set_connection("connected", str(self.user) if self.user else None)
        self.host._set_state("running", f"Connecté en tant que {self.user}")
        if not self._ready_logged:
            self._ready_logged = True
            self.host._log("success", f"Bot connecté : {self.user} (latence initiale {round(self.latency * 1000)} ms).")
            self.host._op("Bot connecté", str(self.user), "success")
        else:
            self.host._log("info", "Connexion Discord rétablie.")

    async def on_disconnect(self) -> None:
        if self.host._closing or self.host.connection == "reconnecting":
            return
        self.host._set_connection("reconnecting")
        self.host._set_state("reconnecting", "Déconnexion de la passerelle Discord, tentative de reconnexion…")
        if self._ready_logged:
            self.host._log("warn", "Déconnexion de la passerelle Discord, tentative de reconnexion…")

    async def on_resumed(self) -> None:
        self.host._set_connection("connected", str(self.user) if self.user else None)
        self.host._set_state("running", f"Connecté en tant que {self.user}")
        if self._ready_logged:
            self.host._log("info", "Connexion Discord rétablie.")

    # -------------------------------------------------------------- utilitaires
    def _guild_config(self, guild_id: int | str) -> dict[str, Any] | None:
        key = str(guild_id)
        now = time.time()
        cached = self._cfg_cache.get(key)
        if cached and now - cached[0] < 5:
            return cached[1]
        row = self.db.get_guild_config(key)
        data: dict[str, Any] | None = None
        if row:
            try:
                channels_map = json.loads(row.get("channels_json") or "{}")
                config = json.loads(row.get("config_json") or "{}")
                config["_channels"] = channels_map.get("channels", {})
                config["_roles"] = channels_map.get("roles", {})
                config["_server_id"] = row.get("server_id")
                data = config
            except (TypeError, ValueError):
                data = None
        self._cfg_cache[key] = (now, data)
        return data

    def _log_channel(self, guild: discord.Guild, cfg: dict[str, Any] | None) -> Any:
        if not cfg:
            return None
        cid = (cfg.get("moderation") or {}).get("log_channel_id")
        if not cid:
            return None
        ch = guild.get_channel(int(cid))
        return ch if isinstance(ch, discord.TextChannel) else None

    async def _send_log(self, guild: discord.Guild, title: str, description: str, color: int = LOG_COLOR) -> None:
        cfg = self._guild_config(guild.id)
        ch = self._log_channel(guild, cfg)
        if ch is None:
            return
        try:
            embed = discord.Embed(title=title, description=description[:4000], color=color, timestamp=discord.utils.utcnow())
            embed.set_footer(text="NX-DisBuild")
            await ch.send(embed=embed)
        except Exception:
            pass

    # -------------------------------------------------------------- arrivées
    async def on_member_join(self, member: discord.Member) -> None:
        cfg = self._guild_config(member.guild.id)
        if not cfg:
            return
        welcome = cfg.get("welcome") or {}
        if not welcome.get("enabled"):
            return
        cid = welcome.get("channel_id")
        if not cid:
            return
        channel = member.guild.get_channel(int(cid))
        if not isinstance(channel, discord.TextChannel):
            return
        server_name = cfg.get("server_name") or member.guild.name
        payload = welcome_message(welcome, server_name, member.mention, member.display_avatar.url if member.display_avatar else None)
        if not payload:
            return
        try:
            embed = discord.Embed.from_dict(payload["embed"]) if payload.get("embed") else None
            if embed is not None and "timestamp" in payload["embed"]:
                embed.timestamp = discord.utils.utcnow()
            await channel.send(content=payload.get("content"), embed=embed, allowed_mentions=discord.AllowedMentions(users=True))
            self.host._op("Bienvenue envoyée", f"{member} → #{channel.name}", "success", {"guild_id": str(member.guild.id)})
        except Exception as exc:
            self.host._log("warn", f"Message de bienvenue non envoyé : {exc}")

    async def on_member_remove(self, member: discord.Member) -> None:
        await self._send_log(member.guild, "Départ d'un membre", f"**{member}** (`{member.id}`) a quitté le serveur.", WARN_COLOR)

    # ------------------------------------------------------------- messages
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        cfg = self._guild_config(message.guild.id)
        if not cfg:
            return
        content = message.content or ""
        low = content.lower()

        # --- Auto-modération (mots interdits)
        moderation = cfg.get("moderation") or {}
        if moderation.get("enabled") and content:
            words = moderation.get("forbidden_words") or []
            found = None
            for w in words:
                wl = str(w).strip().lower()
                if wl and re.search(r"(?<!\w)" + re.escape(wl) + r"(?!\w)", low):
                    found = wl
                    break
            if found:
                perms = message.author.guild_permissions
                if perms.administrator or perms.manage_messages:
                    return
                await self._automod_word(message, cfg, found)
                return

        # --- Messages automatiques
        autos = cfg.get("auto_messages") or []
        channel_id = str(message.channel.id)
        for auto in autos:
            trigger = str(auto.get("trigger") or "").strip().lower()
            response = str(auto.get("response") or "").strip()
            if not trigger or not response:
                continue
            allowed_channels = [str(c) for c in (auto.get("channel_ids") or [])]
            if allowed_channels and channel_id not in allowed_channels:
                continue
            match = auto.get("match", "contains")
            hit = low.strip() == trigger if match == "exact" else trigger in low
            if not hit:
                continue
            key = (channel_id, trigger)
            now = time.time()
            if now - self._auto_cooldown.get(key, 0) < 20:
                break
            self._auto_cooldown[key] = now
            try:
                await message.channel.send(response[:2000], allowed_mentions=discord.AllowedMentions.none())
            except Exception:
                pass
            break

    async def _automod_word(self, message: discord.Message, cfg: dict[str, Any], word: str) -> None:
        moderation = cfg.get("moderation") or {}
        author = message.author
        guild = message.guild
        try:
            await message.delete()
        except Exception:
            pass
        channel = message.channel
        warn_template = moderation.get("warn_message") or "⚠️ {user}, ton message a été supprimé : langage interdit sur le serveur."
        notice = warn_template.replace("{user}", author.mention).replace("{{user}}", author.mention)[:1500]
        try:
            await channel.send(notice, delete_after=10, allowed_mentions=discord.AllowedMentions(users=True))
        except Exception:
            pass
        server_id = cfg.get("_server_id")
        guild_id = str(guild.id)
        # Règle de sanction : première règle dont la violation évoque le langage, sinon avertissement
        rule = None
        for s in moderation.get("sanctions") or []:
            v = str(s.get("violation") or "").lower()
            if any(t in v for t in ("insulte", "langage", "propos", "mot interdit", "vulgar")):
                rule = s
                break
        action = (rule or {}).get("action", "warn")
        duration = int((rule or {}).get("duration_minutes") or 0)
        result_text = "Avertissement enregistré"
        status = "Appliquée"
        try:
            if action == "mute" and duration > 0:
                await author.timeout(discord.utils.utcnow() + timedelta(minutes=duration), reason=f"NX-DisBuild • mot interdit ({word})")
                result_text = f"Exclusion temporaire de {duration} min"
            elif action == "kick":
                await author.kick(reason=f"NX-DisBuild • mot interdit ({word})")
                result_text = "Expulsion"
            elif action == "ban":
                await author.ban(reason=f"NX-DisBuild • mot interdit ({word})", delete_message_seconds=0)
                result_text = "Bannissement"
        except discord.Forbidden:
            result_text = "Sanction non appliquée (permissions insuffisantes du bot)"
            status = "Échec"
        except Exception as exc:
            result_text = f"Sanction non appliquée ({exc})"
            status = "Échec"
        try:
            self.db.add_warning(server_id, guild_id, str(author.id), str(author), "Auto-modération", f"Mot interdit : {word}", source="automod")
            self.db.add_sanction(server_id, guild_id, str(author.id), str(author), action, f"Mot interdit : {word}", duration, "Auto-modération", source="automod", status=status)
        except Exception:
            pass
        self.host._log("warn", f"Auto-modération : message de {author} supprimé (mot interdit « {word} ») — {result_text}.")
        self.host._op("Auto-modération", f"{author} dans #{getattr(channel, 'name', '?')}", "success" if status == "Appliquée" else "error",
                      {"mot": word, "sanction": action, "resultat": result_text})
        self.host._event("warnings")
        self.host._event("sanctions")
        await self._send_log(guild, "Auto-modération", f"**Membre :** {author.mention} (`{author.id}`)\n**Salon :** {channel.mention}\n**Mot interdit :** `{word}`\n**Sanction :** {result_text}", ERR_COLOR)

    async def on_message_delete(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        snippet = (message.content or "*message vide ou pièce jointe*")[:500]
        self.db.add_operation("bot", "Message supprimé", f"#{getattr(message.channel, 'name', '?')} — {message.author}", "info",
                              {"guild_id": str(message.guild.id), "auteur": str(message.author)})
        await self._send_log(message.guild, "Message supprimé", f"**Auteur :** {message.author.mention}\n**Salon :** {message.channel.mention}\n**Contenu :** {snippet}", WARN_COLOR)

    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if before.author.bot or before.guild is None or before.content == after.content:
            return
        if not (before.content or after.content):
            return
        await self._send_log(before.guild, "Message modifié", f"**Auteur :** {before.author.mention}\n**Salon :** {before.channel.mention}\n**Avant :** {(before.content or '')[:400]}\n**Après :** {(after.content or '')[:400]}", LOG_COLOR)

    # ------------------------------------------------------------------ tickets
    def _resolve_ticket_system(self, interaction: discord.Interaction) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """Retrouve (ligne ticket_systems, configuration du système) à partir du message du panneau."""
        row = None
        if interaction.message is not None:
            row = self.db.find_ticket_system_by_panel(str(interaction.message.id))
        guild = interaction.guild
        if row is None and guild is not None:
            rows = self.db.list_ticket_systems_by_guild(str(guild.id))
            if len(rows) == 1:
                row = rows[0]
        if row is None:
            return None, None
        try:
            config = json.loads(row.get("config_json") or "{}")
        except (TypeError, ValueError):
            config = {}
        return row, config

    async def handle_open_ticket(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("Les tickets ne fonctionnent que sur un serveur.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            row, system = self._resolve_ticket_system(interaction)
            if row is None or not system:
                await interaction.followup.send("Ce panneau de tickets n'est plus associé à une configuration. Prévenez un administrateur.", ephemeral=True)
                return
            user = interaction.user
            existing = self.db.find_open_ticket_for_user(str(guild.id), str(user.id))
            if existing:
                ch = guild.get_channel(int(existing["channel_id"])) if existing.get("channel_id") else None
                if ch is not None:
                    await interaction.followup.send(f"Tu as déjà un ticket ouvert : {ch.mention}.", ephemeral=True)
                    return
                self.db.update_ticket(existing["id"], status="closed", closed_at=time.strftime("%Y-%m-%d %H:%M:%S"))
            me = guild.me
            if me is None or not (me.guild_permissions.manage_channels or me.guild_permissions.administrator):
                await interaction.followup.send("Je n'ai pas la permission « Gérer les salons » pour ouvrir un ticket. Préviens un administrateur.", ephemeral=True)
                return
            cfg = self._guild_config(guild.id) or {}
            server_name = cfg.get("server_name") or guild.name
            server_id = cfg.get("_server_id", row.get("server_id"))
            role_ids = cfg.get("_roles") or {}
            support_roles = []
            for rk in system.get("support_role_keys") or []:
                rid = role_ids.get(rk)
                role = guild.get_role(int(rid)) if rid else None
                if role is None:
                    role = discord.utils.get(guild.roles, name=rk)
                if role is not None and role not in support_roles:
                    support_roles.append(role)

            # Catégorie des tickets
            cat_name = (system.get("category_name") or "TICKETS").strip()[:95] or "TICKETS"
            category = discord.utils.get(guild.categories, name=cat_name)
            if category is None:
                category = await guild.create_category(cat_name, overwrites={guild.default_role: discord.PermissionOverwrite(view_channel=False)}, reason="NX-DisBuild • catégorie de tickets")

            # Surcharges du salon de ticket
            overwrites: dict[Any, discord.PermissionOverwrite] = {
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True, add_reactions=True, use_application_commands=True),
                me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True, manage_messages=True, embed_links=True, attach_files=True),
            }
            for role in support_roles:
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_messages=True, attach_files=True, embed_links=True, add_reactions=True)

            base_name = f"ticket-{_sanitize_channel_part(user.name)}"
            ch_name = base_name
            i = 2
            while discord.utils.get(guild.text_channels, name=ch_name) is not None:
                ch_name = f"{base_name[:36]}-{i}"
                i += 1
            ticket_channel = await category.create_text_channel(
                ch_name, overwrites=overwrites, topic=f"Ticket {system.get('name', 'Support')} • {user}",
                reason="NX-DisBuild • ouverture de ticket",
            )
            ticket_id = self.db.add_ticket(server_id, str(guild.id), str(ticket_channel.id), row["key"], system.get("type", "support"),
                                           system.get("name", "Support"), str(user.id), str(user))
            payload = ticket_welcome_message(system, user.mention, server_name)
            embed = discord.Embed.from_dict(payload["embed"])
            await ticket_channel.send(content=user.mention, embed=embed, view=TicketControlView(self),
                                      allowed_mentions=discord.AllowedMentions(users=True))
            await interaction.followup.send(f"Ton ticket est ouvert : {ticket_channel.mention}.", ephemeral=True)
            self.host._log("success", f"Ticket #{ticket_id} ouvert par {user} → #{ticket_channel.name}.")
            self.host._op("Ticket ouvert", f"{system.get('name', 'Support')} — {user}", "success", {"ticket_id": ticket_id, "guild_id": str(guild.id)})
            self.host._event("tickets")
            await self._send_log(guild, "Ticket ouvert", f"**Ticket :** {ticket_channel.mention}\n**Système :** {system.get('name', 'Support')}\n**Membre :** {user.mention}", OK_COLOR)
        except discord.Forbidden:
            await interaction.followup.send("Je n'ai pas les permissions nécessaires pour créer le ticket (Gérer les salons / Gérer les rôles).", ephemeral=True)
        except Exception as exc:
            self.host._log("error", f"Ouverture de ticket impossible : {exc}")
            try:
                await interaction.followup.send("Une erreur est survenue pendant l'ouverture du ticket. Réessaie ou contacte un administrateur.", ephemeral=True)
            except Exception:
                pass

    def _is_support_member(self, interaction: discord.Interaction, ticket: dict[str, Any]) -> bool:
        member = interaction.user
        if not isinstance(member, discord.Member):
            return False
        if member.guild_permissions.administrator or member.guild_permissions.manage_channels:
            return True
        rows = self.db.list_ticket_systems(ticket.get("server_id"))
        row = next((r for r in rows if r["key"] == ticket.get("panel_key")), None)
        if row:
            try:
                system = json.loads(row.get("config_json") or "{}")
            except (TypeError, ValueError):
                system = {}
            cfg = self._guild_config(member.guild.id) or {}
            role_ids = cfg.get("_roles") or {}
            for rk in system.get("support_role_keys") or []:
                rid = role_ids.get(rk)
                role = member.guild.get_role(int(rid)) if rid else None
                if role is None:
                    role = discord.utils.get(member.guild.roles, name=rk)
                if role is not None and role in member.roles:
                    return True
        return member.guild_permissions.manage_messages

    async def handle_claim_ticket(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or interaction.channel is None:
            await interaction.response.send_message("Action impossible ici.", ephemeral=True)
            return
        ticket = self.db.find_open_ticket_by_channel(str(interaction.channel.id))
        if ticket is None:
            await interaction.response.send_message("Ce salon n'est pas un ticket ouvert.", ephemeral=True)
            return
        if not self._is_support_member(interaction, ticket):
            await interaction.response.send_message("Seul un membre de l'équipe support peut réclamer ce ticket.", ephemeral=True)
            return
        self.db.update_ticket(ticket["id"], claimed_by=str(interaction.user))
        await interaction.response.send_message("📌 Ticket réclamé. Un membre de l'équipe va s'occuper de toi.", ephemeral=False)
        self.host._log("info", f"Ticket #{ticket['id']} réclamé par {interaction.user}.")
        self.host._op("Ticket réclamé", f"Ticket #{ticket['id']} — {interaction.user}", "success", {"ticket_id": ticket["id"]})
        self.host._event("tickets")

    async def handle_close_ticket(self, interaction: discord.Interaction) -> None:
        channel = interaction.channel
        guild = interaction.guild
        if guild is None or channel is None:
            await interaction.response.send_message("Action impossible ici.", ephemeral=True)
            return
        ticket = self.db.find_open_ticket_by_channel(str(channel.id))
        if ticket is None:
            await interaction.response.send_message("Ce salon n'est pas un ticket ouvert.", ephemeral=True)
            return
        is_opener = str(interaction.user.id) == str(ticket.get("opener_id"))
        if not is_opener and not self._is_support_member(interaction, ticket):
            await interaction.response.send_message("Seul l'auteur du ticket ou l'équipe support peut le fermer.", ephemeral=True)
            return
        self.db.update_ticket(ticket["id"], status="closed", closed_at=time.strftime("%Y-%m-%d %H:%M:%S"), closed_by=str(interaction.user))
        await interaction.response.send_message(f"🔒 Ticket fermé par {interaction.user.mention}. Le salon sera supprimé dans 5 secondes.", allowed_mentions=discord.AllowedMentions.none())
        self.host._log("info", f"Ticket #{ticket['id']} fermé par {interaction.user}.")
        self.host._op("Ticket fermé", f"Ticket #{ticket['id']} — {interaction.user}", "success", {"ticket_id": ticket["id"], "guild_id": str(guild.id)})
        self.host._event("tickets")
        await self._send_log(guild, "Ticket fermé", f"**Salon :** #{channel.name}\n**Fermé par :** {interaction.user.mention}\n**Ouvert par :** <@{ticket.get('opener_id')}>", WARN_COLOR)
        await asyncio.sleep(5)
        try:
            await channel.delete(reason="NX-DisBuild • ticket fermé")
        except Exception:
            try:
                opener = guild.get_member(int(ticket["opener_id"])) if ticket.get("opener_id") else None
                if opener is not None:
                    await channel.set_permissions(opener, overwrite=discord.PermissionOverwrite(view_channel=False, send_messages=False))
            except Exception:
                pass


class BotHost:
    """Héberge un bot dans un thread dédié (boucle asyncio indépendante de l'interface)."""

    def __init__(self, bot_id: int, name: str, token: str, db: Any, *, on_state: Callable[[int, str, str], None] | None = None,
                 on_log: Callable[[int, str, str], None] | None = None, on_event: Callable[[str], None] | None = None):
        self.bot_id = bot_id
        self.name = name
        self.token = token
        self.db = db
        self.on_state = on_state
        self.on_log = on_log
        self.on_event = on_event
        self.state = "stopped"
        self.state_message = "Arrêté"
        # État réel de la passerelle Discord : connected, connecting, reconnecting, disconnected, error.
        self.connection = "disconnected"
        self.connected = False
        self.discord_user = ""
        self._closing = False
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: RuntimeClient | None = None
        self._lock = threading.RLock()
        self._ready = threading.Event()

    # ------------------------------------------------------------ notifications
    def _set_connection(self, connection: str, user: str | None = None) -> None:
        self.connection = connection
        self.connected = connection == "connected"
        if user is not None:
            self.discord_user = str(user or "")
        elif connection in ("connecting", "disconnected", "error"):
            self.discord_user = ""

    def _set_state(self, state: str, message: str) -> None:
        self.state = state
        self.state_message = message
        if self.on_state:
            try:
                self.on_state(self.bot_id, state, message)
            except Exception:
                pass

    def _log(self, level: str, message: str) -> None:
        if self.on_log:
            try:
                self.on_log(self.bot_id, level, message)
            except Exception:
                pass

    def _op(self, action: str, target: str, status: str = "success", details: dict[str, Any] | None = None) -> None:
        try:
            self.db.add_operation("bot", f"[{self.name}] {action}", target, status, details or {})
        except Exception:
            pass
        self._event("operations")

    def _event(self, topic: str) -> None:
        if self.on_event:
            try:
                self.on_event(topic)
            except Exception:
                pass

    # ------------------------------------------------------------------ contrôle
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self.is_running():
                return
            try:
                token = clean_token(self.token)
            except DiscordError as err:
                self._set_connection("error")
                self._set_state("error", err.message)
                self._log("error", err.message)
                return
            self._closing = False
            self._ready.clear()
            self._set_connection("connecting")
            self._set_state("starting", "Connexion à Discord…")
            self._log("info", "Démarrage du bot…")
            self._thread = threading.Thread(target=self._run, args=(token,), name=f"nxbot-{self.bot_id}", daemon=True)
            self._thread.start()

    def _run(self, token: str) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        client = RuntimeClient(self.bot_id, self.db, self, token=token)
        self._client = client
        self._ready.set()
        try:
            loop.run_until_complete(client.start(token))
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            err = translate_error(exc)
            self._set_connection("error")
            self._set_state("error", err.message)
            self._log("error", err.message)
            self._op("Échec de connexion", self.name, "error", {"erreur": err.message})
        finally:
            try:
                pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
                for t in pending:
                    t.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:
                pass
            try:
                loop.close()
            except Exception:
                pass
            self._client = None
            self._loop = None
            if self.state != "error":
                self._set_connection("disconnected")
                self._set_state("stopped", "Arrêté")
            self._log("info", "Bot arrêté.")

    def stop(self, timeout: float = 12.0) -> None:
        self._closing = True
        client = self._client
        loop = self._loop
        self._ready.wait(timeout=5)
        if client is not None and loop is not None:
            try:
                if loop.is_running():
                    fut = asyncio.run_coroutine_threadsafe(client.close(), loop)
                    try:
                        fut.result(timeout=timeout)
                    except Exception:
                        pass
                else:
                    loop.call_soon_threadsafe(lambda: asyncio.ensure_future(client.close()))
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout + 2)
        if self.is_running():
            # Dernier recours : le thread est démoniaque, il s'arrêtera avec le processus.
            self._log("warn", "Le bot met plus de temps que prévu à s'arrêter.")
