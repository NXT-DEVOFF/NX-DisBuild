"""Déploiement d'un plan de serveur sur un serveur Discord réel (via discord.py, REST).

Fonctionnalités :
- mise à jour idempotente (rôles, catégories et salons existants mis à jour plutôt que dupliqués) ;
- application des permissions (rôles, catégories, salons) ;
- publication des règlements, annonces, messages de bienvenue et panneaux de tickets ;
- mode simulation (aucune modification) et annulation coopérative.
"""
from __future__ import annotations

import asyncio
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import discord

from core.permissions import EVERYONE
from core.plan import (
    content_hash, hex_to_int, ordered_roles, sanitize_text_channel_name, sanitize_voice_channel_name, validate_plan,
)
from generators.content import content_to_messages, ticket_panel_message

from .rest import (
    DEPLOY_OPTIONAL_PERMS, DEPLOY_REQUIRED_PERMS, DiscordError, _with_client, build_panel_view, clean_token,
    run_coro, translate_error,
)


@dataclass
class DeployOptions:
    rename_server: bool = False
    update_icon: bool = False
    post_messages: bool = True
    update_existing: bool = True
    dry_run: bool = False


class DeployCancelled(Exception):
    """Déploiement interrompu par l'utilisateur."""


def _valid_flags() -> dict[str, int]:
    return dict(discord.Permissions.VALID_FLAGS)


def role_permissions(role: dict[str, Any]) -> discord.Permissions:
    valid = _valid_flags()
    kwargs = {k: True for k, v in (role.get("permissions") or {}).items() if v and k in valid}
    return discord.Permissions(**kwargs)


def overwrite_from_plan(ow: dict[str, Any]) -> discord.PermissionOverwrite:
    valid = _valid_flags()
    allow = {k: True for k in ow.get("allow", []) if k in valid}
    deny = {k: False for k in ow.get("deny", []) if k in valid and k not in allow}
    return discord.PermissionOverwrite(**allow, **deny)


def prepare_icon_bytes(path: str | Path) -> bytes | None:
    """Recadre l'icône en carré 512×512 PNG (format accepté par Discord)."""
    p = Path(path)
    if not p.exists():
        return None
    try:
        from PIL import Image
        img = Image.open(p)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        w, h = img.size
        side = min(w, h)
        left, top = (w - side) // 2, (h - side) // 2
        img = img.crop((left, top, left + side, top + side))
        resample = getattr(Image, "Resampling", Image).LANCZOS
        img = img.resize((512, 512), resample)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None


