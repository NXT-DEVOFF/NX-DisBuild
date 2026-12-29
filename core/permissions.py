"""Catalogue des permissions Discord, calcul des permissions effectives et détection des conflits."""
from __future__ import annotations

from typing import Any, Iterable

# ---------------------------------------------------------------------------
# Catalogue des permissions (clés = noms officiels de l'API Discord / discord.py)
# Chaque entrée : key, label (français), desc (français), group, danger (niveau 0-2)
# ---------------------------------------------------------------------------
_RAW_PERMISSIONS: list[dict[str, Any]] = [
    # Général
    {"key": "view_channel", "label": "Voir les salons", "desc": "Permet de voir les salons et catégories.", "group": "Général", "danger": 0},
    {"key": "manage_channels", "label": "Gérer les salons", "desc": "Créer, modifier et supprimer les salons.", "group": "Général", "danger": 1},
    {"key": "manage_roles", "label": "Gérer les rôles", "desc": "Créer, modifier et supprimer les rôles inférieurs au sien.", "group": "Général", "danger": 2},
    {"key": "manage_guild", "label": "Gérer le serveur", "desc": "Modifier le nom, l'icône et les paramètres du serveur.", "group": "Général", "danger": 1},
    {"key": "view_audit_log", "label": "Voir les journaux d'audit", "desc": "Consulter l'historique des actions du serveur.", "group": "Général", "danger": 1},
    {"key": "view_guild_insights", "label": "Voir les statistiques", "desc": "Consulter les statistiques d'activité du serveur.", "group": "Général", "danger": 0},
    {"key": "manage_webhooks", "label": "Gérer les webhooks", "desc": "Créer, modifier et supprimer les webhooks.", "group": "Général", "danger": 1},
    {"key": "manage_events", "label": "Gérer les événements", "desc": "Créer et modifier les événements du serveur.", "group": "Général", "danger": 1},
    {"key": "manage_threads", "label": "Gérer les fils", "desc": "Supprimer et archiver les fils de discussion.", "group": "Général", "danger": 1},
    {"key": "create_instant_invite", "label": "Créer une invitation", "desc": "Inviter d'autres membres sur le serveur.", "group": "Général", "danger": 0},
    {"key": "change_nickname", "label": "Changer son pseudo", "desc": "Modifier son propre pseudonyme.", "group": "Général", "danger": 0},
    {"key": "manage_nicknames", "label": "Gérer les pseudos", "desc": "Modifier le pseudonyme des autres membres.", "group": "Général", "danger": 1},
    {"key": "manage_emojis_and_stickers", "label": "Gérer les emojis", "desc": "Créer et supprimer les emojis et autocollants.", "group": "Général", "danger": 0},
    # Membres & modération
    {"key": "kick_members", "label": "Expulser des membres", "desc": "Retirer un membre du serveur.", "group": "Membres & modération", "danger": 2},
    {"key": "ban_members", "label": "Bannir des membres", "desc": "Bannir définitivement un membre du serveur.", "group": "Membres & modération", "danger": 2},
    {"key": "moderate_members", "label": "Exclure temporairement", "desc": "Mettre un membre en sourdine (timeout) pour une durée limitée.", "group": "Membres & modération", "danger": 1},
    {"key": "administrator", "label": "Administrateur", "desc": "Accorde toutes les permissions et contourne tous les refus de salons.", "group": "Membres & modération", "danger": 3},
    # Texte
    {"key": "send_messages", "label": "Envoyer des messages", "desc": "Écrire dans les salons textuels.", "group": "Salons textuels", "danger": 0},
    {"key": "send_messages_in_threads", "label": "Écrire dans les fils", "desc": "Envoyer des messages dans les fils de discussion.", "group": "Salons textuels", "danger": 0},
    {"key": "create_public_threads", "label": "Créer des fils publics", "desc": "Ouvrir des fils visibles par tous.", "group": "Salons textuels", "danger": 0},
    {"key": "create_private_threads", "label": "Créer des fils privés", "desc": "Ouvrir des fils réservés aux membres invités.", "group": "Salons textuels", "danger": 0},
    {"key": "embed_links", "label": "Intégrer des liens", "desc": "Afficher les aperçus des liens (embeds).", "group": "Salons textuels", "danger": 0},
    {"key": "attach_files", "label": "Joindre des fichiers", "desc": "Envoyer des images et des fichiers.", "group": "Salons textuels", "danger": 0},
    {"key": "add_reactions", "label": "Ajouter des réactions", "desc": "Réagir aux messages avec des emojis.", "group": "Salons textuels", "danger": 0},
    {"key": "use_external_emojis", "label": "Emojis externes", "desc": "Utiliser les emojis d'autres serveurs.", "group": "Salons textuels", "danger": 0},
    {"key": "mention_everyone", "label": "Mentionner @everyone", "desc": "Notifier tous les membres du serveur.", "group": "Salons textuels", "danger": 1},
    {"key": "manage_messages", "label": "Gérer les messages", "desc": "Supprimer les messages des autres et épingler.", "group": "Salons textuels", "danger": 1},
    {"key": "read_message_history", "label": "Voir l'historique", "desc": "Lire les messages précédents d'un salon.", "group": "Salons textuels", "danger": 0},
    {"key": "send_tts_messages", "label": "Messages TTS", "desc": "Envoyer des messages texte-parole.", "group": "Salons textuels", "danger": 0},
    {"key": "send_polls", "label": "Créer des sondages", "desc": "Créer des sondages dans les salons.", "group": "Salons textuels", "danger": 0},
    {"key": "pin_messages", "label": "Épingler des messages", "desc": "Épingler et désépingler des messages dans un salon.", "group": "Salons textuels", "danger": 0},
    {"key": "bypass_slowmode", "label": "Ignorer le mode lent", "desc": "Contourner la limitation de débit (mode lent) des salons.", "group": "Salons textuels", "danger": 1},
    # Vocaux
    {"key": "connect", "label": "Se connecter", "desc": "Rejoindre les salons vocaux.", "group": "Salons vocaux", "danger": 0},
    {"key": "speak", "label": "Parler", "desc": "S'exprimer dans les salons vocaux.", "group": "Salons vocaux", "danger": 0},
    {"key": "stream", "label": "Vidéo / partage", "desc": "Partager son écran ou diffuser de la vidéo.", "group": "Salons vocaux", "danger": 0},
    {"key": "use_voice_activation", "label": "Détection de voix", "desc": "Utiliser la détection automatique de voix.", "group": "Salons vocaux", "danger": 0},
    {"key": "priority_speaker", "label": "Voix prioritaire", "desc": "Baisser le volume des autres lorsqu'on parle.", "group": "Salons vocaux", "danger": 0},
    {"key": "mute_members", "label": "Rendre muet", "desc": "Couper le micro des autres membres en vocal.", "group": "Salons vocaux", "danger": 1},
    {"key": "deafen_members", "label": "Rendre sourd", "desc": "Couper l'audio des autres membres en vocal.", "group": "Salons vocaux", "danger": 1},
    {"key": "move_members", "label": "Déplacer des membres", "desc": "Déplacer un membre d'un salon vocal à un autre.", "group": "Salons vocaux", "danger": 1},
    {"key": "request_to_speak", "label": "Demander la parole", "desc": "Demander à parler dans un salon Conférence.", "group": "Salons vocaux", "danger": 0},
    {"key": "use_soundboard", "label": "Utiliser la soundboard", "desc": "Jouer des sons de la soundboard du serveur.", "group": "Salons vocaux", "danger": 0},
    # Applications
    {"key": "use_application_commands", "label": "Commandes d'application", "desc": "Utiliser les commandes slash des bots.", "group": "Applications", "danger": 0},
    {"key": "use_external_apps", "label": "Applications externes", "desc": "Utiliser les applications installées par l'utilisateur.", "group": "Applications", "danger": 0},
]

