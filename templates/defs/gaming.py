"""Modèle « Communauté gaming » — communauté multi-jeux, LFG, événements et vocaux."""
from __future__ import annotations

from templates.builders import (
    AUTO, C, E, M, MODERATION, OW, P_ADMIN, P_FOUNDER, P_MEMBER, P_MOD,
    SANCTION, STAFF_ALLOW, T, TS, V, VOICE_ALLOW, WELCOME, assemble, public_readonly, staff_only,
)

EVERYONE_BASE = [
    "view_channel", "send_messages", "read_message_history", "add_reactions", "attach_files", "embed_links",
    "connect", "speak", "use_voice_activation", "use_application_commands", "change_nickname",
]


def R(key, name, color, perms=(), *, hoist=False, mentionable=False, desc=""):
    return {"key": key, "name": name, "color": color, "permissions": list(perms), "hoist": hoist,
            "mentionable": mentionable, "description": desc}


def build() -> dict:
    staff = ["role_moderateur", "role_admin", "role_fondateur"]
    creators = ["role_createur", "role_partenaire", *staff]
    roles = [
        R("role_membre", "Membre", "#99AAB5", P_MEMBER, hoist=True, desc="Membre de la communauté."),
        R("role_joueur_actif", "Joueur actif", "#57F287", E(P_MEMBER, "create_public_threads"), hoist=True, desc="Membre régulier et actif sur les salons."),
        R("role_veteran", "Vétéran", "#1ABC9C", E(P_MEMBER, "create_public_threads", "pin_messages"), hoist=True, desc="Ancien de la communauté, pilier du serveur."),
        R("role_createur", "Créateur de contenu", "#F1C40F", E(P_MEMBER, "mention_everyone", "create_public_threads"), hoist=True, mentionable=True, desc="Streameur ou vidéaste officiel de la communauté."),
        R("role_partenaire", "Partenaire", "#E67E22", P_MEMBER, mentionable=True, desc="Serveur ou structure partenaire."),
        R("role_moderateur", "Modérateur", "#3498DB", P_MOD, hoist=True, desc="Modération des salons et des membres."),
        R("role_admin", "Administrateur", "#5865F2", P_ADMIN, hoist=True, desc="Gestion du serveur et des événements."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Propriétaire de la communauté."),
        R("role_fps", "FPS", "#E74C3C", (), mentionable=True, desc="Rôle d'intérêt : jeux de tir."),
        R("role_rpg", "RPG", "#9B59B6", (), mentionable=True, desc="Rôle d'intérêt : jeux de rôle."),
        R("role_survie", "Survie", "#2ECC71", (), mentionable=True, desc="Rôle d'intérêt : jeux de survie."),
        R("role_simulation", "Simulation", "#3498DB", (), mentionable=True, desc="Rôle d'intérêt : simulation et gestion."),
    ]

    regles = """
**🎮 RÈGLEMENT — {{server}}**

**1. Respect avant tout**
• Respectez tous les membres, quel que soit leur niveau ou leur jeu favori.
• Insultes, provocations, harcèlement et propos discriminatoires sont strictement interdits.
• Les conflits se règlent en privé ou par ticket, jamais en public.

**2. Fair-play et esprit communautaire**
• Pas de triche, de bug abuse ni de comportement toxique en jeu.
• Les spoilers doivent être signalés ; utilisez la balise `||spoiler||`.
• Aidez les nouveaux membres et partagez votre bonne humeur.

**3. Salons et contenus**
• Pas de spam, de flood ni de mentions abusives.
• La publicité (serveurs, chaînes, liens d'affiliation) est interdite sans autorisation du staff.
• Les contenus NSFW, choquants ou illégaux sont bannis.
• Les clips partagés doivent rester respectueux.

**4. Vocal**
• Pas de musique de fond sans l'accord des autres membres du vocal.
• Un micro correct et un vocabulaire adapté sont demandés.

**5. Sanctions**
• Avertissement, mute, expulsion ou bannissement selon la gravité et la récidive.
• Toute contestation se fait par ticket auprès de la modération.

*Amusez-vous bien et que le meilleur joueur gagne !*
"""
    welcome_msg = """
Bienvenue dans **{{server}}**, {{user}} ! 🎮

Tu rejoins une communauté de joueurs passionnés.
Pour bien démarrer :
1. Lis le **#regles**
2. Présente-toi et tes jeux favoris dans **#presentation**
3. Choisis tes rôles de jeux dans **#roles** (FPS, RPG, Survie, Simulation)
4. Trouve des coéquipiers dans **#recherche-de-coequipiers**

Bon jeu !
"""
    ts_support = TS(
        "ticket_support", "support", "Support communautaire",
        title="🛠️ Support — Besoin d'aide ?", description="Un souci technique, une question sur le serveur ou une demande auprès du staff ? Ouvre un ticket, un modérateur te répondra dès que possible.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#5865F2", button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, merci d'avoir ouvert un ticket. Décris ta demande le plus précisément possible.",
        questions=["Décris ton problème ou ta question."],
    )
    ts_report = TS(
        "ticket_signalement", "report", "Signalement",
        title="🚨 Signalement — Signaler un membre", description="Tu as été témoin d'un comportement contraire au règlement (toxicité, triche, spam, publicité) ? Signale-le ici avec un maximum de preuves.",
        support_roles=staff, category_name="SIGNALEMENTS — TICKETS", color="#E74C3C", button_label="Signaler un membre", emoji="🚨",
        welcome="Merci {{user}} pour ton signalement. Un modérateur va examiner les faits. Merci de fournir des preuves claires (captures, vidéos, heure).",
        questions=["Quel membre signales-tu ?", "Quels sont les faits et l'heure approximative ?", "As-tu des preuves (captures, vidéo, lien) ?"],
    )
    cats = [
        C("cat_information", "INFORMATIONS", [
            T("ch_regles", "regles", "Règlement officiel de la communauté.", content=M("rules", "🎮 Règlement de {{server}}", regles, color="#5865F2"), overwrites=public_readonly(*staff)),
            T("ch_annonces", "annonces", "Annonces officielles de l'équipe.", content=M("announcement", "📢 Bienvenue sur {{server}} !", "**{{server}} ouvre ses portes !**\n\nRetrouvez ici les annonces officielles : nouveaux jeux, événements de la semaine, tournois, recrutements et mises à jour du serveur.\n\nRejoins vite **#recherche-de-coequipiers** pour trouver des partenaires de jeu.\n\n*— L'équipe {{server}}*", color="#5865F2"), overwrites=public_readonly(*staff)),
            T("ch_bienvenue", "bienvenue", "Message d'accueil des nouveaux membres.", content=M("welcome", "👋 Bienvenue sur {{server}}", "Bienvenue aux nouveaux joueurs ! Présente-toi dans **#presentation**, choisis tes rôles de jeux et rejoins la discussion.", color="#5865F2"), overwrites=public_readonly(*staff)),
            T("ch_presentation", "presentation", "Présente-toi : pseudo, jeux du moment, disponibilités.", overwrites=[
                OW("@everyone", allow=E(STAFF_ALLOW, "create_public_threads")),
                OW("role_moderateur", allow=STAFF_ALLOW), OW("role_admin", allow=STAFF_ALLOW), OW("role_fondateur", allow=STAFF_ALLOW),
            ]),
            T("ch_roles", "roles", "Choisis tes rôles de jeux (FPS, RPG, Survie, Simulation).", content=M("info", "🎭 Choisis tes rôles", "Réagis aux messages ci-dessous pour recevoir les rôles correspondant à tes jeux favoris :\n\n🎯 **FPS** • ⚔️ **RPG** • 🌲 **Survie** • 🏗️ **Simulation**\n\nTu peux aussi demander le rôle **Créateur de contenu** en ouvrant un ticket.", color="#5865F2"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_communaute", "COMMUNAUTÉ", [
            T("ch_general", "general", "Discussion générale de la communauté.", overwrites=[OW("@everyone", allow=STAFF_ALLOW)]),
            T("ch_detente", "detente", "Discussions libres et hors-sujet."),
            T("ch_clips", "clips-et-captures", "Partage tes meilleurs clips et captures d'écran.", slowmode=30),
            T("ch_suggestions", "suggestions", "Propose tes idées pour améliorer la communauté.", slowmode=60),
            V("ch_vocal_general", "Vocal Général", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_gaming", "Vocal Gaming", user_limit=10, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_detente", "Vocal Détente", user_limit=15, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_evenements", "ÉVÉNEMENTS & LFG", [
            T("ch_evenements", "annonces-evenements", "Annonces des événements et tournois.", content=M("info", "🏆 Événements de la communauté", "Chaque semaine : soirées jeux, tournois internes, défis communautaires et sessions découverte.\n\nLes annonces détaillées sont publiées ici par l'équipe d'animation. Inscris-toi dans les salons dédiés.", color="#5865F2"), overwrites=public_readonly(*staff)),
            T("ch_calendrier", "calendrier", "Calendrier prévisionnel des événements.", overwrites=public_readonly(*staff)),
            T("ch_lfg", "recherche-de-coequipiers", "Trouve des coéquipiers pour tes parties (LFG).", overwrites=[OW("@everyone", allow=STAFF_ALLOW)], slowmode=15),
            T("ch_tournois", "tournois", "Organisation et résultats des tournois.", overwrites=public_readonly(*staff)),
        ]),
        C("cat_createurs", "CRÉATEURS & PARTENAIRES", [
            T("ch_partenariats", "partenariats", "Informations sur les partenariats.", content=M("info", "🤝 Devenir partenaire", "Tu gères une communauté, une chaîne ou un serveur ? Ouvre un ticket dans **#aide** pour proposer un partenariat. Seront étudiés : l'activité, la qualité de la communauté et la compatibilité des valeurs.", color="#E67E22"), overwrites=public_readonly(*creators)),
            T("ch_contenus_createurs", "contenus-createurs", "Partage tes créations et lives (rôle Créateur de contenu).", slowmode=30),
        ]),
        C("cat_support", "SUPPORT", [
            T("ch_aide", "aide", "Centre d'aide de la communauté.", content=M("info", "🛠️ Besoin d'aide ?", "• **Question ou problème technique** → ouvre un ticket dans **#ouvrir-un-ticket**.\n• **Signaler un membre** → utilise **#signaler-un-membre**.\n• **Règlement** → consulte **#regles**.", color="#3498DB"), overwrites=public_readonly(*staff)),
            T("ch_ouvrir_ticket", "ouvrir-un-ticket", "Ouvre un ticket auprès du support.", content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
            T("ch_signaler", "signaler-un-membre", "Signale une infraction au règlement.", content=M("ticket_panel", "", "", ticket_key="ticket_signalement"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_staff", "STAFF", [
            T("ch_staff_general", "staff-general", "Salon de coordination de l'équipe.", overwrites=staff_only(*staff)),
            T("ch_staff_activite", "suivi-activite", "Suivi de l'activité et des candidatures créateurs.", overwrites=staff_only(*staff)),
            T("ch_logs", "logs-moderation", "Journal automatique des actions de modération.", content=M("info", "📋 Journal de modération", "Ce salon reçoit automatiquement les logs du bot : messages supprimés, avertissements, tickets et arrivées.", color="#6F7887"), overwrites=staff_only(*staff)),
            V("ch_vocal_staff", "Vocal Staff", overwrites=staff_only(*staff, write_keys=[])),
        ], overwrites=staff_only(*staff, write_keys=[])),
    ]
    return assemble(
        template_id="gaming",
        name="Nexus Gaming — Communauté gaming",
        description="Serveur pour une communauté gaming multi-jeux : règles, annonces, événements, recherche de coéquipiers (LFG), clips, rôles de jeux, créateurs, support et staff.",
        roles=roles, categories=cats,
        ticket_systems=[ts_support, ts_report],
        welcome=WELCOME("ch_bienvenue", "Bienvenue dans {{server}}, {{user}} !", welcome_msg, color="#5865F2"),
        auto_messages=[
            AUTO("reglement", "📜 Le règlement complet se trouve dans **#regles**. Bonne lecture et bon jeu !", channels=["ch_general", "ch_detente"]),
            AUTO("lfg", "🎯 Pour trouver des coéquipiers, utilise **#recherche-de-coequipiers** et précise le jeu, le mode et ton niveau.", channels=["ch_general", "ch_detente"]),
            AUTO("evenement", "🏆 Les prochains événements sont annoncés dans **#annonces-evenements** et planifiés dans **#calendrier**.", channels=["ch_general", "ch_detente"]),
            AUTO("ticket", "🛠️ Pour contacter le staff, ouvre un ticket dans **#ouvrir-un-ticket**.", channels=["ch_general"]),
        ],
        moderation=MODERATION(
            words=["connard", "salope", "fdp", "ntm", "pute"], log_channel="ch_logs",
            warn_message="⚠️ {user}, ton message a été supprimé : langage interdit sur le serveur.",
            sanctions=[SANCTION("insulte", "mute", 60), SANCTION("spam", "warn"), SANCTION("publicite", "kick"), SANCTION("contenu illégal", "ban")],
        ),
        everyone_permissions=EVERYONE_BASE,
        notes=[
            "Le bot doit être placé au-dessus du rôle « Administrateur » pour gérer les rôles lors du déploiement.",
            "Activez les intents « Server Members » et « Message Content » dans le portail développeur Discord pour les tickets et la modération.",
        ],
    )