class _Deployer:
    def __init__(self, client: discord.Client, guild: discord.Guild, me: discord.Member, plan: dict[str, Any],
                 options: DeployOptions, emit: Callable[[str, str], None], is_cancelled: Callable[[], bool] | None,
                 existing_messages: dict[Any, dict[str, Any]] | None, icon_path: str | Path | None):
        self.client = client
        self.guild = guild
        self.me = me
        self.plan = plan
        self.options = options
        self.emit = emit
        self.is_cancelled = is_cancelled
        self.existing_messages = existing_messages or {}
        self.icon_path = icon_path
        self.warnings: list[str] = []
        self.errors: list[str] = []
        self.role_map: dict[str, discord.Role] = {}
        self.channel_objs: dict[str, Any] = {}
        self.categories_by_key: dict[str, Any] = {}
        self.existing_roles: list[discord.Role] = []
        self.existing_cats: list[discord.CategoryChannel] = []
        self.existing_text: list[discord.TextChannel] = []
        self.existing_voice: list[discord.VoiceChannel] = []
        self.report: dict[str, Any] = {
            "guild_id": str(guild.id), "guild_name": guild.name, "dry_run": options.dry_run, "cancelled": False,
            "roles": {"created": [], "updated": [], "unchanged": []},
            "categories": {"created": [], "updated": [], "unchanged": []},
            "channels": {"created": [], "updated": [], "unchanged": []},
            "messages": [], "warnings": self.warnings, "errors": self.errors,
            "channels_map": {}, "roles_map": {}, "guild_renamed": False, "icon_updated": False,
        }
        self._pos_warned = False

    # ------------------------------------------------------------------ outils
    def _warn(self, msg: str) -> None:
        self.warnings.append(msg)
        self.emit("warn", msg)

    def _error(self, msg: str) -> None:
        self.errors.append(msg)
        self.emit("error", msg)

    def _check_cancel(self) -> None:
        if self.is_cancelled and self.is_cancelled():
            raise DeployCancelled()

    def _resolve_overwrites(self, ow_list: list[dict[str, Any]] | None, owner_label: str) -> dict[Any, discord.PermissionOverwrite]:
        out: dict[Any, discord.PermissionOverwrite] = {}
        for ow in ow_list or []:
            target_name = ow.get("target") or EVERYONE
            key = target_name[5:] if target_name.startswith("role:") else target_name
            if key == EVERYONE:
                key = "everyone"
            target = self.role_map.get(key)
            if target is None:
                self._warn(f"Surcharge ignorée dans « {owner_label} » : rôle « {key} » introuvable sur le serveur.")
                continue
            out[target] = overwrite_from_plan(ow)
        return out

    async def _apply_overwrites(self, channel_obj: Any, desired: dict[Any, discord.PermissionOverwrite], label: str) -> int:
        changes = 0
        for target, ow in desired.items():
            cur = channel_obj.overwrites.get(target)
            d_allow, d_deny = ow.pair()
            if cur is not None:
                c_allow, c_deny = cur.pair()
                if c_allow.value == d_allow.value and c_deny.value == d_deny.value:
                    continue
            changes += 1
            try:
                await channel_obj.set_permissions(target, overwrite=ow, reason="NX-DisBuild • permissions")
                await asyncio.sleep(0.12)
            except discord.Forbidden:
                self._warn(f"Permissions non appliquées sur « {label} » : droits insuffisants du bot.")
                break
            except discord.HTTPException as exc:
                self._warn(f"Permissions non appliquées sur « {label} » : {exc}")
                break
        return changes

    # -------------------------------------------------------------- préparation
    async def _prepare(self) -> None:
        self.existing_roles = await self.guild.fetch_roles()
        channels = await self.guild.fetch_channels()
        for ch in channels:
            if isinstance(ch, discord.CategoryChannel):
                self.existing_cats.append(ch)
            elif isinstance(ch, discord.TextChannel):
                self.existing_text.append(ch)
            elif isinstance(ch, discord.VoiceChannel):
                self.existing_voice.append(ch)

    # ------------------------------------------------------- paramètres serveur
    async def _deploy_guild_settings(self) -> None:
        srv = self.plan.get("server", {})
        name = (srv.get("name") or "").strip()
        if self.options.rename_server and name and name != self.guild.name:
            if self.options.dry_run:
                self.emit("plan", f"Renommer le serveur « {self.guild.name} » en « {name} »")
                self.report["guild_renamed"] = True
            else:
                try:
                    await self.guild.edit(name=name, reason="NX-DisBuild")
                    self.report["guild_renamed"] = True
                    self.emit("ok", f"Serveur renommé : « {name} »")
                except discord.Forbidden:
                    self._warn("Renommage du serveur refusé : permission « Gérer le serveur » manquante.")
                except discord.HTTPException as exc:
                    self._warn(f"Renommage du serveur impossible : {exc}")
            await asyncio.sleep(0.2)

        icon_file = srv.get("icon_file")
        icon_path = self.icon_path or icon_file
        if self.options.update_icon and icon_path:
            data = prepare_icon_bytes(icon_path)
            if data:
                if self.options.dry_run:
                    self.report["icon_updated"] = True
                    self.emit("plan", "Mettre à jour l'icône du serveur")
                else:
                    try:
                        await self.guild.edit(icon=data, reason="NX-DisBuild • icône")
                        self.report["icon_updated"] = True
                        self.emit("ok", "Icône du serveur mise à jour.")
                    except discord.Forbidden:
                        self._warn("Icône non appliquée : permission « Gérer le serveur » manquante.")
                    except discord.HTTPException as exc:
                        self._warn(f"Icône non appliquée : {exc}")
                await asyncio.sleep(0.2)
            elif icon_file:
                self._warn("Icône du plan introuvable sur le disque : application ignorée.")

    # -------------------------------------------------------------------- rôles
    async def _deploy_roles(self) -> None:
        roles = ordered_roles(self.plan)
        everyone_plan = next((r for r in roles if r.get("everyone")), None)
        default_role = self.guild.default_role
        if everyone_plan is not None:
            self.role_map["everyone"] = default_role
            target = role_permissions(everyone_plan)
            if default_role.permissions.value == target.value:
                self.report["roles"]["unchanged"].append("@everyone")
            elif self.options.dry_run:
                self.report["roles"]["updated"].append("@everyone")
                self.emit("plan", "Mettre à jour les permissions de @everyone")
            else:
                try:
                    await default_role.edit(permissions=target, reason="NX-DisBuild • @everyone")
                    self.report["roles"]["updated"].append("@everyone")
                    self.emit("ok", "Permissions de @everyone mises à jour.")
                    await asyncio.sleep(0.3)
                except discord.HTTPException as exc:
                    self._warn(f"Permissions de @everyone non modifiées : {exc}")

        existing_by_name: dict[str, discord.Role] = {}
        for r in self.existing_roles:
            if r.name != "@everyone" and not r.managed and not r.is_default():
                existing_by_name.setdefault(r.name.strip().lower(), r)

        plan_roles = [r for r in roles if not r.get("everyone")]
        for role in plan_roles:
            self._check_cancel()
            name = role["name"].strip()
            perms = role_permissions(role)
            color = discord.Colour(hex_to_int(role.get("color"), 0))
            hoist = bool(role.get("hoist"))
            mentionable = bool(role.get("mentionable"))
            existing = existing_by_name.pop(name.lower(), None) if self.options.update_existing else None
            if existing is not None:
                self.role_map[role["key"]] = existing
                self.report["roles_map"][role["key"]] = str(existing.id)
                diffs: list[str] = []
                if existing.permissions.value != perms.value:
                    diffs.append("permissions")
                if existing.colour.value != color.value:
                    diffs.append("couleur")
                if existing.hoist != hoist:
                    diffs.append("affichage séparé")
                if existing.mentionable != mentionable:
                    diffs.append("mentionnable")
                if not diffs:
                    self.report["roles"]["unchanged"].append(name)
                    continue
                if self.options.dry_run:
                    self.report["roles"]["updated"].append(name)
                    self.emit("plan", f"Modifier le rôle « {name} » ({', '.join(diffs)})")
                    continue
                try:
                    await existing.edit(name=name, permissions=perms, colour=color, hoist=hoist, mentionable=mentionable,
                                        reason="NX-DisBuild • rôle")
                    self.report["roles"]["updated"].append(name)
                    self.emit("ok", f"Rôle mis à jour : {name}")
                    await asyncio.sleep(0.35)
                except discord.Forbidden:
                    self._warn(f"Le rôle « {name} » n'a pas pu être modifié (rôle au-dessus de celui du bot ou permission « Gérer les rôles » manquante).")
                except discord.HTTPException as exc:
                    self._error(f"Échec de modification du rôle « {name} » : {exc}")
            else:
                if self.options.dry_run:
                    self.report["roles"]["created"].append(name)
                    self.emit("plan", f"Créer le rôle « {name} »")
                    continue
                try:
                    created = await self.guild.create_role(name=name, permissions=perms, colour=color, hoist=hoist,
                                                           mentionable=mentionable, reason="NX-DisBuild • rôle")
                    self.role_map[role["key"]] = created
                    self.report["roles_map"][role["key"]] = str(created.id)
                    self.report["roles"]["created"].append(name)
                    self.emit("ok", f"Rôle créé : {name}")
                    await asyncio.sleep(0.45)
                except discord.Forbidden:
                    self._warn(f"Création du rôle « {name} » refusée : permission « Gérer les rôles » ou position du bot insuffisante.")
                except discord.HTTPException as exc:
                    self._error(f"Échec de création du rôle « {name} » : {exc}")

    # -------------------------------------------------------- catégories & salons
    def _find_existing_channel(self, parent: Any, ctype: str, name: str) -> Any:
        if parent is None:
            return None
        pool = self.existing_text if ctype == "text" else self.existing_voice
        for ch in pool:
            if ch.parent_id == parent.id and ch.name.strip().lower() == name.strip().lower():
                return ch
        return None

    async def _deploy_channels(self) -> None:
        cats_sorted = sorted(self.plan.get("categories", []), key=lambda c: c.get("position", 0))
        existing_cat_by_name = {c.name.strip().lower(): c for c in self.existing_cats}
        bitrate_limit = int(getattr(self.guild, "bitrate_limit", 96000) or 96000)
        for cat_plan in cats_sorted:
            self._check_cancel()
            cname = (cat_plan.get("name") or "CATÉGORIE").strip()[:100]
            desired_cat_ow = self._resolve_overwrites(cat_plan.get("overwrites"), cname)
            d_cat = existing_cat_by_name.pop(cname.lower(), None) if self.options.update_existing else None
            if d_cat is not None:
                self.categories_by_key[cat_plan["key"]] = d_cat
                cat_changed = False
                for target, ow in desired_cat_ow.items():
                    cur = d_cat.overwrites.get(target)
                    a, d = ow.pair()
                    if cur is None or cur.pair()[0].value != a.value or cur.pair()[1].value != d.value:
                        cat_changed = True
                        break
                if self.options.dry_run:
                    self.report["categories"]["updated" if cat_changed else "unchanged"].append(cname)
                    if cat_changed:
                        self.emit("plan", f"Mettre à jour la catégorie « {cname} »")
                else:
                    if cat_changed:
                        await self._apply_overwrites(d_cat, desired_cat_ow, f"catégorie {cname}")
                        self.emit("ok", f"Catégorie mise à jour : {cname}")
                    self.report["categories"]["updated" if cat_changed else "unchanged"].append(cname)
            else:
                if self.options.dry_run:
                    self.report["categories"]["created"].append(cname)
                    self.emit("plan", f"Créer la catégorie « {cname} »")
                    d_cat = None
                else:
                    try:
                        d_cat = await self.guild.create_category(name=cname, overwrites=desired_cat_ow, reason="NX-DisBuild • catégorie")
                        self.report["categories"]["created"].append(cname)
                        self.emit("ok", f"Catégorie créée : {cname}")
                        await asyncio.sleep(0.3)
                    except discord.Forbidden:
                        self._error(f"Création de la catégorie « {cname} » refusée (permission « Gérer les salons » manquante).")
                        continue
                    except discord.HTTPException as exc:
                        self._error(f"Échec de création de la catégorie « {cname} » : {exc}")
                        continue
                self.categories_by_key[cat_plan["key"]] = d_cat

            for ch_plan in cat_plan.get("channels", []):
                self._check_cancel()
                ctype = ch_plan.get("type", "text")
                ch_key = ch_plan["key"]
                if ctype == "voice":
                    ch_name = sanitize_voice_channel_name(ch_plan.get("name"))
                    display = ch_name
                else:
                    ch_name = sanitize_text_channel_name(ch_plan.get("name"))
                    display = f"#{ch_name}"
                desired_ow = self._resolve_overwrites(ch_plan.get("overwrites"), display)
                existing_ch = self._find_existing_channel(d_cat, ctype, ch_name)
                if existing_ch is not None:
                    self.channel_objs[ch_key] = existing_ch
                    self.report["channels_map"][ch_key] = str(existing_ch.id)
                    apply_ow = True
                    if ctype == "text":
                        topic = (ch_plan.get("topic") or "")[:1024]
                        slowmode = int(ch_plan.get("slowmode") or 0)
                        nsfw = bool(ch_plan.get("nsfw"))
                        changed = existing_ch.topic != topic or existing_ch.slowmode_delay != slowmode or existing_ch.nsfw != nsfw
                        edit_kwargs: dict[str, Any] = {"topic": topic, "slowmode_delay": slowmode, "nsfw": nsfw}
                    else:
                        user_limit = int(ch_plan.get("user_limit") or 0)
                        bitrate = min(int(ch_plan.get("bitrate") or 64) * 1000, bitrate_limit)
                        changed = existing_ch.user_limit != user_limit or existing_ch.bitrate != bitrate
                        edit_kwargs = {"user_limit": user_limit, "bitrate": bitrate}
                    if self.options.dry_run:
                        for target, ow in desired_ow.items():
                            cur = existing_ch.overwrites.get(target)
                            a, d = ow.pair()
                            if cur is None or cur.pair()[0].value != a.value or cur.pair()[1].value != d.value:
                                changed = True
                                break
                        self.report["channels"]["updated" if changed else "unchanged"].append(display)
                        if changed:
                            self.emit("plan", f"Mettre à jour le salon {display}")
                        continue
                    try:
                        if changed:
                            await existing_ch.edit(**edit_kwargs, reason="NX-DisBuild • salon")
                            self.emit("ok", f"Salon mis à jour : {display}")
                            await asyncio.sleep(0.25)
                        if apply_ow:
                            ow_changes = await self._apply_overwrites(existing_ch, desired_ow, display)
                            if ow_changes:
                                changed = True
                        self.report["channels"]["updated" if changed else "unchanged"].append(display)
                    except discord.Forbidden:
                        self._warn(f"Le salon {display} n'a pas pu être modifié (permissions insuffisantes).")
                    except discord.HTTPException as exc:
                        self._warn(f"Le salon {display} n'a pas pu être modifié : {exc}")
                    continue

                # Création
                if self.options.dry_run:
                    self.report["channels"]["created"].append(display)
                    self.channel_objs[ch_key] = None
                    self.emit("plan", f"Créer le salon {display}")
                    continue
                if d_cat is None:
                    self._error(f"Salon {display} non créé : sa catégorie est indisponible.")
                    continue
                try:
                    if ctype == "text":
                        ch_obj = await d_cat.create_text_channel(
                            name=ch_name, topic=(ch_plan.get("topic") or None), slowmode_delay=int(ch_plan.get("slowmode") or 0),
                            nsfw=bool(ch_plan.get("nsfw")), overwrites=desired_ow, reason="NX-DisBuild • salon",
                        )
                    else:
                        bitrate = min(int(ch_plan.get("bitrate") or 64) * 1000, bitrate_limit)
                        ch_obj = await d_cat.create_voice_channel(
                            name=ch_name, user_limit=int(ch_plan.get("user_limit") or 0) or None, bitrate=bitrate,
                            overwrites=desired_ow, reason="NX-DisBuild • salon",
                        )
                    self.channel_objs[ch_key] = ch_obj
                    self.report["channels_map"][ch_key] = str(ch_obj.id)
                    self.report["channels"]["created"].append(display)
                    self.emit("ok", f"Salon créé : {display}")
                    await asyncio.sleep(0.35)
                except discord.Forbidden:
                    self._error(f"Création du salon {display} refusée (permission « Gérer les salons » manquante).")
                except discord.HTTPException as exc:
                    self._error(f"Échec de création du salon {display} : {exc}")

    # ------------------------------------------------------------------ positions
    async def _deploy_positions(self) -> None:
        if self.options.dry_run:
            return
        self._check_cancel()
        # Catégories
        cats_sorted = sorted(self.plan.get("categories", []), key=lambda c: c.get("position", 0))
        for ci, cat_plan in enumerate(cats_sorted):
            d_cat = self.categories_by_key.get(cat_plan["key"])
            if d_cat is not None and d_cat.position != ci:
                try:
                    await d_cat.edit(position=ci, reason="NX-DisBuild • ordre des catégories")
                    await asyncio.sleep(0.2)
                except discord.HTTPException:
                    pass
        # Salons dans chaque catégorie
        for cat_plan in cats_sorted:
            for chi, ch_plan in enumerate(cat_plan.get("channels", [])):
                ch_obj = self.channel_objs.get(ch_plan["key"])
                if ch_obj is not None and ch_obj.position != chi:
                    try:
                        await ch_obj.edit(position=chi, reason="NX-DisBuild • ordre des salons")
                        await asyncio.sleep(0.2)
                    except discord.HTTPException:
                        pass
        # Rôles (du plus bas au plus haut)
        top_pos = self.me.top_role.position if self.me.top_role else 0
        max_pos = max(0, top_pos - 1)
        plan_roles = [r for r in ordered_roles(self.plan) if not r.get("everyone")]
        for idx, role in enumerate(plan_roles):
            d_role = self.role_map.get(role["key"])
            if d_role is None:
                continue
            target_pos = idx + 1
            if target_pos > max_pos:
                if not self._pos_warned:
                    self._pos_warned = True
                    self._warn("Hiérarchie : le rôle du bot est trop bas pour placer tous les rôles à leur position prévue. Placez le rôle du bot plus haut dans la hiérarchie.")
                continue
            if d_role.position != target_pos:
                try:
                    await d_role.edit(position=target_pos, reason="NX-DisBuild • hiérarchie")
                    await asyncio.sleep(0.3)
                except discord.Forbidden:
                    if not self._pos_warned:
                        self._pos_warned = True
                        self._warn("Hiérarchie : certains rôles n'ont pas pu être déplacés (position au-dessus du rôle du bot).")
                except discord.HTTPException:
                    pass

    # ------------------------------------------------------------------ messages
    async def _deploy_messages(self) -> None:
        if not self.options.post_messages:
            return
        server_name = self.plan.get("server", {}).get("name", "Serveur")
        tickets = {t["key"]: t for t in self.plan.get("ticket_systems", [])}
        cats_sorted = sorted(self.plan.get("categories", []), key=lambda c: c.get("position", 0))
        for cat_plan in cats_sorted:
            for ch_plan in cat_plan.get("channels", []):
                if ch_plan.get("type", "text") != "text":
                    continue
                content = ch_plan.get("content") or {}
                kind = content.get("kind", "none")
                if kind == "none":
                    continue
                self._check_cancel()
                ch_key = ch_plan["key"]
                ch_obj = self.channel_objs.get(ch_key)
                display = f"#{sanitize_text_channel_name(ch_plan.get('name'))}"
                if ch_obj is None and not self.options.dry_run:
                    self._warn(f"Message non publié : le salon {display} est indisponible.")
                    continue
                ticket_key: str | None = None
                view = None
                extras: list[dict[str, Any]] = []
                if kind == "ticket_panel":
                    ts = tickets.get(content.get("ticket_key"))
                    if ts is None:
                        self._warn(f"Panneau de tickets ignoré dans {display} : système introuvable.")
                        continue
                    payload = ticket_panel_message(ts, server_name)
                    h = content_hash(payload)
                    send_kwargs: dict[str, Any] = {"embed": discord.Embed.from_dict(payload["embeds"][0]), "view": build_panel_view(ts)}
                    label = f"panneau de tickets « {ts.get('name', '')} »"
                    ticket_key = ts["key"]
                else:
                    payloads = content_to_messages(content, server_name)
                    if not payloads:
                        continue
                    main = payloads[0]
                    extras = payloads[1:]
                    h = content_hash(payloads)
                    send_kwargs = {"content": main.get("content"), "embeds": [discord.Embed.from_dict(e) for e in main.get("embeds", [])]}
                    label = f"message « {content.get('title') or kind} »"

                rec = None
                if ch_obj is not None:
                    rec = self.existing_messages.get((str(ch_obj.id), ch_key)) or self.existing_messages.get((ch_obj.id, ch_key))
                existing_id = (rec or {}).get("message_id")
                base_msg = {"channel_id": str(ch_obj.id) if ch_obj is not None else None, "channel_key": ch_key, "ticket_key": ticket_key}

                if existing_id and rec.get("content_hash") == h:
                    if self.options.dry_run:
                        self.report["messages"].append({**base_msg, "message_id": str(existing_id), "content_hash": h, "action": "unchanged"})
                        continue
                    if ch_obj is not None:
                        try:
                            await ch_obj.fetch_message(int(existing_id))
                            self.report["messages"].append({**base_msg, "message_id": str(existing_id), "content_hash": h, "action": "unchanged"})
                            continue
                        except discord.NotFound:
                            pass  # message supprimé manuellement → republication
                        except discord.HTTPException:
                            pass

                if existing_id and ch_obj is not None and not self.options.dry_run:
                    try:
                        old = await ch_obj.fetch_message(int(existing_id))
                        await old.edit(**send_kwargs, reason="NX-DisBuild • message")
                        self.report["messages"].append({**base_msg, "message_id": str(old.id), "content_hash": h, "action": "updated"})
                        self.emit("ok", f"Message mis à jour dans {display} : {label}")
                        await asyncio.sleep(0.25)
                        continue
                    except discord.NotFound:
                        pass
                    except discord.Forbidden:
                        self._warn(f"Mise à jour impossible dans {display} : permissions insuffisantes.")
                        continue
                    except discord.HTTPException:
                        pass

                if self.options.dry_run:
                    action = "updated" if existing_id else "created"
                    self.report["messages"].append({**base_msg, "message_id": None, "content_hash": h, "action": action})
                    self.emit("plan", ("Mettre à jour" if existing_id else "Publier") + f" {label} dans {display}")
                    continue
                try:
                    msg = await ch_obj.send(**send_kwargs)
                    for extra in extras:
                        await ch_obj.send(content=extra.get("content"), embeds=[discord.Embed.from_dict(e) for e in extra.get("embeds", [])])
                        await asyncio.sleep(0.2)
                    self.report["messages"].append({**base_msg, "message_id": str(msg.id), "content_hash": h, "action": "created"})
                    self.emit("ok", f"Publié dans {display} : {label}")
                    await asyncio.sleep(0.3)
                except discord.Forbidden:
                    self._warn(f"Publication refusée dans {display} (permission « Envoyer des messages » manquante).")
                except discord.HTTPException as exc:
                    self._warn(f"Publication impossible dans {display} : {exc}")

    # ---------------------------------------------------------------------- run
    async def run(self) -> dict[str, Any]:
        await self._prepare()
        await self._deploy_guild_settings()
        await self._deploy_roles()
        await self._deploy_channels()
        await self._deploy_positions()
        await self._deploy_messages()
        self.report["roles_map"].setdefault("everyone", str(self.guild.default_role.id))
        return self.report