PERMISSIONS: list[dict[str, Any]] = _RAW_PERMISSIONS
PERMISSION_BY_KEY: dict[str, dict[str, Any]] = {p["key"]: p for p in PERMISSIONS}
PERM_KEYS: list[str] = [p["key"] for p in PERMISSIONS]
PERM_KEYS_SET: set[str] = set(PERM_KEYS)
PERM_GROUPS: list[str] = []
for _p in PERMISSIONS:
    if _p["group"] not in PERM_GROUPS:
        PERM_GROUPS.append(_p["group"])


def perm_label(key: str) -> str:
    p = PERMISSION_BY_KEY.get(key)
    return p["label"] if p else key


def permissions_in_group(group: str) -> list[dict[str, Any]]:
    return [p for p in PERMISSIONS if p["group"] == group]


# ---------------------------------------------------------------------------
# Jeux de permissions prédéfinis
# ---------------------------------------------------------------------------
MEMBER_PERMS: list[str] = [
    "view_channel", "send_messages", "send_messages_in_threads", "embed_links", "attach_files",
    "add_reactions", "use_external_emojis", "read_message_history", "connect", "speak", "stream",
    "use_voice_activation", "change_nickname", "create_instant_invite", "use_application_commands", "send_polls",
]
MODERATOR_PERMS: list[str] = MEMBER_PERMS + [
    "manage_messages", "manage_threads", "kick_members", "moderate_members", "view_audit_log",
    "manage_nicknames", "mention_everyone", "mute_members", "deafen_members", "move_members",
    "create_public_threads", "manage_events", "pin_messages", "bypass_slowmode",
]
ADMIN_PERMS: list[str] = MODERATOR_PERMS + [
    "manage_channels", "manage_roles", "manage_guild", "manage_webhooks", "manage_emojis_and_stickers",
    "ban_members", "view_guild_insights", "manage_threads", "create_private_threads",
]
PRESETS: dict[str, list[str]] = {
    "Aucune": [],
    "Membre standard": MEMBER_PERMS,
    "Modérateur": MODERATOR_PERMS,
    "Administrateur (rôle complet)": ADMIN_PERMS,
    "Administrateur (permission Administrateur)": ["administrator"],
}


