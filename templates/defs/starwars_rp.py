"""Modèle « Star Wars RP » — Ordre Jedi, Empire galactique et Bordure extérieure."""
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
    staff = ["role_moderateur", "role_admin", "role_fondateur"]
    jedi_support = ["role_chevalier_jedi", "role_maitre_jedi", "role_conseil_jedi", "role_admin", "role_fondateur"]
    empire_support = ["role_officier", "role_amiral", "role_grand_amiral", "role_admin", "role_fondateur"]
    empire_staff = ["role_officier", "role_amiral", "role_grand_amiral"] + staff
    jedi_lead = ["role_maitre_jedi", "role_conseil_jedi"] + staff

    roles = [
        R("role_padawan", "Padawan", "#5DADE2", P_MEMBER, hoist=True, desc="Apprenti Jedi en formation auprès d'un Maître."),
        R("role_chevalier_jedi", "Chevalier Jedi", "#2E86C1", E(P_MEMBER, "pin_messages"), hoist=True, mentionable=True, desc="Jedi confirmé, gardien de la paix galactique."),
        R("role_maitre_jedi", "Maître Jedi", "#1F618D", E(P_MEMBER, "pin_messages", "create_public_threads", "mention_everyone"), hoist=True, mentionable=True, desc="Maître formant les Padawans et siégeant au Conseil."),
        R("role_conseil_jedi", "Conseil Jedi", "#D4AF37", P_ADMIN_NO_BAN, hoist=True, mentionable=True, desc="Membre du Conseil Jedi, autorité suprême de l'Ordre."),
        R("role_recrue", "Recrue impériale", "#7F8C8D", P_MEMBER, hoist=True, desc="Nouvelle recrue des forces impériales."),
        R("role_soldat", "Soldat impérial", "#566573", E(P_MEMBER, "pin_messages"), hoist=True, desc="Soldat de l'Armée impériale."),
        R("role_officier", "Officier impérial", "#34495E", E(P_MEMBER, "pin_messages", "create_public_threads", "mention_everyone"), hoist=True, mentionable=True, desc="Officier commandant un détachement."),
        R("role_amiral", "Amiral", "#1B2631", P_MOD, hoist=True, mentionable=True, desc="Commandant d'une flotte impériale."),
        R("role_grand_amiral", "Grand Amiral", "#B7950B", P_ADMIN_NO_BAN, hoist=True, mentionable=True, desc="Commandement suprême des forces impériales."),
        R("role_chasseur_prime", "Chasseur de primes", "#A04000", (), mentionable=True, desc="Mercenaire indépendant travaillant pour le plus offrant."),
        R("role_contrebandier", "Contrebandier", "#7D6608", (), mentionable=True, desc="Smuggler de la Bordure extérieure."),
        R("role_moderateur", "Modérateur", "#9B59B6", P_MOD, hoist=True, desc="Modération du serveur."),
        R("role_admin", "Administrateur", "#8E44AD", P_ADMIN, hoist=True, desc="Gestion du serveur."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Propriétaire du serveur."),
    ]

    regles = """
**⭐ RÈGLEMENT OFFICIEL — {{server}}**

**1. Ordre et respect**
• Respectez tous les joueurs et le staff, quel que soit votre camp.
• Les insultes, provocations et propos discriminatoires sont interdits.
• Le HRP se pratique uniquement dans le salon **#hrp**.

**2. Rôle-play galactique**
• Incarnez votre personnage : Jedi, soldat impérial, contrebandier ou chasseur de primes.
• Les duels au sabre laser respectent la charte du serveur : pas de godmod, pas de one-shot.
• Le freekill, le metagaming, le powergaming et le fail RP sont sanctionnés.
• Les ordres de votre hiérarchie (Ordre Jedi ou Empire) sont exécutés en RP.

**3. Forces en présence**
• L'Empire et les forces de l'Ordre peuvent s'affronter lors des événements organisés par le staff.
• Les neutres (contrebandiers, chasseurs de primes) doivent être respectés dans leurs contrats.

**4. Sanctions**
• Avertissement, méditation forcée (mute), exil (expulsion) ou bannissement selon la gravité.
• Toute contestation se fait par ticket auprès du Conseil.

*Que la Force soit avec vous.*
"""
    welcome_msg = """
Bienvenue {{user}} ! ⭐

Tu entres dans **{{server}}**, la galaxie Star Wars RP.
1. Lis le **#regles**
2. Présente-toi dans **#presentation**
3. Rejoins un camp : **#candidatures-jedi** ou **#candidatures-empire**.

*Que la Force soit avec toi.*
"""
    ts_jedi = TS(
        "ticket_jedi", "application", "Candidature Jedi",
        title="⭐ Candidature — Ordre Jedi",
        description="**Rejoignez l'Ordre Jedi de {{server}} !**\n\nDéposez votre candidature ci-dessous. Un Maître Jedi évaluera votre sensibilité à la Force, votre sang-froid, votre discipline et votre connaissance de l'Ordre.",
        support_roles=jedi_support, category_name="ORDRES JEDI — TICKETS", color="#2E86C1",
        button_label="Déposer ma candidature Jedi", emoji="⭐",
        welcome="Que la Force soit avec toi, {{user}}. Un Maître va examiner ta candidature.",
        questions=["Quel est ton nom RP ?", "Pourquoi veux-tu rejoindre l'Ordre Jedi ?", "Connais-tu le code Jedi ?", "Quelles sont tes disponibilités ?"],
    )
    ts_empire = TS(
        "ticket_empire", "application", "Engagement impérial",
        title="⚔️ Engagement — Forces impériales",
        description="**Engagez-vous dans les forces de l'Empire !**\n\nChoisissez votre affectation : Armée impériale, Flotte, Stormtrooper ou Académie des officiers. Un officier vous convoquera pour votre incorporation.",
        support_roles=empire_support, category_name="EMPIRE — TICKETS", color="#566573",
        button_label="M'engager dans l'Empire", emoji="⚔️",
        welcome="Engagement enregistré, {{user}}. Un officier va te recevoir pour ton affectation.",
        questions=["Quel est ton nom RP ?", "Quelle affectation vises-tu (Armée, Flotte, Stormtrooper, Officier) ?", "Quel est ton niveau d'expérience ?"],
    )
    ts_support = TS(
        "ticket_support", "support", "Support",
        title="🛠️ Support — Assistance",
        description="Un problème technique, une question ou une demande particulière ? Ouvre un ticket : l'équipe te répondra dès que possible.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#3498DB",
        button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, décris ta demande et un membre du staff te répondra rapidement.",
        questions=["Décris ta demande."],
    )

    cats = [
        C("cat_information", "INFORMATIONS", [
            T("ch_regles", "regles", "Règlement officiel du serveur Star Wars RP.",
              content=M("rules", "⭐ Règlement de {{server}}", regles, color="#D4AF37"), overwrites=public_readonly(*staff)),
            T("ch_annonces", "annonces-galactiques", "Annonces officielles et transmissions holonet.",
              content=M("announcement", "📢 Transmission holonet",
                        "**{{server}} — Transmission officielle**\n\nLa galaxie s'éveille ! Retrouvez ici les annonces : batailles à venir, nominations, nouvelles planètes et événements RP.\n\nChoisissez votre camp : **#candidatures-jedi** ou **#candidatures-empire**.\n\n*— Le Conseil galactique*",
                        color="#D4AF37"), overwrites=public_readonly(*staff)),
            T("ch_bienvenue", "bienvenue", "Accueil des nouveaux membres.",
              content=M("welcome", "👋 Bienvenue dans la galaxie",
                        "Présentez-vous dans **#presentation**, lisez le **#regles** et choisissez votre voie dans **#guide-des-camps**.",
                        color="#D4AF37"), overwrites=public_readonly(*staff)),
            T("ch_presentation", "presentation", "Présentez-vous : nom RP, camp souhaité, disponibilités.", overwrites=[
                OW("@everyone", allow=E(STAFF_ALLOW, "create_public_threads")),
                OW("role_fondateur", allow=STAFF_ALLOW), OW("role_admin", allow=STAFF_ALLOW), OW("role_moderateur", allow=STAFF_ALLOW),
            ]),
        ]),
        C("cat_republique", "RÉPUBLIQUE & ORDRE JEDI", [
            T("ch_temple", "temple-jedi", "Salon du Temple Jedi et code de l'Ordre.",
              content=M("info", "⭐ Temple Jedi",
                        "**Code Jedi**\n• Il n'y a pas d'émotion, il y a la paix.\n• Il n'y a pas d'ignorance, il y a la connaissance.\n• Il n'y a pas de passion, il y a la sérénité.\n• Il n'y a pas de chaos, il y a l'harmonie.\n• Il n'y a pas de mort, il y a la Force.\n\nLes Padawans étudient ici avant de passer l'épreuve de Chevalier.",
                        color="#2E86C1")),
            T("ch_conseil", "conseil-jedi", "Décisions et délibérations du Conseil Jedi.",
              content=M("info", "🏛️ Conseil Jedi",
                        "Le Conseil Jedi statue sur les nominations, les missions de la République et les questions de doctrine. Ses décisions sont consignées ici.",
                        color="#D4AF37"), overwrites=public_readonly(*jedi_lead)),
            T("ch_archives", "archives-jedi", "Archives, holocrons et savoirs anciens.",
              content=M("info", "📚 Archives Jedi",
                        "Holocrons, récits des anciennes guerres et techniques de méditation. Toute extraction d'archive est consignée par le bibliothécaire.",
                        color="#1F618D"), overwrites=public_readonly(*jedi_lead)),
        ]),
        C("cat_empire", "EMPIRE GALACTIQUE", [
            T("ch_etat_major_imperial", "etat-major-imperial", "Ordres de l'État-Major impérial.",
              content=M("info", "⚔️ État-Major impérial",
                        "Ordres de bataille, affectations des flottes et directives de l'Empereur. La désobéissance est passible de cour martiale.",
                        color="#566573"), overwrites=public_readonly(*empire_staff)),
            T("ch_flotte", "flotte-imperiale", "Opérations et mouvements de la flotte.",
              content=M("info", "🚀 Flotte impériale",
                        "Plans de bataille navale, secteurs patrouillés et rapports de renseignement. Réservé aux officiers et aux amiraux.",
                        color="#1B2631"), overwrites=public_readonly(*empire_staff)),
            T("ch_academie", "academie-imperiale", "Formation et examens des officiers.",
              content=M("info", "🎓 Académie impériale",
                        "Formation au commandement, tactique de flotte et doctrine impériale. Les cadets passent leur examen devant un Amiral.",
                        color="#34495E"), overwrites=public_readonly(*empire_staff)),
        ]),
        C("cat_bordure", "BORDURE EXTÉRIEURE", [
            T("ch_cantina", "cantina", "La cantina de Mos Eisley : discussions RP."),
            T("ch_primes", "avis-de-recherche", "Primes et contrats des chasseurs de primes.",
              content=M("info", "💰 Avis de recherche",
                        "Retrouvez ici les primes lancées par les contrebandiers et les guildes. Chaque contrat doit être accepté et négocié dans **#cantina**.",
                        color="#7D6608"), overwrites=public_readonly(*staff, "role_chasseur_prime")),
            T("ch_hrp", "hrp", "Discussions hors rôle-play."),
            V("ch_vocal_cantina", "Cantina vocale", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_flotte", "Pont du vaisseau", user_limit=20, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_candidatures", "REJOINDRE UN CAMP", [
            T("ch_guide_camps", "guide-des-camps", "Choisis ton camp : Ordre Jedi ou Empire.",
              content=M("info", "🧭 Choisir son camp",
                        "**⭐ Ordre Jedi** — Padawan → Chevalier → Maître → Conseil. Ouvre une candidature dans **#candidatures-jedi**.\n\n**⚔️ Empire galactique** — Recrue → Soldat → Officier → Amiral → Grand Amiral. Engage-toi dans **#candidatures-empire**.\n\n**🌌 Indépendants** — Chasseur de primes ou contrebandier : présente-toi dans **#cantina** pour te faire connaître.",
                        color="#D4AF37"), overwrites=public_readonly(*staff)),
            T("ch_candidatures_jedi", "candidatures-jedi", "Dépose ta candidature auprès de l'Ordre Jedi.",
              content=M("ticket_panel", "", "", ticket_key="ticket_jedi"), overwrites=public_readonly(*jedi_support)),
            T("ch_candidatures_empire", "candidatures-empire", "Engage-toi dans les forces impériales.",
              content=M("ticket_panel", "", "", ticket_key="ticket_empire"), overwrites=public_readonly(*empire_support)),
        ]),
        C("cat_support", "SUPPORT", [
            T("ch_aide", "aide", "Centre d'aide du serveur.",
              content=M("info", "🛠️ Besoin d'aide ?",
                        "• **Question ou problème technique** → ouvre un ticket dans **#ouvrir-un-ticket**.\n• **Candidature Jedi** → **#candidatures-jedi**.\n• **Engagement impérial** → **#candidatures-empire**.\n• **Règlement** → **#regles**.",
                        color="#3498DB"), overwrites=public_readonly(*staff)),
            T("ch_support", "ouvrir-un-ticket", "Support technique et administratif.",
              content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_staff", "STAFF", [
            T("ch_staff_general", "staff-general", "Coordination de l'équipe.", overwrites=staff_only(*staff)),
            T("ch_staff_sanctions", "sanctions-staff", "Suivi des avertissements et sanctions.", overwrites=staff_only(*staff)),
            T("ch_logs", "logs-moderation", "Journal automatique des actions de modération.",
              content=M("info", "📋 Journal de modération",
                        "Ce salon reçoit automatiquement les logs du bot : messages supprimés, avertissements, tickets et arrivées.",
                        color="#6F7887"), overwrites=staff_only(*staff)),
            V("ch_vocal_staff", "Vocal Staff", overwrites=staff_only(*staff, write_keys=[])),
        ], overwrites=staff_only(*staff, write_keys=[])),
    ]
    return assemble(
        template_id="starwars_rp",
        name="Galaxie Star Wars — Star Wars RP",
        description="Serveur Star Wars RP : Ordre Jedi, Empire galactique, Bordure extérieure, candidatures par camp et événements galactiques.",
        roles=roles, categories=cats,
        ticket_systems=[ts_jedi, ts_empire, ts_support],
        welcome=WELCOME("ch_bienvenue", "Que la Force soit avec toi, {{user}} !", welcome_msg, color="#D4AF37"),
        auto_messages=[
            AUTO("reglement", "⭐ Le règlement complet est dans **#regles**.", channels=["ch_cantina", "ch_hrp"]),
            AUTO("jedi", "⭐ Pour rejoindre l'Ordre Jedi : **#candidatures-jedi**.", channels=["ch_cantina", "ch_hrp"]),
            AUTO("empire", "⚔️ Pour servir l'Empire : **#candidatures-empire**.", channels=["ch_cantina", "ch_hrp"]),
            AUTO("prime", "💰 Les primes en cours sont affichées dans **#avis-de-recherche**.", channels=["ch_cantina"]),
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
