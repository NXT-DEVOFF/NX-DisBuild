"""Modèle « Gendarmerie RP » — brigade, école de gendarmerie, unités spécialisées, main courante."""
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
    graded = ["role_adjudant", "role_major", "role_officier", "role_commandant", "role_admin", "role_fondateur"]
    command = ["role_officier", "role_commandant", "role_admin", "role_fondateur"]
    enquete = ["role_gendarme_chef", "role_adjudant", "role_major", "role_officier", "role_commandant", "role_admin", "role_fondateur"]
    roles = [
        R("role_gendarme_eleve", "Gendarme élève", "#7F8C8D", P_MEMBER, hoist=True, desc="Élève gendarme en formation à l'école."),
        R("role_gendarme", "Gendarme", "#5D6D7E", P_MEMBER, hoist=True, desc="Gendarme de brigade."),
        R("role_gendarme_chef", "Gendarme chef", "#34495E", E(P_MEMBER, "pin_messages"), hoist=True, desc="Gendarme confirmé, référent de patrouille."),
        R("role_adjudant", "Adjudant", "#2471A3", E(P_MEMBER, "pin_messages", "create_public_threads"), hoist=True, mentionable=True, desc="Encadre les gendarmes de la brigade."),
        R("role_major", "Major", "#1F618D", E(P_MEMBER, "pin_messages", "manage_messages"), hoist=True, mentionable=True, desc="Adjoint au commandant de brigade."),
        R("role_officier", "Officier de gendarmerie", "#B7950B", P_MOD, hoist=True, mentionable=True, desc="Officier, commandement des opérations."),
        R("role_commandant", "Commandant", "#D4AF37", P_ADMIN_NO_BAN, hoist=True, mentionable=True, desc="Commandant du groupement de gendarmerie."),
        R("role_moderateur", "Modérateur", "#9B59B6", P_MOD, hoist=True, desc="Modération du serveur."),
        R("role_admin", "Administrateur", "#8E44AD", P_ADMIN, hoist=True, desc="Gestion du serveur."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Propriétaire du serveur."),
        R("role_psig", "PSIG", "#2E4053", (), mentionable=True, desc="Peloton de surveillance et d'intervention de la gendarmerie."),
        R("role_gendarmie_mobile", "Gendarmerie mobile", "#566573", (), mentionable=True, desc="Maintien de l'ordre et renforts."),
        R("role_bri", "Brigade de recherches", "#6C3483", (), mentionable=True, desc="Investigations judiciaires."),
    ]

    regles = """
**🛡️ RÈGLEMENT — {{server}}**

**1. Valeurs de la gendarmerie**
• Discipline, respect et exemplarité en toutes circonstances.
• Les insultes, provocations et propos discriminatoires sont interdits.
• Le HRP se pratique uniquement dans les salons dédiés.

**2. Service et rôle-play**
• Le gendarme agit dans le cadre légal : contrôle, interpellation, garde à vue, procès-verbal.
• Le port de l'uniforme et le salut aux supérieurs sont attendus en service.
• Freekill, corruption, metagaming et fail RP sont sanctionnés.
• Toute saisie ou arrestation doit être consignée dans **#proces-verbaux**.

**3. Disponibilité**
• Prévenir en cas d'absence via **#absences**.
• Les patrouilles se font idéalement en binôme.

**4. Sanctions**
• Rappel à l'ordre, arrêt de service, mutation disciplinaire, exclusion ou bannissement.
• Contestations uniquement par ticket auprès du commandement.

*En intégrant {{server}}, vous rejoignez une brigade d'élite : honneur et discipline.*
"""
    welcome_msg = """
Bienvenue {{user}} ! 🛡️

Tu rejoins **{{server}}**, la brigade de gendarmerie RP.
1. Lis le **#regles**
2. Présente-toi dans **#presentation**
3. Dépose ta candidature dans **#candidatures-gendarmerie**

Bonne garde à vous !
"""
    ts_candidature = TS(
        "ticket_candidature", "application", "Candidature gendarmerie",
        title="🎯 Candidature — École de gendarmerie",
        description="**Rejoignez la gendarmerie de {{server}} !**\n\nDéposez votre dossier ci-dessous. Un gradé vous convoquera pour l'entretien et les épreuves (droit, procédure, tir).\n\nSpécialités : Brigade territoriale, PSIG, Gendarmerie mobile, Brigade de recherches.",
        support_roles=graded,
        category_name="CANDIDATURES — TICKETS", color="#34495E", button_label="Déposer ma candidature", emoji="🎯",
        welcome="Bienvenue {{user}} dans ton salon de candidature. Un gradé va te répondre rapidement.",
        questions=["Nom et prénom RP ?", "Âge et expérience en gendarmerie RP ?", "Quelle spécialité vises-tu ?", "Quelles sont tes disponibilités ?"],
    )
    ts_main_courante = TS(
        "ticket_main_courante", "report", "Main courante",
        title="📓 Main courante — Déclaration",
        description="Déclarez un incident, une plainte ou un dépôt de plainte. La main courante est transmise directement au commandement de la brigade.",
        support_roles=command + ["role_moderateur"],
        category_name="MAIN COURANTE — TICKETS", color="#E67E22", button_label="Rédiger une déclaration", emoji="📓",
        welcome="Ta déclaration est enregistrée, {{user}}. Un gradé va prendre ta déposition.",
        questions=["Es-tu témoin, victime ou mis en cause ?", "Raconte les faits précisément.", "Joins tes preuves si tu en as."],
    )
    ts_support = TS(
        "ticket_support", "support", "Support",
        title="🛠️ Support — Besoin d'aide ?",
        description="Question, problème technique ou demande particulière : ouvre un ticket, l'équipe te répondra dès que possible.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#3498DB", button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, décris ta demande et un membre du staff te répondra.",
        questions=["Décris ta demande."],
    )
    cats = [
        C("cat_information", "INFORMATIONS", [
            T("ch_regles", "regles", "Règlement de la gendarmerie RP.", content=M("rules", "🛡️ Règlement de {{server}}", regles, color="#34495E"), overwrites=public_readonly(*staff)),
            T("ch_communiques", "communiques", "Communiqués officiels du commandement.", content=M("announcement", "📢 Communiqué du commandement", "**{{server}} — Groupement de gendarmerie**\n\nLa brigade est opérationnelle ! Retrouvez ici les communiqués : prises de service, opérations, mutations et cérémonies.\n\nCandidatures ouvertes dans **#candidatures-gendarmerie**.", color="#34495E"), overwrites=public_readonly(*staff)),
            T("ch_bienvenue", "bienvenue", "Accueil des nouveaux membres.", content=M("welcome", "👋 Bienvenue à la brigade", "Présentez-vous dans **#presentation** et prenez connaissance du **#regles**.", color="#34495E"), overwrites=public_readonly(*staff)),
            T("ch_presentation", "presentation", "Présentation des nouveaux gendarmes."),
        ]),
        C("cat_brigade", "BRIGADE", [
            T("ch_ordre_service", "ordre-de-service", "Ordres de service quotidiens.", content=M("info", "📋 Ordre de service", "Chaque prise de service précise : secteur, binôme, véhicule, missions prioritaires et consignes particulières.", color="#34495E"), overwrites=public_readonly(*graded)),
            T("ch_proces_verbaux", "proces-verbaux", "Procès-verbaux et rapports.", content=M("info", "📝 Procès-verbaux", "Tout contrôle, interpellation ou saisie doit faire l'objet d'un procès-verbal : identité, motif, heure, agents, décision.", color="#34495E"), overwrites=public_readonly(*enquete)),
            T("ch_absences", "absences", "Signalez vos absences et disponibilités."),
            T("ch_infractions", "bareme-infractions", "Barème des infractions et amendes.", content=M("info", "⚖️ Barème des infractions", "• Excès de vitesse : 90 €\n• Refus d'obtempérer : 150 € + garde à vue\n• Conduite en état d'ivresse : 300 € + suspension\n• Agression : interpellation immédiate\n• Récidive : peine renforcée", color="#34495E"), overwrites=public_readonly(*graded)),
        ]),
        C("cat_communication", "COMMUNICATION", [
            T("ch_general", "brigade-general", "Discussion générale."),
            T("ch_hrp", "hrp", "Discussions hors rôle-play."),
            T("ch_suggestions", "suggestions", "Proposez vos idées.", slowmode=30),
            T("ch_entraide", "entraide", "Aide technique et questions diverses."),
            V("ch_vocal_brigade", "Vocal Brigade", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_ops", "Canal Opérations", user_limit=25, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_ceremonie", "Salle de cérémonie", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_recrutement", "RECRUTEMENT", [
            T("ch_ecole", "ecole-de-gendarmerie", "Présentation de l'école et des épreuves.", content=M("info", "🎓 École de gendarmerie", "**Épreuves d'admission** : culture juridique, procédure pénale, épreuve sportive, tir, entretien de motivation.\n\nLa formation dure 3 sessions. À l'issue, vous recevez votre affectation.", color="#34495E"), overwrites=public_readonly(*graded)),
            T("ch_candidatures", "candidatures-gendarmerie", "Dépose ta candidature.", content=M("ticket_panel", "", "", ticket_key="ticket_candidature"), overwrites=public_readonly(*graded)),
            T("ch_resultats", "resultats-admission", "Résultats d'admission.", overwrites=public_readonly(*graded)),
        ]),
        C("cat_specialites", "UNITÉS SPÉCIALISÉES", [
            T("ch_psig", "psig", "Peloton de surveillance et d'intervention.", content=M("info", "🚔 PSIG", "Le PSIG intervient en renfort sur les missions à risque : prise d'otages, forcenés, sécurisation d'événements.", color="#2E4053")),
            T("ch_mobile", "gendarmerie-mobile", "Maintien de l'ordre.", content=M("info", "🛡️ Gendarmerie mobile", "Unités de maintien de l'ordre, quadrillages et renforts lors des manifestations.", color="#566573")),
            T("ch_br", "brigade-de-recherches", "Investigations judiciaires.", content=M("info", "🔎 Brigade de recherches", "Enquêtes judiciaires, auditions, perquisitions et coordination avec la police scientifique.", color="#6C3483")),
        ]),
        C("cat_support", "MAIN COURANTE & SUPPORT", [
            T("ch_aide", "aide", "Centre d'aide de la brigade.", content=M("info", "🛠️ Besoin d'aide ?", "• **Déclaration, plainte ou incident** → utilise **#main-courante**.\n• **Question technique ou administrative** → ouvre un ticket dans **#ouvrir-un-ticket**.", color="#3498DB"), overwrites=public_readonly(*staff)),
            T("ch_main_courante", "main-courante", "Déclaration en ligne.", content=M("ticket_panel", "", "", ticket_key="ticket_main_courante"), overwrites=public_readonly(*staff)),
            T("ch_support", "ouvrir-un-ticket", "Support et aide.", content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_staff", "COMMANDEMENT & STAFF", [
            T("ch_staff", "commandement", "Coordination du commandement.", overwrites=staff_only(*staff)),
            T("ch_discipline", "conseil-discipline", "Suivi disciplinaire.", overwrites=staff_only(*staff)),
            T("ch_logs", "logs-moderation", "Journal de modération.", content=M("info", "📋 Journal de modération", "Ce salon reçoit automatiquement les logs du bot : messages supprimés, avertissements, tickets et arrivées.", color="#6F7887"), overwrites=staff_only(*staff)),
            V("ch_vocal_staff", "Vocal Commandement", overwrites=staff_only(*staff, write_keys=[])),
        ], overwrites=staff_only(*staff, write_keys=[])),
    ]
    return assemble(
        template_id="gendarmerie_rp",
        name="Gendarmerie Nationale — Gendarmerie RP",
        description="Serveur Gendarmerie RP : brigade, école de gendarmerie, PSIG, gendarmerie mobile, brigade de recherches, main courante et discipline.",
        roles=roles, categories=cats, ticket_systems=[ts_candidature, ts_main_courante, ts_support],
        welcome=WELCOME("ch_bienvenue", "Bienvenue dans la brigade, {{user}} !", welcome_msg, color="#34495E"),
        auto_messages=[
            AUTO("reglement", "📜 Règlement disponible dans **#regles**.", channels=["ch_general", "ch_hrp"]),
            AUTO("candidature", "🎓 Pour rejoindre la gendarmerie : **#candidatures-gendarmerie**.", channels=["ch_general", "ch_hrp"]),
            AUTO("absence", "📅 Signale ton absence dans **#absences**.", channels=["ch_general", "ch_hrp"]),
            AUTO("main courante", "📓 Pour une déclaration ou une plainte, utilise **#main-courante**.", channels=["ch_general", "ch_entraide"]),
        ],
        moderation=MODERATION(
            words=["connard", "salope", "fdp", "ntm", "pute"], log_channel="ch_logs",
            warn_message="⚠️ {user}, message supprimé : langage interdit.",
            sanctions=[SANCTION("insulte", "mute", 60), SANCTION("spam", "warn"), SANCTION("publicite", "kick"), SANCTION("contenu illégal", "ban")],
        ),
        everyone_permissions=EVERYONE_BASE,
        notes=[
            "Le bot doit être au-dessus du rôle « Administrateur » pour gérer la hiérarchie.",
            "Activez les intents « Server Members » et « Message Content » dans le portail développeur Discord pour les tickets et la modération.",
        ],
    )