def clean_perm_list(values: Any) -> list[str]:
    """Filtre et déduplique une liste de clés de permissions (accepte liste, dict ou texte)."""
    if values is None:
        return []
    if isinstance(values, str):
        values = [v.strip() for v in values.replace(";", ",").split(",")]
    if isinstance(values, dict):
        values = [k for k, v in values.items() if v]
    out: list[str] = []
    for v in values:
        if not isinstance(v, str):
            continue
        key = v.strip().lower()
        if key in PERM_KEYS_SET and key not in out:
            out.append(key)
    return out


def clean_perm_dict(values: Any) -> dict[str, bool]:
    """Convertit une liste/dict en dictionnaire {clé: True} (permissions actives uniquement)."""
    return {k: True for k in clean_perm_list(values)}


# ---------------------------------------------------------------------------
# Accès aux overwrites (surcharges de permissions par salon / catégorie)
# ---------------------------------------------------------------------------
EVERYONE = "@everyone"


def normalize_target(target: Any) -> str:
    """Normalise une cible d'overwrite : '@everyone' ou 'role:<clé>'."""
    if not target:
        return EVERYONE
    t = str(target).strip()
    low = t.lower()
    if low in ("@everyone", "everyone", "role:everyone", "@everyone role", "default_role"):
        return EVERYONE
    if low.startswith("role:"):
        return "role:" + t[5:].strip()
    if low.startswith("<@&") and low.endswith(">"):
        return "role:" + t[3:-1].strip()
    return "role:" + t


def target_role_key(target: str) -> str | None:
    """Clé du rôle visé ('everyone' pour @everyone, None si invalide)."""
    if target == EVERYONE:
        return "everyone"
    if target.startswith("role:"):
        return target[5:] or None
    return None


def get_overwrite(container: dict, target: str) -> dict | None:
    for ow in container.get("overwrites", []) or []:
        if ow.get("target") == target:
            return ow
    return None