async def _deploy_async(token: str, guild_id: str, plan: dict[str, Any], options: DeployOptions,
                        emit: Callable[[str, str], None], is_cancelled: Callable[[], bool] | None,
                        existing_messages: dict[Any, dict[str, Any]] | None, icon_path: str | Path | None) -> dict[str, Any]:
    errors, _warnings = validate_plan(plan)
    if errors:
        raise DiscordError("Le plan contient des erreurs bloquantes : " + " ; ".join(errors[:5]))

    async def action(client: discord.Client) -> dict[str, Any]:
        guild = await client.fetch_guild(int(guild_id))
        me = await guild.fetch_member(client.user.id)
        gp = me.guild_permissions
        missing: list[str] = []
        if not gp.administrator and not options.dry_run:
            for k, label in DEPLOY_REQUIRED_PERMS.items():
                if not getattr(gp, k, False):
                    missing.append(label)
            if (options.rename_server or options.update_icon) and not getattr(gp, "manage_guild", False):
                missing.append("Gérer le serveur")
        if missing:
            raise DiscordError(
                "Le bot n'a pas les permissions nécessaires sur ce serveur : " + ", ".join(missing) +
                ". Réinvitez-le avec les permissions requises (ou la permission Administrateur)."
            )
        emit("info", f"Connecté au serveur « {guild.name} » avec le bot {client.user}.")
        if options.dry_run:
            emit("warn", "Mode simulation : aucune modification ne sera envoyée à Discord.")
        deployer = _Deployer(client, guild, me, plan, options, emit, is_cancelled, existing_messages, icon_path)
        try:
            return await deployer.run()
        except DeployCancelled:
            deployer.report["cancelled"] = True
            emit("warn", "Déploiement annulé par l'utilisateur. Les éléments déjà créés sont conservés.")
            deployer.report["roles_map"].setdefault("everyone", str(guild.default_role.id))
            return deployer.report

    return await _with_client(token, action)


def deploy_plan(token: str, guild_id: str, plan: dict[str, Any], options: DeployOptions | None = None, *,
                progress: Callable[[str, str], None] | None = None, is_cancelled: Callable[[], bool] | None = None,
                existing_messages: dict[Any, dict[str, Any]] | None = None, icon_path: str | Path | None = None) -> dict[str, Any]:
    """Déploie un plan (fonction synchrone, à appeler depuis un thread de travail)."""
    opts = options or DeployOptions()

    def emit(level: str, message: str) -> None:
        if progress:
            try:
                progress(level, message)
            except Exception:
                pass

    try:
        return run_coro(_deploy_async(token, guild_id, plan, opts, emit, is_cancelled, existing_messages, icon_path))
    except DeployCancelled:
        raise
    except DiscordError:
        raise
    except Exception as exc:
        raise translate_error(exc) from exc
