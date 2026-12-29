"""Modèle « Military RP » — hiérarchie militaire, régiments, briefings, recrutement."""
from __future__ import annotations

from templates.builders import (
    AUTO, C, E, M, MODERATION, OW, P_ADMIN, P_ADMIN_NO_BAN, P_FOUNDER, P_MEMBER, P_MOD, P_READ_ONLY,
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
    officers = ["role_general", "role_chef_etat_major", "role_admin", "role_fondateur"]
    all_staff = staff + ["role_general", "role_chef_etat_major"]
    roles = [
        R("role_recrue", "Recrue", "#8B7D4B", P_MEMBER, hoist=True, desc="Nouveau membre en période d'intégration."),
        R("role_soldat", "Soldat", "#6E8B3D", P_MEMBER, hoist=True, desc="Combattant ayant validé sa période d'intégration."),
        R("role_caporal", "Caporal", "#4F7942", E(P_MEMBER, "pin_messages"), hoist=True, desc="Soldat expérimenté, encadre les recrues."),
        R("role_sergent", "Sergent", "#3F704D", E(P_MEMBER, "pin_messages", "create_public_threads"), hoist=True, mentionable=True, desc="Chef d'escouade, formateur au combat."),
        R("role_lieutenant", "Lieutenant", "#2F5D8A", E(P_MEMBER, "pin_messages", "create_public_threads"), hoist=True, mentionable=True, desc="Officier subalterne, commande un peloton."),
        R("role_capitaine", "Capitaine", "#1F4E79", E(P_MEMBER, "pin_messages", "mention_everyone", "manage_messages"), hoist=True, mentionable=True, desc="Officier supérieur, responsable d'une compagnie."),
        R("role_colonel", "Colonel", "#B8860B", E(P_MEMBER, "pin_messages", "mention_everyone", "manage_messages", "manage_threads", "view_audit_log"), hoist=True, mentionable=True, desc="Commandant d'un régiment."),
        R("role_general", "Général", "#C9A227", P_MOD, hoist=True, mentionable=True, desc="Général commandant les forces armées."),
        R("role_chef_etat_major", "Chef d'État-Major", "#D4AF37", P_ADMIN_NO_BAN, hoist=True, mentionable=True, desc="Plus haute autorité militaire après le Haut Commandement."),
        R("role_moderateur", "Modérateur", "#3498DB", P_MOD, hoist=True, desc="Modération du serveur et des salons RP."),
        R("role_admin", "Administrateur", "#9B59B6", P_ADMIN, hoist=True, desc="Gestion du serveur, des rôles et des salons."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Propriétaire et direction générale du serveur."),
        R("role_reg_1ri", "1er Régiment d'Infanterie", "#5B6E2F", (), mentionable=True, desc="Régiment d'infanterie mécanisée."),
        R("role_reg_blinde", "Régiment Blindé", "#4A5A6A", (), mentionable=True, desc="Régiment de chars et de véhicules blindés."),
        R("role_reg_air", "Force Aérienne", "#2F6FA0", (), mentionable=True, desc="Appui aérien et transport tactique."),
        R("role_reg_log", "Régiment Logistique", "#7A6A4F", (), mentionable=True, desc="Ravitaillement, transport et soutien."),
        R("role_etat_major", "État-Major", "#C9A227", (), mentionable=True, desc="Officiers affectés à l'État-Major."),
    ]

    regles = """
**📜 RÈGLEMENT OFFICIEL — {{server}}**

**1. Comportement général**
• Respectez tous les joueurs et membres du staff. Les insultes, provocations et propos discriminatoires sont interdits.
• Le HRP (hors rôle-play) doit rester dans les salons prévus à cet effet.
• Toute publicité pour un autre serveur est interdite sans accord de la direction.

**2. Rôle-play militaire**
• Incarnez un militaire cohérent : tenue, grades, ordres et vocabulaire adaptés.
• Le freekill, le metagaming, le powergaming et le fail RP sont sanctionnés.
• Les ordres de vos supérieurs hiérarchiques doivent être respectés en jeu.
• Toute absence de plus de 7 jours doit être signalée dans le salon prévu.

**3. Salons et vocal**
• Un seul message par sujet, pas de spam ni de mention abusive.
• En vocal, utilisez un vocabulaire correct et un micro de qualité suffisante.

**4. Sanctions**
• Le non-respect du règlement entraîne un avertissement, un mute, une expulsion ou un bannissement selon la gravité.
• Toute contestation se fait par ticket auprès de la direction.

*En rejoignant le serveur, vous acceptez l'intégralité de ce règlement.*
"""
    welcome_msg = """
Bienvenue à bord, {{user}} ! 🫡

Tu viens de rejoindre **{{server}}**, notre communauté Military RP.
Pour commencer :
1. Lis le **#regles**
2. Présente-toi dans **#presentation**
3. Choisis ton régiment dans **#recrutement** et ouvre un ticket de candidature.

Bon jeu et bonne chance sur le terrain !
"""
    desc_recrutement = """
**🎯 RECRUTEMENT OUVERT**

Tu souhaites intégrer les forces armées de **{{server}}** ?
1. Lis le règlement dans **#regles**.
2. Ouvre un ticket ci-dessous en précisant le régiment souhaité.
3. Un officier recruteur te contactera pour ton entretien.

Régiments disponibles : Infanterie, Blindés, Force Aérienne, Logistique.
"""
    recruteurs = ["role_sergent", "role_lieutenant", "role_capitaine", "role_colonel", "role_general", "role_admin", "role_fondateur"]
    ts_recrutement = TS(
        "ticket_recrutement", "recruitment", "Recrutement militaire",
        title="🎯 Candidature — Rejoindre les forces armées", description=desc_recrutement,
        support_roles=recruteurs,
        category_name="RECRUTEMENT — TICKETS", color="#C9A227", button_label="Déposer ma candidature", emoji="🎯",
        welcome="Bienvenue {{user}} dans ton salon de candidature ! Un recruteur va te répondre rapidement. Merci de répondre aux questions ci-dessous.",
        questions=["Quel régiment souhaites-tu rejoindre ?", "Quel est ton pseudo Steam / Garry's Mod ?", "Quel est ton âge ?", "Quelle est ton expérience en Military RP ?"],
    )
    ts_support = TS(
        "ticket_support", "support", "Support militaire",
        title="🛠️ Support — Besoin d'aide ?", description="Un problème technique, une question ou une demande particulière ? Ouvre un ticket, l'équipe de modération te répondra dès que possible.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#3498DB", button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, merci d'avoir ouvert un ticket. Décris ta demande le plus précisément possible.",
        questions=["Décris ton problème ou ta demande."],
    )
    ts_report = TS(
        "ticket_signalement", "report", "Signalement",
        title="🚨 Signalement — Signaler un membre", description="Tu as été témoin d'une infraction au règlement ? Signale-la ici avec un maximum de preuves (captures, vidéos, heure des faits).",
        support_roles=staff, category_name="SIGNALEMENTS — TICKETS", color="#E74C3C", button_label="Signaler un membre", emoji="🚨",
        welcome="Merci {{user}} pour ton signalement. Un modérateur va examiner les faits. Merci de fournir des preuves claires.",
        questions=["Quel membre signales-tu ?", "Quels sont les faits et l'heure approximative ?", "As-tu des preuves (captures, vidéo) ?"],
    )
    cats = [
        C("cat_information", "INFORMATIONS", [
            T("ch_regles", "regles", "Règlement officiel du serveur Military RP.", content=M("rules", "📜 Règlement de {{server}}", regles, color="#C9A227"), overwrites=public_readonly(*all_staff)),
            T("ch_annonces", "annonces", "Annonces officielles du Haut Commandement.", content=M("announcement", "📢 Bienvenue sur {{server}}", "**{{server}} ouvre ses portes !**\n\nRetrouvez ici toutes les annonces officielles : déploiements, opérations spéciales, mises à jour du règlement et nominations.\n\nLes candidatures de recrutement sont ouvertes : direction **#recrutement**.\n\n*— Le Haut Commandement*", color="#C9A227"), overwrites=public_readonly(*all_staff)),
            T("ch_bienvenue", "bienvenue", "Message d'accueil des nouveaux membres.", content=M("welcome", "👋 Bienvenue sur {{server}}", "Bienvenue aux nouvelles recrues ! Présente-toi dans **#presentation**, lis le **#regles** et rejoins ton régiment.", color="#C9A227"), overwrites=public_readonly(*all_staff)),
            T("ch_presentation", "presentation", "Présente-toi à la communauté : prénom RP, régiment souhaité, disponibilités.", overwrites=[
                OW("@everyone", allow=E(STAFF_ALLOW, "create_public_threads")),
                OW("role_fondateur", allow=STAFF_ALLOW), OW("role_admin", allow=STAFF_ALLOW), OW("role_moderateur", allow=STAFF_ALLOW),
            ]),
        ]),
        C("cat_operations", "OPÉRATIONS & BRIEFINGS", [
            T("ch_briefings", "briefings", "Briefings avant chaque opération.", content=M("info", "🗺️ Briefings d'opération", "Avant chaque opération, le Haut Commandement publie ici le briefing : objectifs, zone d'opération, effectifs engagés et règles d'engagement.\n\nLes briefings sont en lecture seule ; les questions se posent dans **#hrp-general**.", color="#C9A227"), overwrites=public_readonly(*all_staff)),
            T("ch_ordres", "ordres-du-jour", "Ordres et consignes quotidiennes.", overwrites=public_readonly(*all_staff)),
            T("ch_planning", "planning", "Planning des entraînements et opérations.", overwrites=public_readonly(*all_staff)),
            T("ch_etat_major", "etat-major", "Communications officielles des officiers.", content=M("info", "🎖️ État-Major", "Cet espace est réservé aux communications des officiers : nominations, affectations dans les régiments et comptes rendus d'opération.", color="#D4AF37"), overwrites=public_readonly(*officers)),
        ]),
        C("cat_communication", "COMMUNICATION", [
            T("ch_general", "general", "Discussion générale RP et HRP courtoise."),
            T("ch_hrp", "hrp-general", "Discussions hors rôle-play."),
            T("ch_suggestions", "suggestions", "Proposez des idées d'amélioration pour le serveur.", slowmode=30),
            T("ch_entraide", "entraide", "Aide technique et questions sur le serveur."),
            V("ch_vocal_general", "Vocal Général", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_briefing", "Salle de Briefing", user_limit=50, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_regiments", "Vocal Régiments", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_recrutement", "RECRUTEMENT", [
            T("ch_recrutement", "recrutement", "Informations et candidatures de recrutement.", content=M("info", "🎯 Rejoindre les forces armées", desc_recrutement, color="#C9A227"), overwrites=public_readonly(*recruteurs)),
            T("ch_candidatures", "candidatures", "Ouvre ton ticket de candidature.", content=M("ticket_panel", "", "", ticket_key="ticket_recrutement"), overwrites=public_readonly(*recruteurs)),
            T("ch_resultats", "resultats-recrutement", "Résultats des sessions de recrutement.", overwrites=public_readonly(*recruteurs)),
        ]),
        C("cat_regiments", "RÉGIMENTS", [
            T("ch_1ri", "1er-regiment-infanterie", "Salon du 1er Régiment d'Infanterie.", content=M("info", "🪖 1er Régiment d'Infanterie", "Régiment d'infanterie mécanisée : assaut, sécurisation et combat rapproché.\n\nRejoins ce régiment lors de ta candidature et présente-toi auprès de tes officiers.", color="#6E8B3D")),
            T("ch_blindes", "regiment-blinde", "Salon du Régiment Blindé.", content=M("info", "🛡️ Régiment Blindé", "Chars de combat, véhicules blindés et appui feu. La puissance de feu au service de la mission.", color="#4A5A6A")),
            T("ch_air", "force-aerienne", "Salon de la Force Aérienne.", content=M("info", "✈️ Force Aérienne", "Transport tactique, appui aérien et reconnaissance. Pilotes et mécaniciens bienvenus.", color="#2F6FA0")),
            T("ch_logistique", "regiment-logistique", "Salon du Régiment Logistique.", content=M("info", "📦 Régiment Logistique", "Ravitaillement, convois et soutien des opérations. Sans logistique, pas de victoire.", color="#7A6A4F")),
        ]),
        C("cat_support", "SUPPORT & AIDE", [
            T("ch_aide", "aide", "Centre d'aide du serveur.", content=M("info", "🛠️ Besoin d'aide ?", "• **Question technique ou problème de compte** → ouvre un ticket dans **#ouvrir-un-ticket**.\n• **Signalement d'un joueur** → utilise **#signaler-un-membre**.\n• **Candidature** → rends-toi dans **#candidatures**.", color="#3498DB"), overwrites=public_readonly(*staff)),
            T("ch_ouvrir_ticket", "ouvrir-un-ticket", "Ouvre un ticket auprès du support.", content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
            T("ch_signaler", "signaler-un-membre", "Signale une infraction au règlement.", content=M("ticket_panel", "", "", ticket_key="ticket_signalement"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_staff", "STAFF", [
            T("ch_staff_general", "staff-general", "Salon de coordination de l'équipe.", overwrites=staff_only(*all_staff)),
            T("ch_staff_ordres", "ordres-staff", "Consignes internes de la direction.", overwrites=staff_only(*all_staff)),
            T("ch_staff_sanctions", "sanctions-staff", "Suivi des avertissements et sanctions.", overwrites=staff_only(*all_staff)),
            T("ch_logs", "logs-moderation", "Journal automatique des actions de modération.", content=M("info", "📋 Journal de modération", "Ce salon reçoit automatiquement les logs du bot : messages supprimés, avertissements, tickets et arrivées.", color="#6F7887"), overwrites=staff_only(*all_staff)),
            V("ch_vocal_staff", "Vocal Staff", overwrites=staff_only(*all_staff, write_keys=[])),
        ], overwrites=staff_only(*all_staff, write_keys=[])),
    ]
    return assemble(
        template_id="military_rp",
        name="Forces Armées — Military RP",
        description="Serveur Military RP complet pour Garry's Mod : hiérarchie militaire, régiments, briefings, recrutement et permissions personnalisées.",
        roles=roles, categories=cats,
        ticket_systems=[ts_recrutement, ts_support, ts_report],
        welcome=WELCOME("ch_bienvenue", "Bienvenue à bord, {{user}} !", welcome_msg, color="#C9A227"),
        auto_messages=[
            AUTO("reglement", "📜 Le règlement complet se trouve dans **#regles**. Merci de le lire avant de jouer !", channels=["ch_general", "ch_hrp"]),
            AUTO("comment rejoindre", "🎯 Pour rejoindre l'armée : lis **#regles**, puis ouvre une candidature dans **#candidatures**. Un recruteur te répondra rapidement.", channels=["ch_general", "ch_entraide"]),
            AUTO("grade", "🎖️ Consulte **#etat-major** pour connaître les grades et les responsabilités de chacun.", channels=["ch_general"]),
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