def set_overwrite(container: dict, target: str, allow: Iterable[str], deny: Iterable[str]) -> None:
    """Définit (ou supprime si vide) la surcharge d'une cible dans un salon ou une catégorie."""
    allow_l = [p for p in clean_perm_list(list(allow))]
    deny_l = [p for p in clean_perm_list(list(deny)) if p not in allow_l]
    ows = container.setdefault("overwrites", [])
    for i, ow in enumerate(ows):
        if ow.get("target") == target:
            if not allow_l and not deny_l:
                ows.pop(i)
            else:
                ows[i] = {"target": target, "allow": allow_l, "deny": deny_l}
            return
    if allow_l or deny_l:
        ows.append({"target": target, "allow": allow_l, "deny": deny_l})


def remove_overwrite(container: dict, target: str) -> None:
    container["overwrites"] = [ow for ow in container.get("overwrites", []) if ow.get("target") != target]


# ---------------------------------------------------------------------------
# Calcul des permissions effectives
# ---------------------------------------------------------------------------
def _apply_overwrite(base: set[str], allow: Iterable[str], deny: Iterable[str]) -> set[str]:
    result = set(base)
    for p in deny:
        result.discard(p)
    for p in allow:
        result.add(p)
    return result


def _everyone_perms(plan: dict) -> set[str]:
    for r in plan.get("roles", []):
        if r.get("everyone"):
            return {k for k, v in (r.get("permissions") or {}).items() if v}
    return set()


def effective_permissions(plan: dict, role_key: str, category: dict | None = None, channel: dict | None = None) -> set[str]:
    """Calcule les permissions effectives d'un rôle dans un salon (héritage catégorie inclus)."""
    role = next((r for r in plan.get("roles", []) if r.get("key") == role_key), None)
    if role is None and role_key != "everyone":
        return set()
    base: set[str] = set(_everyone_perms(plan))
    target = EVERYONE if role_key == "everyone" or role is None else f"role:{role_key}"
    if role is not None and not role.get("everyone"):
        base |= {k for k, v in (role.get("permissions") or {}).items() if v}
    if "administrator" in base:
        return set(PERM_KEYS)
    for container in (category, channel):
        if not container:
            continue
        everyone_ow = get_overwrite(container, EVERYONE)
        if everyone_ow:
            base = _apply_overwrite(base, everyone_ow.get("allow", []), everyone_ow.get("deny", []))
        if target != EVERYONE:
            role_ow = get_overwrite(container, target)
            if role_ow:
                base = _apply_overwrite(base, role_ow.get("allow", []), role_ow.get("deny", []))
    return base


def access_info(plan: dict, role_key: str, category: dict | None, channel: dict | None = None) -> dict[str, Any]:
    """Statut d'accès d'un rôle à une catégorie ou à un salon.

    Retourne {status, label, has_overwrite, view, can_write, inherited_denied}.
    status ∈ {'denied', 'allowed', 'custom', 'inherited'}
    """
    container = channel if channel is not None else category
    target = EVERYONE if role_key == "everyone" else f"role:{role_key}"
    eff = effective_permissions(plan, role_key, category, channel)
    parent_eff = effective_permissions(plan, role_key, category, None) if channel is not None else None
    base_eff = effective_permissions(plan, role_key, None, None) if channel is None else parent_eff
    has_ow = bool(container and get_overwrite(container, target)) or bool(container and get_overwrite(container, EVERYONE) and role_key == "everyone")
    view = "view_channel" in eff
    can_write = ("send_messages" in eff)
    if not view:
        status, label = "denied", "Refusé"
    elif has_ow and base_eff is not None and (eff != base_eff or view != ("view_channel" in base_eff)):
        status, label = "custom", "Personnalisé"
    elif has_ow:
        status, label = "allowed", "Autorisé"
    else:
        status, label = "inherited", "Hérité"
    return {
        "status": status,
        "label": label,
        "has_overwrite": has_ow,
        "view": view,
        "can_write": can_write,
        "base_view": bool(base_eff is not None and "view_channel" in base_eff),
    }


