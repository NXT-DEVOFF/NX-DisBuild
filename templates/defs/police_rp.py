"""Modèle « Police RP » — commissariat, académie, unités spécialisées, plaintes."""
from __future__ import annotations

from templates.builders import (
    AUTO, C, E, M, MODERATION, OW, P_ADMIN, P_ADMIN_NO_BAN, P_FOUNDER, P_MEMBER, P_MOD,
    SANCTION, T, TS, V, VOICE_ALLOW, WELCOME, assemble, public_readonly, staff_only,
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
    graded = ["role_commissaire", "role_commissionnaire", "role_admin", "role_fondateur"]
    formation = ["role_formateur", "role_sergent", "role_lieutenant", "role_commissaire", "role_admin", "role_fondateur"]
    enquete = ["role_sergent", "role_lieutenant", "role_commissaire", "role_commissionnaire", "role_admin", "role_fondateur"]
    roles = [
        R("role_cadet", "Cadet", "#7F8C8D", P_MEMBER, hoist=True, desc="Élève gardien de la paix en formation à l'académie."),
        R("role_gardien", "Gardien de la Paix", "#5DADE2", P_MEMBER, hoist=True, desc="Agent de police en patrouille."),
        R("role_brigadier", "Brigadier", "#3498DB", E(P_MEMBER, "pin_messages"), hoist=True, desc="Chef de patrouille binôme."),
        R("role_sergent", "Sergent", "#2874A6", E(P_MEMBER, "pin_messages", "create_public_threads"), hoist=True, mentionable=True, desc="Encadrant des équipes de terrain."),
        R("role_lieutenant", "Lieutenant", "#1F618D", E(P_MEMBER, "pin_messages", "manage_messages"), hoist=True, mentionable=True, desc="Officier responsable d'un commissariat."),
        R("role_commissaire", "Commissaire", "#B7950B", E(P_MOD, "manage_events"), hoist=True, mentionable=True, desc="Direction opérationnelle de la police."),
        R("role_commissionnaire", "Commissaire Divisionnaire", "#D4AF37", P_ADMIN_NO_BAN, hoist=True, mentionable=True, desc="Plus haute autorité policière du département."),
        R("role_formateur", "Formateur", "#16A085", E(P_MEMBER, "pin_messages", "create_public_threads", "mention_everyone"), hoist=True, mentionable=True, desc="Forme les cadets et fait passer les examens d'entrée."),
        R("role_moderateur", "Modérateur", "#9B59B6", P_MOD, hoist=True, desc="Modération du serveur."),
        R("role_admin", "Administrateur", "#8E44AD", P_ADMIN, hoist=True, desc="Gestion du serveur et des salons."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Propriétaire du serveur."),
        R("role_swat", "Unité SWAT", "#34495E", (), mentionable=True, desc="Unité d'intervention spéciale."),
        R("role_brigade_canine", "Brigade canine", "#A04000", (), mentionable=True, desc="Maîtres-chiens et unités cynophiles."),
        R("role_police_scientifique", "Police scientifique", "#1ABC9C", (), mentionable=True, desc="Techniciens et enquêteurs scientifiques."),
    ]

    regles = """
**👮 RÈGLEMENT OFFICIEL — {{server}}**

**1. Respect et savoir-vivre**
• Chaque membre doit respecter les autres joueurs ainsi que le staff.
• Les insultes, le harcèlement et les discriminations sont strictement interdits.
• Le HRP se pratique uniquement dans les salons dédiés.

**2. Rôle-play policier**
• Incarnez un agent crédible : procédures, interpellations et verbalisations doivent respecter le cadre légal du serveur.
• La corruption, le freekill, le metagaming et le fail RP sont interdits.
• Portez votre uniforme et respectez votre grade en service.
• Toute intervention doit être justifiée (motif, identité du suspect, témoins).

**3. Chaîne de commandement**
• Les ordres des supérieurs sont exécutés dans le cadre du service.
• Les sanctions disciplinaires internes sont prononcées par la hiérarchie.

**4. Sanctions**
• Avertissement, mise à pied, suspension, expulsion ou bannissement selon la gravité.
• Les contestations se font par ticket auprès de la direction.

*En rejoignant {{server}}, vous vous engagez à servir et protéger.*
"""
    welcome_msg = """
Bienvenue {{user}} ! 👮

Tu rejoins **{{server}}**, la police RP la plus structurée de la communauté.
1. Lis le **#regles**
2. Présente-toi dans **#presentation**
3. Dépose ta candidature dans **#candidatures-police** pour intégrer l'académie.

Bonne patrouille !
"""
    ts_recrutement = TS(
        "ticket_recrutement", "recruitment", "Recrutement police",
        title="🎯 Candidature — Académie de police",
        description="**Vous souhaitez intégrer la police de {{server}} ?**\n\nDéposez votre candidature ci-dessous. Un formateur vous convoquera pour l'examen d'entrée (code de la route, procédures, tir).\n\nUnités : Police secours, SWAT, Brigade canine, Police scientifique.",
        support_roles=formation,
        category_name="RECRUTEMENT — TICKETS", color="#2874A6", button_label="Déposer ma candidature", emoji="🎯",
        welcome="Bienvenue {{user}} dans ton salon de candidature. Un formateur va te répondre très vite.",
        questions=["Quel est ton pseudo en jeu ?", "Quel est ton âge ?", "Quelle unité te motive (Police, SWAT, Brigade canine, Scientifique) ?", "As-tu déjà joué un rôle de policier ?"],
    )
    ts_plainte = TS(
        "ticket_plainte", "report", "Plainte / signalement",
        title="🚨 Plainte — Signaler un agent ou un citoyen",
        description="Déposez une plainte contre un agent (abus de pouvoir, corruption) ou un citoyen (infraction). Joignez un maximum de preuves (captures, vidéos, heure des faits).",
        support_roles=enquete + ["role_moderateur"],
        category_name="PLAINTES — TICKETS", color="#E74C3C", button_label="Déposer une plainte", emoji="🚨",
        welcome="Merci {{user}}, ta plainte a été enregistrée. Un officier supérieur va l'examiner.",
        questions=["Qui signales-tu (agent ou citoyen) ?", "Décris précisément les faits.", "As-tu des preuves (captures, vidéos) ?"],
    )
    ts_support = TS(
        "ticket_support", "support", "Support",
        title="🛠️ Support — Besoin d'aide ?",
        description="Problème technique, question sur le serveur ou demande administrative : ouvre un ticket, l'équipe te répondra dès que possible.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#3498DB", button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, merci d'avoir ouvert ce ticket. Décris ta demande.",
        questions=["Décris ta demande."],
    )
    cats = [
        C("cat_information", "INFORMATIONS", [
            T("ch_regles", "regles", "Règlement officiel de la police RP.", content=M("rules", "👮 Règlement de {{server}}", regles, color="#2874A6"), overwrites=public_readonly(*staff)),
            T("ch_annonces", "annonces", "Annonces de la direction et du commissariat.", content=M("announcement", "📢 Communiqué officiel", "**{{server}} — Préfecture de police**\n\nLe commissariat est ouvert ! Retrouvez ici les communiqués de la direction : opérations, mutations, nouvelles procédures et événements.\n\nRecrutement ouvert dans **#candidatures-police**.", color="#2874A6"), overwrites=public_readonly(*staff)),
            T("ch_bienvenue", "bienvenue", "Accueil des nouveaux membres.", content=M("welcome", "👋 Bienvenue", "Nouveaux arrivants, présentez-vous dans **#presentation** et consultez le **#regles**.", color="#2874A6"), overwrites=public_readonly(*staff)),
            T("ch_presentation", "presentation", "Présentez-vous : pseudo, âge, expérience, unité visée."),
        ]),
        C("cat_police", "COMMISSARIAT", [
            T("ch_ordre_jour", "ordre-du-jour", "Consignes et objectifs de service.", content=M("info", "📋 Ordre du jour", "Chaque matin, le commissariat publie l'ordre du jour : secteurs de patrouille, objectifs, effectifs attendus et rappels de procédure.", color="#2874A6"), overwrites=public_readonly(*graded)),
            T("ch_procedures", "procedures", "Procédures d'interpellation et de verbalisation.", content=M("info", "📖 Procédures policières", "**Contrôle d'identité** : se présenter, demander pièce d'identité, vérifier le casier.\n**Interpellation** : lire les droits, annoncer le motif, menotter.\n**Verbalisation** : indiquer l'infraction, le montant et le délai de paiement.\n**Garde à vue** : 24 h maximum, avocat autorisé.", color="#2874A6"), overwrites=public_readonly(*graded)),
            T("ch_rapports", "rapports-intervention", "Comptes rendus d'intervention.", content=M("info", "📝 Rapports d'intervention", "Après chaque intervention importante, rédigez un rapport : date, heure, lieu, agents présents, faits, suites données.\n\nLes rapports sont rédigés dans **#rapports-intervention** et archivés par la hiérarchie.", color="#2874A6"), overwrites=public_readonly(*enquete)),
        ]),
        C("cat_communication", "COMMUNICATION", [
            T("ch_general", "commissariat-general", "Discussion générale."),
            T("ch_hrp", "hrp", "Discussions hors rôle-play."),
            T("ch_suggestions", "suggestions", "Proposez vos idées d'amélioration.", slowmode=30),
            T("ch_entraide", "entraide", "Aide technique et questions diverses."),
            V("ch_vocal_patrouille", "Salle de patrouille", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_dispatch", "Dispatch", user_limit=20, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_formation", "Salle de formation", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_recrutement", "RECRUTEMENT & ACADÉMIE", [
            T("ch_infos_recrutement", "academie-de-police", "Informations sur l'académie et les examens.", content=M("info", "🎓 Académie de police", "**Conditions d'entrée** :\n• Avoir lu le règlement\n• Être majeur en RP\n• Réussir l'examen d'entrée\n\n**Épreuves** : code de la route, procédures, épreuve de tir, entretien oral.", color="#2874A6"), overwrites=public_readonly(*formation)),
            T("ch_candidatures", "candidatures-police", "Dépose ta candidature à l'académie.", content=M("ticket_panel", "", "", ticket_key="ticket_recrutement"), overwrites=public_readonly(*formation)),
            T("ch_resultats", "resultats-academie", "Résultats des examens d'entrée.", overwrites=public_readonly(*formation)),
        ]),
        C("cat_unites", "UNITÉS SPÉCIALISÉES", [
            T("ch_swat", "unite-swat", "Briefing de l'unité SWAT.", content=M("info", "🛡️ Unité SWAT", "Interventions à haut risque, prise d'otages, neutralisation de forcenés. Uniquement sur réquisition du commissaire.", color="#34495E")),
            T("ch_brigade_canine", "brigade-canine", "Unité cynophile.", content=M("info", "🐕 Brigade canine", "Recherche de stupéfiants, pistage et sécurisation. Chiens disponibles au chenil.", color="#A04000")),
            T("ch_scientifique", "police-scientifique", "Enquêtes et prélèvements.", content=M("info", "🔬 Police scientifique", "Prélèvements ADN, empreintes, analyse de scènes de crime et rapports d'expertise.", color="#1ABC9C")),
        ]),
        C("cat_support", "PLAINTES & SUPPORT", [
            T("ch_aide", "aide", "Centre d'aide et de signalement.", content=M("info", "🚨 Plaintes et support", "• **Plainte contre un agent ou un citoyen** → utilise **#deposer-une-plainte**.\n• **Problème technique ou question** → ouvre un ticket dans **#ouvrir-un-ticket**.", color="#3498DB"), overwrites=public_readonly(*staff)),
            T("ch_plainte", "deposer-une-plainte", "Dépose une plainte ou un signalement.", content=M("ticket_panel", "", "", ticket_key="ticket_plainte"), overwrites=public_readonly(*staff)),
            T("ch_support", "ouvrir-un-ticket", "Support technique et administratif.", content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_staff", "DIRECTION & STAFF", [
            T("ch_staff", "direction", "Coordination de la direction.", overwrites=staff_only(*staff)),
            T("ch_sanctions", "sanctions", "Suivi des sanctions et procédures disciplinaires.", overwrites=staff_only(*staff)),
            T("ch_logs", "logs-moderation", "Journal automatique de modération.", content=M("info", "📋 Journal de modération", "Ce salon reçoit automatiquement les logs du bot : messages supprimés, avertissements, tickets et arrivées.", color="#6F7887"), overwrites=staff_only(*staff)),
            V("ch_vocal_staff", "Vocal Direction", overwrites=staff_only(*staff, write_keys=[])),
        ], overwrites=staff_only(*staff, write_keys=[])),
    ]
    return assemble(
        template_id="police_rp",
        name="Police Nationale — Police RP",
        description="Serveur Police RP : commissariat, grades, académie, unités spécialisées (SWAT, canine, scientifique), plaintes et support.",
        roles=roles, categories=cats, ticket_systems=[ts_recrutement, ts_plainte, ts_support],
        welcome=WELCOME("ch_bienvenue", "Bienvenue {{user}} !", welcome_msg, color="#2874A6"),
        auto_messages=[
            AUTO("reglement", "📜 Le règlement est disponible dans **#regles**. Bonne lecture !", channels=["ch_general", "ch_hrp"]),
            AUTO("candidature", "🎓 Pour rejoindre la police, ouvre une candidature dans **#candidatures-police**.", channels=["ch_general", "ch_hrp"]),
            AUTO("plainte", "🚨 Pour déposer une plainte, utilise **#deposer-une-plainte**.", channels=["ch_general"]),
            AUTO("swat", "🛡️ L'unité SWAT recrute parmi les agents confirmés : rapproche-toi de ta hiérarchie en service.", channels=["ch_general", "ch_entraide"]),
        ],
        moderation=MODERATION(
            words=["connard", "salope", "fdp", "ntm", "pute"], log_channel="ch_logs",
            warn_message="⚠️ {user}, message supprimé : langage interdit.",
            sanctions=[SANCTION("insulte", "mute", 60), SANCTION("spam", "warn"), SANCTION("publicite", "kick"), SANCTION("contenu illégal", "ban")],
        ),
        everyone_permissions=EVERYONE_BASE,
        notes=[
            "Le bot doit être au-dessus du rôle « Administrateur » pour gérer la hiérarchie policière.",
            "Activez les intents « Server Members » et « Message Content » dans le portail développeur Discord pour les tickets et la modération.",
        ],
    )
