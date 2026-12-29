"""Modèle « Serveur professionnel » — organisation, pôles de travail, direction."""
from __future__ import annotations

from templates.builders import (
    AUTO, C, E, M, MODERATION, OW, P_ADMIN, P_ADMIN_NO_BAN, P_FOUNDER, P_MEMBER, P_MOD,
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
    direction = ["role_direction", "role_admin", "role_fondateur"]
    staff = ["role_moderateur", *direction]
    all_lead = [*staff, "role_chef_pole"]
    roles = [
        R("role_invite", "Invité", "#95A5A6", (), hoist=True, desc="Visiteur invité sur le serveur."),
        R("role_membre", "Membre", "#99AAB5", P_MEMBER, hoist=True, desc="Membre de l'organisation."),
        R("role_collaborateur", "Collaborateur", "#39C5CF", E(P_MEMBER, "create_public_threads"), hoist=True, desc="Collaborateur actif sur les projets."),
        R("role_chef_pole", "Chef de pôle", "#1ABC9C", E(P_MEMBER, "create_public_threads", "pin_messages", "mention_everyone", "manage_messages", "manage_threads"), hoist=True, mentionable=True, desc="Responsable d'un pôle de travail."),
        R("role_direction", "Direction", "#D4AF37", E(P_ADMIN_NO_BAN), hoist=True, mentionable=True, desc="Membres de la direction générale."),
        R("role_moderateur", "Modérateur", "#3498DB", P_MOD, hoist=True, desc="Modération et animation du serveur."),
        R("role_admin", "Administrateur", "#5865F2", P_ADMIN, hoist=True, desc="Administration du serveur."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Fondateur de l'organisation."),
        R("role_pole_technique", "Pôle Technique", "#3498DB", (), mentionable=True, desc="Équipe technique : développement, infrastructure, outils."),
        R("role_pole_commercial", "Pôle Commercial", "#E67E22", (), mentionable=True, desc="Équipe commerciale : clients, ventes, partenariats."),
        R("role_pole_communication", "Pôle Communication", "#9B59B6", (), mentionable=True, desc="Équipe communication : contenus, réseaux, image de marque."),
        R("role_pole_rh", "Pôle RH", "#E91E63", (), mentionable=True, desc="Équipe ressources humaines : recrutement, intégration, suivi."),
    ]

    charte = """
**📘 CHARTE PROFESSIONNELLE — {{server}}**

**1. Respect et professionnalisme**
• Chaque membre adopte un ton courtois, constructif et professionnel dans tous les salons.
• Les propos discriminatoires, les insultes et le harcèlement entraînent une exclusion immédiate.
• Les désaccords se règlent en réunion ou en message privé, jamais par conflit public.

**2. Confidentialité**
• Les informations échangées dans les salons privés (pôles, direction, clients) sont strictement confidentielles.
• Toute diffusion externe de documents, données ou échanges internes est interdite sans accord écrit de la direction.

**3. Organisation du travail**
• Chaque pôle travaille dans son salon dédié et rend compte de son avancement chaque semaine.
• Les demandes internes passent par **#demandes** ; les demandes urgentes par **#support**.
• Les réunions se tiennent dans le vocal **Réunion** ; les comptes rendus sont publiés dans **#annonces-direction**.

**4. Ponctualité et engagement**
• Respectez les délais annoncés et prévenez votre chef de pôle en cas d'indisponibilité.
• L'usage des outils internes se limite aux besoins professionnels.

**5. Sanctions**
• Rappel à l'ordre, avertissement, retrait de pôle, exclusion ou bannissement selon la gravité.
• Tout manquement grave à la confidentialité est passible d'exclusion définitive.

*En rejoignant {{server}}, vous acceptez cette charte et vous engagez à la faire respecter.*
"""
    welcome_msg = """
Bienvenue dans l'organisation, {{user}} ! 📘

Tu viens de rejoindre **{{server}}**.
Pour prendre tes marques :
1. Lis la **#charte**
2. Présente-toi dans **#presentation** (poste, pôle, disponibilités)
3. Consulte **#organigramme** et **#documents**
4. Rejoins le vocal **Réunion** pour ta séance d'intégration

Bienvenue dans l'équipe !
"""
    ts_demande = TS(
        "ticket_demande", "admin", "Demande interne",
        title="📨 Demande interne — Direction", description="**Besoin d'une validation, d'une ressource ou d'une décision de la direction ?**\n\nOuvre une demande ci-dessous : validez le pôle concerné, décrivez précisément la demande et l'échéance souhaitée. La direction te répondra dans ce salon.",
        support_roles=direction, category_name="DEMANDES — TICKETS", color="#39C5CF", button_label="Ouvrir une demande", emoji="📨",
        welcome="Bonjour {{user}}, ta demande est enregistrée. La direction va l'étudier et te répondre ici.",
        questions=["Quel pôle es-tu ?", "Décris précisément ta demande et son objectif.", "Quelle est l'échéance souhaitée ?"],
    )
    ts_support = TS(
        "ticket_support", "support", "Support interne",
        title="🛠️ Support — Assistance", description="Problème d'accès, anomalie technique ou question sur les outils internes : ouvre un ticket, l'équipe support te répondra rapidement.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#3498DB", button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, merci d'avoir ouvert un ticket. Décris ton problème (outil concerné, message d'erreur, captures).",
        questions=["Quel outil ou salon est concerné ?", "Décris le problème rencontré."],
    )
    cats = [
        C("cat_accueil", "ACCUEIL", [
            T("ch_charte", "charte", "Charte professionnelle de l'organisation.", content=M("rules", "📘 Charte de {{server}}", charte, color="#39C5CF"), overwrites=public_readonly(*all_lead)),
            T("ch_annonces", "annonces", "Annonces officielles de l'organisation.", content=M("announcement", "📢 Bienvenue sur {{server}}", "**{{server}} — Espace de travail officiel**\n\nRetrouvez ici les annonces générales : arrivées, évolutions de l'organisation, événements internes et rappels importants.\n\nLes annonces de la direction sont publiées dans **#annonces-direction**.\n\n*— La Direction*", color="#39C5CF"), overwrites=public_readonly(*direction)),
            T("ch_bienvenue", "bienvenue", "Message d'accueil des nouveaux membres.", content=M("welcome", "👋 Bienvenue dans l'organisation", "Nouveaux membres : lisez la **#charte**, présentez-vous dans **#presentation** et consultez **#organigramme**.", color="#39C5CF"), overwrites=public_readonly(*all_lead)),
            T("ch_presentation", "presentation", "Présente-toi : poste, pôle, expérience, disponibilités.", overwrites=[
                OW("@everyone", allow=E(STAFF_ALLOW, "create_public_threads")),
                OW("role_fondateur", allow=STAFF_ALLOW), OW("role_admin", allow=STAFF_ALLOW),
                OW("role_direction", allow=STAFF_ALLOW), OW("role_moderateur", allow=STAFF_ALLOW),
            ]),
        ]),
        C("cat_organisation", "ORGANISATION", [
            T("ch_annonces_direction", "annonces-direction", "Décisions et comptes rendus de la direction.", content=M("info", "🏛️ Communications de la direction", "Décisions stratégiques, comptes rendus de réunion, nominations et objectifs trimestriels sont publiés ici par la direction.", color="#D4AF37"), overwrites=public_readonly(*direction)),
            T("ch_presentation_organisation", "presentation-organisation", "Présentation de l'organisation, de ses missions et de ses valeurs.", content=M("info", "🏢 Qui sommes-nous ?", "**Notre mission** : concevoir et livrer des projets utiles, avec exigence et bienveillance.\n\n**Nos valeurs** : professionnalisme, transparence, entraide et confidentialité.\n\n**Nos pôles** : Technique, Commercial, Communication et Ressources Humaines.", color="#39C5CF"), overwrites=public_readonly(*direction)),
            T("ch_organigramme", "organigramme", "Organigramme et répartition des rôles.", content=M("info", "🗂️ Organigramme", "**Direction**\n• Direction générale : pilotage et décisions\n• Secrétariat : coordination et comptes rendus\n\n**Pôles**\n• Technique : développement, infrastructure, outils\n• Commercial : clients, offres, partenariats\n• Communication : contenus, réseaux sociaux, image\n• RH : recrutement, intégration, suivi des équipes", color="#39C5CF"), overwrites=public_readonly(*direction)),
            T("ch_questions_direction", "questions-direction", "Pose tes questions à la direction (réponse en réunion ou ici).", slowmode=60, overwrites=[OW("@everyone", allow=STAFF_ALLOW)]),
            V("ch_vocal_reunion", "Réunion", user_limit=50, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_travail", "Salon de travail", user_limit=8, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_poles", "PÔLES DE TRAVAIL", [
            T("ch_pole_technique", "pole-technique", "Espace de travail du pôle Technique.", content=M("info", "💻 Pôle Technique", "Suivi des développements, incidents techniques, documentation et revues de code. Chaque tâche fait l'objet d'un message dans ce salon.", color="#3498DB"), overwrites=staff_only("role_pole_technique", "role_chef_pole", *staff)),
            T("ch_pole_commercial", "pole-commercial", "Espace de travail du pôle Commercial.", content=M("info", "💼 Pôle Commercial", "Suivi des clients, propositions commerciales, partenariats et objectifs de vente.", color="#E67E22"), overwrites=staff_only("role_pole_commercial", "role_chef_pole", *staff)),
            T("ch_pole_communication", "pole-communication", "Espace de travail du pôle Communication.", content=M("info", "📣 Pôle Communication", "Calendrier éditorial, publications, supports visuels et relations publiques.", color="#9B59B6"), overwrites=staff_only("role_pole_communication", "role_chef_pole", *staff)),
            T("ch_pole_rh", "pole-rh", "Espace de travail du pôle RH.", content=M("info", "🤝 Pôle RH", "Recrutements, intégrations, entretiens et suivi du bien-être des équipes.", color="#E91E63"), overwrites=staff_only("role_pole_rh", "role_chef_pole", *staff)),
        ], overwrites=staff_only(*all_lead, write_keys=[*staff, "role_chef_pole"])),
        C("cat_ressources", "RESSOURCES", [
            T("ch_documents", "documents", "Documents de référence de l'organisation.", content=M("info", "📁 Documents de référence", "Retrouvez ici les documents officiels : procédures internes, modèles de contrat, guides d'utilisation des outils et politiques de confidentialité.\n\nLes documents sont en lecture seule ; les mises à jour sont annoncées par la direction.", color="#39C5CF"), overwrites=public_readonly(*all_lead)),
            T("ch_modeles", "modeles", "Modèles de documents à réutiliser (comptes rendus, propositions, devis).", overwrites=public_readonly(*all_lead)),
            T("ch_veille", "veille", "Veille sectorielle et bonnes pratiques partagées.", slowmode=60, overwrites=public_readonly(*all_lead)),
        ]),
        C("cat_demandes", "DEMANDES & SUPPORT", [
            T("ch_demandes", "demandes", "Ouvre une demande interne auprès de la direction.", content=M("ticket_panel", "", "", ticket_key="ticket_demande"), overwrites=public_readonly(*direction)),
            T("ch_support", "support", "Ouvre un ticket auprès du support interne.", content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
            T("ch_faq", "faq", "Questions fréquentes sur le fonctionnement interne.", content=M("info", "❓ FAQ interne", "**Comment rejoindre un pôle ?** Demande à ton chef de pôle ou ouvre une demande dans **#demandes**.\n**Comment obtenir un accès ?** Le pôle Technique crée les accès après validation de la direction.\n**Comment organiser une réunion ?** Réserve le vocal **Réunion** et annonce l'ordre du jour dans le salon de ton pôle.", color="#39C5CF"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_direction", "DIRECTION", [
            T("ch_direction", "direction", "Salon privé de la direction.", overwrites=staff_only(*direction)),
            T("ch_logs", "logs-direction", "Journal automatique des actions du serveur.", content=M("info", "📋 Journal des opérations", "Ce salon reçoit automatiquement les logs du bot : messages supprimés, avertissements, tickets et arrivées.", color="#6F7887"), overwrites=staff_only(*direction)),
            V("ch_vocal_direction", "Vocal Direction", overwrites=staff_only(*direction, write_keys=[])),
        ], overwrites=staff_only(*direction, write_keys=[])),
    ]
    return assemble(
        template_id="professional",
        name="Organisation — Serveur professionnel",
        description="Serveur professionnel pour entreprise, agence ou association : charte, annonces, organigramme, pôles de travail privés, ressources, demandes internes et direction.",
        roles=roles, categories=cats,
        ticket_systems=[ts_demande, ts_support],
        welcome=WELCOME("ch_bienvenue", "Bienvenue dans l'organisation, {{user}} !", welcome_msg, color="#39C5CF"),
        auto_messages=[
            AUTO("charte", "📘 La charte professionnelle se trouve dans **#charte**. Merci de la lire attentivement.", channels=["ch_presentation", "ch_questions_direction"]),
            AUTO("reunion", "🗓️ Pour planifier une réunion : réserve le vocal **Réunion** et publie l'ordre du jour dans le salon de ton pôle.", channels=["ch_questions_direction", "ch_presentation"]),
            AUTO("demande", "📨 Toute demande interne passe par **#demandes** ; pour un incident technique, utilise **#support**.", channels=["ch_questions_direction", "ch_presentation"]),
            AUTO("document", "📁 Les documents officiels sont disponibles dans **#documents** et les modèles dans **#modeles**.", channels=["ch_questions_direction"]),
        ],
        moderation=MODERATION(
            words=["connard", "salope", "fdp", "ntm", "pute"], log_channel="ch_logs",
            warn_message="⚠️ {user}, message supprimé : le ton employé n'est pas conforme à la charte professionnelle.",
            sanctions=[SANCTION("insulte", "mute", 120), SANCTION("spam", "warn"), SANCTION("publicite", "kick"), SANCTION("divulgation confidentielle", "ban")],
        ),
        everyone_permissions=EVERYONE_BASE,
        notes=[
            "Le bot doit être placé au-dessus du rôle « Administrateur » pour gérer les rôles et les salons privés des pôles.",
            "Attribuez les rôles de pôle (Pôle Technique, Commercial, Communication, RH) aux collaborateurs concernés : ils ouvrent l'accès aux salons privés correspondants.",
        ],
    )