def overwrite_summary(plan: dict, container: dict) -> list[dict[str, Any]]:
    """Résumé lisible des overwrites d'un conteneur (pour l'éditeur de salons)."""
    out = []
    roles_by_key = {r["key"]: r for r in plan.get("roles", [])}
    for ow in container.get("overwrites", []) or []:
        target = ow.get("target", "")
        if target == EVERYONE:
            name = "@everyone"
            color = "#99AAB5"
        else:
            rk = target[5:] if target.startswith("role:") else target
            r = roles_by_key.get(rk)
            name = r["name"] if r else f"Rôle inconnu ({rk})"
            color = r.get("color", "#99AAB5") if r else "#99AAB5"
        out.append({"target": target, "name": name, "color": color, "allow": list(ow.get("allow", [])), "deny": list(ow.get("deny", []))})
    return out


# ---------------------------------------------------------------------------
# Détection des conflits de permissions
# ---------------------------------------------------------------------------
def _conflict(severity: str, code: str, title: str, detail: str, role_key: str | None = None, fix: dict | None = None) -> dict[str, Any]:
    return {"severity": severity, "code": code, "title": title, "detail": detail, "role_key": role_key, "fix": fix}


def detect_conflicts(plan: dict) -> list[dict[str, Any]]:
    """Analyse le plan et retourne la liste des conflits et points d'attention."""
    conflicts: list[dict[str, Any]] = []
    roles = plan.get("roles", [])
    by_key = {r["key"]: r for r in roles}
    everyone = next((r for r in roles if r.get("everyone")), None)
    categories = plan.get("categories", [])

    # 1. @everyone administrateur
    if everyone and everyone.get("permissions", {}).get("administrator"):
        conflicts.append(_conflict(
            "danger", "everyone_admin", "@everyone possède la permission Administrateur",
            "Tous les membres du serveur disposent de tous les droits, y compris la suppression des salons et des rôles.",
            "everyone", {"type": "remove_perm", "role_key": "everyone", "perm": "administrator"},
        ))

    # 2. Rôles non-cadres avec Administrateur / permissions sensibles
    non_everyone = [r for r in roles if not r.get("everyone")]
    for r in non_everyone:
        perms = r.get("permissions", {})
        if perms.get("administrator"):
            conflicts.append(_conflict(
                "warning", "role_admin", f"Le rôle « {r['name']} » est administrateur",
                "La permission Administrateur contourne tous les refus de salons et donne un contrôle total du serveur.",
                r["key"], {"type": "remove_perm", "role_key": r["key"], "perm": "administrator"},
            ))
        # Administrateur avec refus explicites (inutiles)
        if perms.get("administrator"):
            for cat in categories:
                containers = [cat] + list(cat.get("channels", []))
                for c in containers:
                    ow = get_overwrite(c, f"role:{r['key']}")
                    if ow and ow.get("deny"):
                        conflicts.append(_conflict(
                            "info", "admin_deny", f"Refus ignorés pour « {r['name']} »",
                            f"Le rôle est administrateur : les refus définis sur « {c['name']} » n'ont aucun effet.",
                            r["key"], {"type": "remove_overwrite", "container_key": c["key"], "target": f"role:{r['key']}", "perm": None},
                        ))
                        break
        # Gérer les messages sans voir l'historique
        if perms.get("manage_messages") and not perms.get("read_message_history") and not perms.get("administrator"):
            conflicts.append(_conflict(
                "warning", "manage_without_history", f"« {r['name']} » gère les messages sans voir l'historique",
                "Ce rôle peut supprimer des messages mais ne peut pas les lire. Ajoutez « Voir l'historique ».",
                r["key"], {"type": "add_perm", "role_key": r["key"], "perm": "read_message_history"},
            ))
    # 3. Incohérences globales rôle / salons
    for cat in categories:
        for r in roles:
            rk = r["key"]
            base = effective_permissions(plan, rk, None, None)
            if "send_messages" in r.get("permissions", {}) and "view_channel" not in r.get("permissions", {}) and not r.get("everyone"):
                conflicts.append(_conflict(
                    "warning", "send_without_view", f"« {r['name']} » peut écrire mais pas voir les salons",
                    "Donnez « Voir les salons » à ce rôle, ou retirez « Envoyer des messages ».",
                    rk, {"type": "add_perm", "role_key": rk, "perm": "view_channel"},
                ))
            if "connect" in r.get("permissions", {}) and "view_channel" not in r.get("permissions", {}) and not r.get("everyone"):
                conflicts.append(_conflict(
                    "warning", "connect_without_view", f"« {r['name']} » peut se connecter en vocal sans voir les salons",
                    "Le rôle a « Se connecter » mais pas « Voir les salons ».",
                    rk, {"type": "add_perm", "role_key": rk, "perm": "view_channel"},
                ))
        # Salons orphelins (personne ne peut les voir)
        containers = [cat] + list(cat.get("channels", []))
        for c in containers:
            viewers = [r["key"] for r in roles if "view_channel" in effective_permissions(plan, r["key"], cat, None if c is cat else c)]
            if not viewers:
                ch_type = "catégorie" if c is cat else ("salon vocal" if c.get("type") == "voice" else "salon")
                conflicts.append(_conflict(
                    "warning", "orphan", f"Le {ch_type} « {c['name']} » est invisible pour tous",
                    "Aucun rôle ne peut voir cet élément. Autorisez « Voir les salons » à au moins un rôle.",
                ))
            # Écrire / se connecter explicitement autorisé alors que « Voir les salons » est refusé
            if c is not cat and c.get("type", "text") == "text":
                for r in roles:
                    eff = effective_permissions(plan, r["key"], cat, c)
                    if "view_channel" in eff:
                        continue
                    ow = get_overwrite(c, f"role:{r['key']}")
                    if ow and "send_messages" in ow.get("allow", []):
                        conflicts.append(_conflict(
                            "warning", "channel_write_hidden", f"« {r['name']} » peut écrire dans « #{c['name']} » sans le voir",
                            "Le salon autorise explicitement « Envoyer des messages » à ce rôle mais lui refuse « Voir les salons ».",
                            r["key"], {"type": "overwrite_allow", "container_key": c["key"], "target": f"role:{r['key']}", "perm": "view_channel"},
                        ))
            if c is not cat and c.get("type") == "voice":
                for r in roles:
                    eff = effective_permissions(plan, r["key"], cat, c)
                    if "view_channel" in eff:
                        continue
                    ow = get_overwrite(c, f"role:{r['key']}")
                    if ow and "connect" in ow.get("allow", []):
                        conflicts.append(_conflict(
                            "warning", "voice_connect_hidden", f"« {r['name']} » peut se connecter à « {c['name']} » sans le voir",
                            "Le salon vocal autorise explicitement « Se connecter » à ce rôle mais lui refuse « Voir les salons ».",
                            r["key"], {"type": "overwrite_allow", "container_key": c["key"], "target": f"role:{r['key']}", "perm": "view_channel"},
                        ))

    # 4. Catégorie refusée mais salons enfants autorisés (exception)
    for cat in categories:
        cat_ow_targets = {ow["target"]: ow for ow in cat.get("overwrites", [])}
        for ow in cat_ow_targets.values():
            if "view_channel" in ow.get("deny", []) and ow.get("target", "").startswith("role:"):
                rk = ow["target"][5:]
                for ch in cat.get("channels", []):
                    if "view_channel" in effective_permissions(plan, rk, cat, ch):
                        conflicts.append(_conflict(
                            "info", "cat_deny_child_allow", f"Exception d'accès dans « {cat['name']} »",
                            f"« {by_key.get(rk, {}).get('name', rk)} » ne voit pas la catégorie mais voit le salon « {ch['name']} ».",
                            rk,
                        ))

    # 5. Panneaux de tickets sans rôle support capable de voir la catégorie
    for ch in [c for cat in categories for c in cat.get("channels", [])]:
        content = ch.get("content") or {}
        if content.get("kind") == "ticket_panel":
            ts = next((t for t in plan.get("ticket_systems", []) if t.get("key") == content.get("ticket_key")), None)
            if ts is None:
                conflicts.append(_conflict(
                    "warning", "ticket_missing", f"Panneau de tickets orphelin dans « #{ch['name']} »",
                    "Le système de tickets référencé n'existe pas. Choisissez-en un dans l'éditeur de contenus.",
                ))
            elif not ts.get("support_role_keys"):
                conflicts.append(_conflict(
                    "warning", "ticket_no_support", f"Le système « {ts.get('name', '')} » n'a aucun rôle support",
                    "Ajoutez au moins un rôle support pour que les tickets puissent être traités.",
                ))
    for ts in plan.get("ticket_systems", []):
        for rk in ts.get("support_role_keys", []):
            if rk not in by_key:
                conflicts.append(_conflict(
                    "warning", "ticket_role_missing", f"Rôle support introuvable pour « {ts.get('name', '')} »",
                    f"Le rôle « {rk} » n'existe plus dans le plan.",
                    None, {"type": "clean_ticket_roles", "ticket_key": ts["key"]},
                ))

    # 6. Aucun salon de règles / bienvenue alors que "welcome" activé sans salon
    welcome = plan.get("welcome") or {}
    if welcome.get("enabled") and not welcome.get("channel_key"):
        conflicts.append(_conflict(
            "warning", "welcome_no_channel", "Message de bienvenue activé sans salon",
            "Choisissez un salon de bienvenue pour que le bot puisse souhaiter la bienvenue aux nouveaux membres.",
        ))

    # 7. Rôles sans permissions et sans accès
    for r in non_everyone:
        if not r.get("permissions"):
            conflicts.append(_conflict(
                "info", "role_empty", f"Le rôle « {r['name']} » n'a aucune permission globale",
                "Ce rôle est purement décoratif (couleur, hiérarchie). C'est normal si c'est voulu.",
                r["key"],
            ))

    # Dédoublonnage
    seen: set[tuple] = set()
    unique: list[dict[str, Any]] = []
    for c in conflicts:
        sig = (c["code"], c["title"], c["detail"])
        if sig not in seen:
            seen.add(sig)
            unique.append(c)
    order = {"danger": 0, "warning": 1, "info": 2}
    unique.sort(key=lambda c: order.get(c["severity"], 3))
    return unique


