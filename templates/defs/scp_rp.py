"""Modèle « SCP RP » — Fondation SCP : Classe-D, recherche, sécurité, MTF, Conseil O5."""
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
    command = ["role_o5", "role_administrateur_site", "role_admin", "role_fondateur"]
    security_read = ["role_commandant_securite", "role_agent_senior", *staff]
    research_read = ["role_chercheur", "role_chercheur_senior", "role_directeur_recherche", *staff]
    recruteurs = ["role_chercheur_senior", "role_commandant_securite", "role_directeur_recherche", "role_administrateur_site", "role_admin", "role_fondateur"]
    incidents = ["role_commandant_securite", "role_directeur_recherche", "role_administrateur_site", "role_moderateur", "role_admin", "role_fondateur"]
    o5_zone = ["role_o5", *staff]
    roles = [
        R("role_classe_d", "Classe-D", "#E67E22", P_MEMBER, hoist=True, desc="Personnel de classe D, sujet de tests."),
        R("role_chercheur_junior", "Chercheur junior", "#5DADE2", P_MEMBER, hoist=True, desc="Assistant de recherche."),
        R("role_agent_securite", "Agent de sécurité", "#7F8C8D", P_MEMBER, hoist=True, desc="Agent de la sécurité du site."),
        R("role_chercheur", "Chercheur", "#2E86C1", E(P_MEMBER, "pin_messages"), hoist=True, mentionable=True, desc="Chercheur scientifique du site."),
        R("role_agent_senior", "Agent de sécurité senior", "#566573", E(P_MEMBER, "pin_messages"), hoist=True, mentionable=True, desc="Chef d'équipe de sécurité."),
        R("role_chercheur_senior", "Chercheur senior", "#1B4F72", E(P_MEMBER, "pin_messages", "create_public_threads", "mention_everyone"), hoist=True, mentionable=True, desc="Responsable d'un projet de recherche."),
        R("role_commandant_securite", "Commandant de la sécurité", "#34495E", E(P_MEMBER, "pin_messages", "manage_messages", "kick_members", "moderate_members"), hoist=True, mentionable=True, desc="Commandant des forces de sécurité."),
        R("role_mtf", "Agent MTF", "#922B21", (), mentionable=True, desc="Force d'intervention mobile spécialisée."),
        R("role_directeur_recherche", "Directeur de la recherche", "#A569BD", P_MOD, hoist=True, mentionable=True, desc="Direction scientifique du site."),
        R("role_administrateur_site", "Administrateur du site", "#D4AF37", P_ADMIN_NO_BAN, hoist=True, mentionable=True, desc="Administration du site."),
        R("role_o5", "Conseil O5", "#C0392B", P_FOUNDER, hoist=True, mentionable=True, desc="Direction suprême de la Fondation."),
        R("role_moderateur", "Modérateur", "#9B59B6", P_MOD, hoist=True, desc="Modération du serveur."),
        R("role_admin", "Administrateur", "#8E44AD", P_ADMIN, hoist=True, desc="Gestion du serveur."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Propriétaire du serveur."),
    ]

    regles = """
**⬛ RÈGLEMENT — {{server}}**

**1. Protocole de confidentialité**
• Tout ce qui se passe sur le site est classé **Niveau 4 — Secret**.
• Ne divulguez aucune information sur les SCP, les tests ou le personnel en dehors du serveur.
• Le HRP se pratique uniquement dans **#hrp**.

**2. Rôle-play et immersion**
• Incarnez votre personnage avec sérieux : protocole, vocabulaire et tenue adaptés.
• La Classe-D obéit aux ordres des chercheurs et de la sécurité sous peine de sanctions RP.
• Le freekill, le metagaming, le powergaming et le fail RP sont interdits.
• Toute violation du confinement doit être signalée immédiatement à la sécurité.

**3. Chaos Insurgency**
• Les membres de la CI agissent en secret ; toute révélation HRP entraîne une exclusion.

**4. Sanctions**
• Avertissement, amnésique (mute), quarantaine (expulsion) ou terminaison (bannissement).
• Les recours se font par ticket auprès de l'Administration du site.

*Sécuriser. Confiner. Protéger.*
"""
    welcome_msg = """
Bienvenue {{user}} sur **{{server}}** ! ⬛

Tu viens d'être affecté au site. Procédure d'accueil :
1. Lis le **#regles** (obligatoire)
2. Présente-toi dans **#presentation**
3. Choisis ton département dans **#recrutement** et ouvre un ticket.

*Sécuriser. Confiner. Protéger.*
"""
    ts_recrutement = TS(
        "ticket_recrutement", "recruitment", "Recrutement du personnel",
        title="🎯 Candidature — Personnel du site",
        description="**Rejoignez le personnel de {{server}} !**\n\nPostes ouverts : Chercheur, Agent de sécurité, Agent MTF, Classe-D (accès sur candidature).\n\nUn recruteur examinera votre dossier et vous convoquera pour un entretien.",
        support_roles=recruteurs,
        category_name="RECRUTEMENT — TICKETS", color="#C0392B", button_label="Déposer ma candidature", emoji="🎯",
        welcome="Dossier reçu, {{user}}. Un recruteur va te contacter sous peu.",
        questions=["Quel poste vises-tu ?", "Quel est ton pseudo en jeu ?", "Connais-tu l'univers SCP ? Explique brièvement.", "Quelles sont tes disponibilités ?"],
    )
    ts_rapport = TS(
        "ticket_rapport", "report", "Rapport d'incident",
        title="🚨 Rapport d'incident — Brèche ou infraction",
        description="Signalez une brèche de confinement, un abus de pouvoir ou une infraction au protocole. Toutes les informations sont classifiées.",
        support_roles=incidents,
        category_name="INCIDENTS — TICKETS", color="#E74C3C", button_label="Signaler un incident", emoji="🚨",
        welcome="Rapport enregistré, {{user}}. La sécurité va traiter l'incident.",
        questions=["Nature de l'incident (brèche, abus, infraction) ?", "Qui est impliqué ?", "Décris les faits et l'heure."],
    )
    ts_support = TS(
        "ticket_support", "support", "Support",
        title="🛠️ Support — Assistance technique",
        description="Problème technique, question ou demande administrative : ouvre un ticket, l'équipe te répondra rapidement.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#3498DB", button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, merci de décrire ta demande.",
        questions=["Décris ta demande."],
    )
    cats = [
        C("cat_information", "INFORMATIONS — ACCÈS PUBLIC", [
            T("ch_regles", "regles", "Règlement et protocole du site.", content=M("rules", "⬛ Règlement de {{server}}", regles, color="#C0392B"), overwrites=public_readonly(*staff)),
            T("ch_communiques", "communiques", "Communiqués de l'Administration.", content=M("announcement", "📢 Communiqué de l'Administration", "**{{server}} — Site classifié**\n\nLe site est ouvert. Retrouvez ici les communiqués officiels : affectations, nouvelles directives et avis de confinement.\n\n*Sécuriser. Confiner. Protéger.*", color="#C0392B"), overwrites=public_readonly(*staff)),
            T("ch_accueil", "accueil", "Accueil des nouveaux membres.", content=M("welcome", "👋 Procédure d'accueil", "Consultez le **#regles**, présentez-vous dans **#presentation** et choisissez votre département dans **#recrutement**.", color="#C0392B"), overwrites=public_readonly(*staff)),
            T("ch_presentation", "presentation", "Présentation du personnel et des Classe-D."),
        ]),
        C("cat_administration", "ADMINISTRATION DU SITE", [
            T("ch_directives", "directives", "Directives de l'Administration.", content=M("info", "📋 Directives du site", "Les directives de l'Administration du site précisent les consignes de sécurité, les priorités de recherche et les règles de confinement.", color="#D4AF37"), overwrites=public_readonly(*command)),
            T("ch_registre", "registre-du-personnel", "Registre des affectations.", overwrites=public_readonly(*command)),
            T("ch_rapports_recherche", "rapports-de-recherche", "Rapports de recherche et comptes rendus.", overwrites=public_readonly(*E(command, "role_directeur_recherche"))),
        ]),
        C("cat_communication", "ZONES COMMUNES", [
            T("ch_general", "zone-de-repos", "Discussion générale."),
            T("ch_hrp", "hrp", "Discussions hors rôle-play."),
            T("ch_suggestions", "suggestions", "Proposez vos idées.", slowmode=30),
            V("ch_vocal_public", "Cantine", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_briefing", "Salle de briefing", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_securite", "SÉCURITÉ & CONFINEMENT", [
            T("ch_alertes", "alertes-de-confinement", "Alertes et niveaux de confinement.", content=M("info", "🚨 Niveaux d'alerte", "**Niveau 1** : situation normale.\n**Niveau 2** : incident mineur, agents en alerte.\n**Niveau 3** : brèche suspectée, confinement des secteurs.\n**Niveau 4** : brèche confirmée, évacuation du personnel non essentiel.\n**Niveau 5** : menace d'ampleur, réponse MTF immédiate.", color="#E74C3C"), overwrites=public_readonly(*security_read)),
            T("ch_patrouilles", "rapports-de-patrouille", "Rapports des agents de sécurité.", overwrites=public_readonly(*security_read)),
            T("ch_mtf", "operations-mtf", "Opérations des équipes mobiles.", overwrites=staff_only(*E(security_read, "role_mtf"))),
        ]),
        C("cat_recherche", "DÉPARTEMENT DE LA RECHERCHE", [
            T("ch_laboratoires", "laboratoires", "Coordination des expériences.", content=M("info", "🔬 Laboratoires", "Avant tout test : demande d'autorisation, protocole validé, salle sécurisée et Classe-D assignés. Aucun test sans validation d'un Chercheur senior.", color="#2E86C1"), overwrites=public_readonly(*research_read)),
            T("ch_protocoles", "protocoles-de-test", "Protocoles et résultats des tests.", overwrites=public_readonly(*research_read)),
        ]),
        C("cat_classe_d", "ZONE CLASSE-D", [
            T("ch_dortoirs", "dortoirs", "Quartiers des Classe-D."),
            T("ch_couloirs", "couloirs", "Échanges RP des Classe-D (surveillance active)."),
            V("ch_vocal_d", "Cellule commune", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_recrutement", "RECRUTEMENT", [
            T("ch_recrutement", "recrutement", "Postes ouverts et procédure.", content=M("info", "🎯 Rejoindre le personnel", "Postes ouverts : Chercheur, Agent de sécurité, Agent MTF, Classe-D.\n\nDépose ta candidature dans **#candidatures** et attends la convocation d'un recruteur.", color="#C0392B"), overwrites=public_readonly(*recruteurs)),
            T("ch_candidatures", "candidatures", "Dépose ta candidature.", content=M("ticket_panel", "", "", ticket_key="ticket_recrutement"), overwrites=public_readonly(*recruteurs)),
        ]),
        C("cat_support", "INCIDENTS & SUPPORT", [
            T("ch_incident", "signaler-un-incident", "Rapport d'incident.", content=M("info", "🚨 Signalements", "Brèche de confinement, abus de pouvoir ou infraction au protocole : ouvre un rapport ci-dessous.", color="#E74C3C"), overwrites=public_readonly(*staff)),
            T("ch_rapport", "rapport-d-incident", "Dépose un rapport d'incident.", content=M("ticket_panel", "", "", ticket_key="ticket_rapport"), overwrites=public_readonly(*staff)),
            T("ch_support", "support", "Assistance technique.", content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_staff", "CONSEIL O5 & STAFF", [
            T("ch_conseil_o5", "conseil-o5", "Décisions du Conseil O5.", overwrites=staff_only(*o5_zone)),
            T("ch_staff", "staff", "Coordination de l'équipe.", overwrites=staff_only(*staff)),
            T("ch_logs", "logs-moderation", "Journal de modération.", content=M("info", "📋 Journal de modération", "Ce salon reçoit automatiquement les logs du bot : messages supprimés, avertissements, tickets et arrivées.", color="#6F7887"), overwrites=staff_only(*staff)),
            V("ch_vocal_o5", "Canal sécurisé O5", overwrites=staff_only(*o5_zone, write_keys=[])),
        ], overwrites=staff_only(*o5_zone, write_keys=[])),
    ]
    return assemble(
        template_id="scp_rp",
        name="Fondation SCP — SCP RP",
        description="Serveur SCP RP : Classe-D, chercheurs, sécurité, MTF, Conseil O5, protocoles de confinement et rapports d'incident.",
        roles=roles, categories=cats, ticket_systems=[ts_recrutement, ts_rapport, ts_support],
        welcome=WELCOME("ch_accueil", "Affectation confirmée, {{user}}", welcome_msg, color="#C0392B"),
        auto_messages=[
            AUTO("reglement", "⬛ Le règlement est disponible dans **#regles**.", channels=["ch_general", "ch_hrp"]),
            AUTO("breche", "🚨 En cas de brèche, confine-toi et suis les consignes de **#alertes-de-confinement**.", channels=["ch_general", "ch_hrp"]),
            AUTO("candidature", "🎯 Postes ouverts : consulte **#recrutement** puis **#candidatures**.", channels=["ch_general", "ch_hrp"]),
            AUTO("incident", "🚨 Pour signaler un incident, ouvre un rapport dans **#rapport-d-incident**.", channels=["ch_general", "ch_hrp"]),
        ],
        moderation=MODERATION(
            words=["connard", "salope", "fdp", "ntm", "pute"], log_channel="ch_logs",
            warn_message="⚠️ {user}, message supprimé : langage interdit (protocole).",
            sanctions=[SANCTION("insulte", "mute", 60), SANCTION("spam", "warn"), SANCTION("publicite", "kick"), SANCTION("contenu illégal", "ban")],
        ),
        everyone_permissions=EVERYONE_BASE,
        notes=[
            "Le bot doit être au-dessus du rôle « Administrateur » pour gérer la hiérarchie.",
            "Activez les intents « Server Members » et « Message Content » dans le portail développeur Discord pour les tickets et la modération.",
        ],
    )
