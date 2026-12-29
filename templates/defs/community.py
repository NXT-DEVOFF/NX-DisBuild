"""Modèle « Serveur communautaire » — communauté générale chaleureuse et polyvalente."""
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
    team = ["role_benevole", *staff]
    roles = [
        R("role_invite", "Invité", "#95A5A6", (), hoist=True, desc="Nouveau venu, en attente du rôle Membre."),
        R("role_membre", "Membre", "#99AAB5", P_MEMBER, hoist=True, desc="Membre de la communauté."),
        R("role_membre_actif", "Membre actif", "#3FB950", E(P_MEMBER, "create_public_threads"), hoist=True, desc="Membre qui participe régulièrement à la vie du serveur."),
        R("role_contributeur", "Contributeur", "#F1C40F", E(P_MEMBER, "create_public_threads", "pin_messages", "mention_everyone"), hoist=True, mentionable=True, desc="Membre qui aide à faire vivre les projets et événements."),
        R("role_benevole", "Bénévole / Animateur", "#E67E22", E(P_MEMBER, "create_public_threads", "mention_everyone", "manage_events", "pin_messages"), hoist=True, mentionable=True, desc="Anime les événements et accompagne les nouveaux membres."),
        R("role_moderateur", "Modérateur", "#3498DB", P_MOD, hoist=True, desc="Modération des salons et accompagnement de la communauté."),
        R("role_admin", "Administrateur", "#5865F2", P_ADMIN, hoist=True, desc="Gestion du serveur et des projets."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Fondateur et garant des valeurs du serveur."),
        R("role_creatif", "Créatif", "#E91E63", (), mentionable=True, desc="Rôle d'intérêt : dessin, écriture, création."),
        R("role_gamer", "Gamer", "#5865F2", (), mentionable=True, desc="Rôle d'intérêt : jeux vidéo."),
        R("role_lecture", "Lecture", "#9B59B6", (), mentionable=True, desc="Rôle d'intérêt : livres et lectures."),
        R("role_musique", "Musique", "#1ABC9C", (), mentionable=True, desc="Rôle d'intérêt : musique et découvertes."),
    ]

    regles = """
**🌿 RÈGLEMENT — {{server}}**

**1. Bienveillance et respect**
• Respectez chaque membre, sans exception. Insultes, moqueries, harcèlement et propos discriminatoires sont interdits.
• Les débats restent courtois : pas d'agressivité, pas de prosélytisme.
• Les conflits personnels se règlent en messages privés ou par ticket, pas dans les salons publics.

**2. Partage et vie du serveur**
• Présentez-vous dans **#presentation** et choisissez vos rôles d'intérêts dans **#passions**.
• Pas de spam, de flood, de publicité ni de liens suspects.
• Partages, créations et recommandations sont bienvenus dans les salons adaptés.
• Les contenus choquants, NSFW ou illégaux sont strictement interdits.

**3. Événements et projets**
• Les propositions se font dans **#propositions** ; l'équipe d'animation organise les événements.
• Toute activité organisée au nom du serveur doit être validée par un modérateur.

**4. Sanctions**
• Rappel à l'ordre, avertissement, mute, expulsion ou bannissement selon la gravité.
• Toute contestation se fait par ticket auprès de la modération.

*Ici, on vient pour échanger, créer et se sentir bien. Merci de contribuer à cet esprit !*
"""
    welcome_msg = """
Bienvenue parmi nous, {{user}} ! 🌿

Tu viens de rejoindre **{{server}}** : une communauté chaleureuse pour discuter, créer et partager.
Pour commencer :
1. Lis le **#regles**
2. Présente-toi dans **#presentation**
3. Choisis tes rôles d'intérêts (Créatif, Gamer, Lecture, Musique)
4. Passe dire bonjour dans **#discussion-generale**

À très vite !
"""
    ts_support = TS(
        "ticket_support", "support", "Support communautaire",
        title="🛠️ Support — Besoin d'aide ?", description="Une question, un souci technique ou une demande auprès de l'équipe ? Ouvre un ticket : un modérateur te répondra dès que possible.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#3FB950", button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, merci d'avoir ouvert un ticket. Explique-nous ta demande le plus clairement possible.",
        questions=["Décris ta demande ou ton problème."],
    )
    ts_benevole = TS(
        "ticket_candidature", "recruitment", "Candidature bénévole",
        title="🤝 Candidature — Devenir bénévole / animateur", description="**Envie de t'investir dans {{server}} ?**\n\nLes bénévoles animent les événements, accueillent les nouveaux membres et font vivre la communauté. Dépose ta candidature ci-dessous : un membre de l'équipe te contactera pour un échange.",
        support_roles=team, category_name="CANDIDATURES — TICKETS", color="#E67E22", button_label="Déposer ma candidature", emoji="🤝",
        welcome="Merci {{user}} pour ta motivation ! Un membre de l'équipe va échanger avec toi très prochainement.",
        questions=["Depuis combien de temps es-tu sur le serveur ?", "Quelles seraient tes missions idéales (accueil, événements, animation) ?", "Quelles sont tes disponibilités ?"],
    )
    cats = [
        C("cat_information", "INFORMATIONS", [
            T("ch_regles", "regles", "Règlement officiel du serveur.", content=M("rules", "🌿 Règlement de {{server}}", regles, color="#3FB950"), overwrites=public_readonly(*staff)),
            T("ch_annonces", "annonces", "Annonces officielles de l'équipe.", content=M("announcement", "📢 Bienvenue sur {{server}} !", "**{{server}} vous ouvre ses portes !**\n\nRetrouvez ici les annonces officielles : événements de la saison, nouveaux projets, recrutements de bénévoles et évolutions du serveur.\n\nLes candidatures bénévoles sont ouvertes dans **#candidatures-benevoles**.\n\n*— L'équipe d'animation*", color="#3FB950"), overwrites=public_readonly(*staff)),
            T("ch_bienvenue", "bienvenue", "Message d'accueil des nouveaux membres.", content=M("welcome", "👋 Bienvenue sur {{server}}", "Bienvenue aux nouveaux membres ! Présente-toi dans **#presentation** et choisis tes rôles d'intérêts.", color="#3FB950"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_accueil", "ACCUEIL & DISCUSSION", [
            T("ch_presentation", "presentation", "Présente-toi à la communauté : prénom, centres d'intérêt, ce qui t'amène.", overwrites=[
                OW("@everyone", allow=E(STAFF_ALLOW, "create_public_threads")),
                OW("role_moderateur", allow=STAFF_ALLOW), OW("role_admin", allow=STAFF_ALLOW), OW("role_fondateur", allow=STAFF_ALLOW),
            ]),
            T("ch_general", "discussion-generale", "Discussion générale et conviviale."),
            T("ch_entraide", "entraide", "Pose tes questions et aide les autres membres."),
            T("ch_passions", "passions", "Partage tes passions et choisis tes rôles d'intérêts.", content=M("info", "🎨 Tes centres d'intérêt", "Réagis aux messages pour recevoir les rôles d'intérêts :\n\n🎨 **Créatif** • 🎮 **Gamer** • 📚 **Lecture** • 🎵 **Musique**\n\nPrésente ta passion du moment dans ce salon !", color="#3FB950")),
            T("ch_galerie", "galerie", "Partage tes créations : dessins, photos, textes, musiques.", slowmode=30),
            V("ch_vocal_general", "Vocal Général", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_detente", "Vocal Détente", user_limit=15, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_evenements", "ÉVÉNEMENTS & PROJETS", [
            T("ch_evenements", "evenements", "Annonces et comptes rendus des événements.", content=M("info", "🎉 Événements de la communauté", "Chaque mois : soirées à thème, ateliers créatifs, jeux communautaires et rencontres vocales.\n\nLe calendrier et les inscriptions sont publiés ici par l'équipe d'animation. Envie de proposer un événement ? Direction **#propositions**.", color="#3FB950"), overwrites=public_readonly(*team)),
            T("ch_propositions", "propositions", "Propose tes idées de projets et d'événements.", slowmode=60),
            T("ch_sondages", "sondages", "Sondages de la communauté et votes pour les projets.", slowmode=30),
        ]),
        C("cat_support", "SUPPORT & CANDIDATURES", [
            T("ch_aide", "aide", "Centre d'aide du serveur.", content=M("info", "🛠️ Besoin d'aide ?", "• **Question ou problème** → ouvre un ticket dans **#ouvrir-un-ticket**.\n• **Devenir bénévole** → dépose ta candidature dans **#candidatures-benevoles**.\n• **Règlement** → consulte **#regles**.", color="#3498DB"), overwrites=public_readonly(*staff)),
            T("ch_ouvrir_ticket", "ouvrir-un-ticket", "Ouvre un ticket auprès de l'équipe.", content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
            T("ch_candidatures", "candidatures-benevoles", "Dépose ta candidature pour devenir bénévole ou animateur.", content=M("ticket_panel", "", "", ticket_key="ticket_candidature"), overwrites=public_readonly(*team)),
        ]),
        C("cat_staff", "ÉQUIPE & STAFF", [
            T("ch_staff_general", "equipe-general", "Coordination de l'équipe et des bénévoles.", overwrites=staff_only(*team)),
            T("ch_staff_projets", "suivi-projets", "Suivi des événements et des candidatures bénévoles.", overwrites=staff_only(*team)),
            T("ch_logs", "logs-moderation", "Journal automatique des actions de modération.", content=M("info", "📋 Journal de modération", "Ce salon reçoit automatiquement les logs du bot : messages supprimés, avertissements, tickets et arrivées.", color="#6F7887"), overwrites=staff_only(*team)),
            V("ch_vocal_staff", "Vocal Équipe", overwrites=staff_only(*team, write_keys=[])),
        ], overwrites=staff_only(*team, write_keys=[])),
    ]
    return assemble(
        template_id="community",
        name="Le Salon — Serveur communautaire",
        description="Serveur communautaire polyvalent et chaleureux : présentation, discussions, passions, entraide, événements, propositions, candidatures bénévoles, support et équipe.",
        roles=roles, categories=cats,
        ticket_systems=[ts_support, ts_benevole],
        welcome=WELCOME("ch_bienvenue", "Bienvenue parmi nous, {{user}} !", welcome_msg, color="#3FB950"),
        auto_messages=[
            AUTO("reglement", "📜 Le règlement se trouve dans **#regles**. Merci de le lire et de contribuer à la bonne ambiance !", channels=["ch_general", "ch_entraide"]),
            AUTO("presentation", "👋 Nouveau ici ? Présente-toi dans **#presentation**, tout le monde sera ravi de te connaître !", channels=["ch_general"]),
            AUTO("benevole", "🤝 Pour devenir bénévole ou animateur, dépose ta candidature dans **#candidatures-benevoles**.", channels=["ch_general", "ch_entraide"]),
            AUTO("evenement", "🎉 Les prochains événements sont annoncés dans **#evenements** et **#annonces**.", channels=["ch_general", "ch_sondages"]),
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