def apply_conflict_fix(plan: dict, conflict: dict[str, Any]) -> bool:
    """Applique la correction automatique proposée pour un conflit. Retourne True si modifié."""
    fix = conflict.get("fix")
    if not fix:
        return False
    kind = fix.get("type")
    if kind in ("remove_perm", "add_perm"):
        role = next((r for r in plan.get("roles", []) if r.get("key") == fix.get("role_key")), None)
        if not role:
            return False
        perms = role.setdefault("permissions", {})
        if kind == "remove_perm":
            perms.pop(fix.get("perm"), None)
        else:
            if fix.get("perm") in PERM_KEYS_SET:
                perms[fix.get("perm")] = True
        return True
    if kind == "remove_overwrite":
        container = _find_container(plan, fix.get("container_key"))
        if not container:
            return False
        remove_overwrite(container, fix.get("target"))
        return True
    if kind == "overwrite_allow":
        container = _find_container(plan, fix.get("container_key"))
        if not container or fix.get("perm") not in PERM_KEYS_SET:
            return False
        target = fix.get("target")
        ow = get_overwrite(container, target) or {"target": target, "allow": [], "deny": []}
        allow = [a for a in ow.get("allow", []) if a != fix["perm"]] + [fix["perm"]]
        deny = [d for d in ow.get("deny", []) if d != fix["perm"]]
        set_overwrite(container, target, allow, deny)
        return True
    if kind == "clean_ticket_roles":
        ts = next((t for t in plan.get("ticket_systems", []) if t.get("key") == fix.get("ticket_key")), None)
        if not ts:
            return False
        keys = {r["key"] for r in plan.get("roles", [])}
        ts["support_role_keys"] = [k for k in ts.get("support_role_keys", []) if k in keys]
        return True
    return False


def _find_container(plan: dict, key: str | None) -> dict | None:
    if not key:
        return None
    for cat in plan.get("categories", []):
        if cat.get("key") == key:
            return cat
        for ch in cat.get("channels", []):
            if ch.get("key") == key:
                return ch
    return None
