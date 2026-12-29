"""Modèle « Dark RP » — ville urbaine : institutions, économie, gangs et justice."""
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
    justice = ["role_maire", "role_juge", "role_avocat"]
    police = ["role_chef_police", "role_policier"]
    police_staff = police + staff

    roles = [
        R("role_citoyen", "Citoyen", "#95A5A6", P_MEMBER, hoist=True, desc="Habitant de la ville."),
        R("role_employe", "Employé", "#5DADE2", E(P_MEMBER, "pin_messages"), hoist=True, desc="Employé d'une entreprise légale."),
        R("role_chef_entreprise", "Chef d'entreprise", "#2874A6", E(P_MEMBER, "pin_messages", "create_public_threads"), hoist=True, mentionable=True, desc="Dirige une entreprise enregistrée à la mairie."),
        R("role_maire", "Maire", "#D4AF37", E(P_MEMBER, "pin_messages", "mention_everyone", "manage_messages"), hoist=True, mentionable=True, desc="Élu de la ville, applique les lois et gère les licences."),
        R("role_policier", "Policier", "#2E86C1", P_MOD, hoist=True, mentionable=True, desc="Agent de la police municipale."),
        R("role_chef_police", "Chef de la police", "#1B4F72", P_ADMIN_NO_BAN, hoist=True, mentionable=True, desc="Direction de la police municipale."),
        R("role_medecin", "Médecin", "#1ABC9C", E(P_MEMBER, "pin_messages"), hoist=True, mentionable=True, desc="Personnel de l'hôpital de la ville."),
        R("role_avocat", "Avocat", "#8E44AD", E(P_MEMBER, "pin_messages"), hoist=True, mentionable=True, desc="Défend les citoyens devant le tribunal."),
        R("role_juge", "Juge", "#6C3483", E(P_MOD, "manage_messages"), hoist=True, mentionable=True, desc="Rend la justice au tribunal selon le code pénal."),
        R("role_gangster", "Gangster", "#A04000", P_MEMBER, hoist=True, desc="Membre d'un gang de la ville."),
        R("role_chef_gang", "Chef de gang", "#922B21", E(P_MEMBER, "pin_messages", "mention_everyone"), hoist=True, mentionable=True, desc="Dirige un gang et ses affaires."),
        R("role_moderateur", "Modérateur", "#9B59B6", P_MOD, hoist=True, desc="Modération du serveur."),
        R("role_admin", "Administrateur", "#8E44AD", P_ADMIN, hoist=True, desc="Gestion du serveur."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Propriétaire du serveur."),
    ]

    regles = """
**🌃 RÈGLEMENT OFFICIEL — {{server}}**

**1. Respect**
• Respectez tous les joueurs et le staff. Les insultes, le harcèlement et les discriminations sont interdits.
• Le HRP se pratique uniquement dans le salon **#hrp**.

**2. Rôle-play urbain**
• Incarnez un personnage crédible : citoyen, policier, médecin, avocat, juge, gangster…
• Le deathmatch sans scène RP, le metagaming, le powergaming et le fail RP sont interdits.
• Les braquages, enlèvements et fusillades doivent avoir un motif RP et rester raisonnables.
• La police respecte les procédures : contrôle, arrestation, lecture des droits.
• Les procès se déroulent au tribunal selon le code pénal affiché dans **#code-penal**.

**3. Économie et entreprises**
• Toute activité légale ou illégale doit être enregistrée auprès de la mairie (**#demarches-mairie**).
• Les arnaques hors rôle-play et les échanges d'argent réel sont interdits.

**4. Sanctions**
• Avertissement, cellule de dégrisement (mute), expulsion ou bannissement selon la gravité.
• Toute contestation se fait par ticket auprès du staff.

*Bienvenue en ville. Faites vos choix.*
"""
    code_penal = """
**⚖️ CODE PÉNAL — VILLE DE {{server}}**

**Crimes contre les personnes**
• Agression légère : 500 € d'amende ou 1 an de prison RP
• Agression avec arme : 2 ans de prison RP
• Meurtre : 10 ans de prison RP
• Meurtre d'un agent des forces de l'ordre : perpétuité

**Crimes contre les biens**
• Vol simple : 150 € d'amende
• Vol à main armée : 3 ans de prison RP
• Braquage d'entreprise : 5 ans de prison RP
• Dégradation de véhicule : 300 € d'amende

**Atteintes à l'autorité**
• Refus d'obtempérer : 200 € + garde à vue
• Corruption d'agent : révocation + 5 ans de prison RP
• Évasion : 4 ans de prison RP
• Outrage à magistrat : 1 an de prison RP

**Récidive** : peine doublée. **Plaidoyer** : le juge peut moduler la peine selon les circonstances et les preuves.
"""
    welcome_msg = """
Bienvenue en ville, {{user}} ! 🌃

Tu viens d'arriver sur **{{server}}**.
1. Lis le **#regles** et le **#code-penal**
2. Présente ton personnage dans **#presentation**
3. Choisis ton destin : **#demarches-mairie** pour créer une entreprise, **#candidatures-police** pour la police, ou rejoins la pègre…

Bonne chance dans les rues.
"""
    ts_police = TS(
        "ticket_police", "recruitment", "Recrutement police",
        title="👮 Candidature — Police municipale",
        description="**Engagez-vous dans la police de {{server}} !**\n\nUn chef de la police étudiera votre candidature et vous fera passer l'examen d'entrée : code pénal, procédures, épreuve de tir.",
        support_roles=["role_chef_police", "role_admin", "role_fondateur"],
        category_name="POLICE — TICKETS", color="#2E86C1", button_label="Déposer ma candidature", emoji="👮",
        welcome="Candidature reçue, {{user}}. Un responsable de la police va te répondre rapidement.",
        questions=["Quel est ton nom RP ?", "Pourquoi veux-tu rejoindre la police ?", "As-tu déjà joué un rôle de policier ?"],
    )
    ts_entreprise = TS(
        "ticket_entreprise", "admin", "Démarche administrative",
        title="🏛️ Mairie — Démarche administrative",
        description="Créez votre entreprise, achetez un local, demandez une licence d'armes ou déposez une plainte administrative auprès de la mairie de {{server}}.",
        support_roles=["role_maire", "role_juge", "role_admin", "role_fondateur"],
        category_name="MAIRIE — TICKETS", color="#D4AF37", button_label="Ouvrir un dossier", emoji="🏛️",
        welcome="Dossier ouvert, {{user}}. La mairie va instruire ta demande.",
        questions=["Nature de la demande (entreprise, licence, plainte) ?", "Décris ton projet."],
    )
    ts_support = TS(
        "ticket_support", "support", "Support",
        title="🛠️ Support — Besoin d'aide ?",
        description="Problème technique, question ou litige hors rôle-play ? Ouvre un ticket : l'équipe de modération te répondra dès que possible.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#3498DB", button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, décris ton problème et un membre du staff te répondra.",
        questions=["Décris ta demande."],
    )

    police_voice_ows = [OW("@everyone", deny=["view_channel", "connect"])] + [
        OW(f"role:{k}", allow=VOICE_ALLOW) for k in ["role_chef_police", "role_policier", "role_moderateur", "role_admin", "role_fondateur"]
    ]

    cats = [
        C("cat_information", "INFORMATIONS", [
            T("ch_regles", "regles", "Règlement officiel du serveur Dark RP.",
              content=M("rules", "🌃 Règlement de {{server}}", regles, color="#E14ECA"), overwrites=public_readonly(*staff)),
            T("ch_code_penal", "code-penal", "Code pénal de la ville et barème des peines.",
              content=M("info", "⚖️ Code pénal", code_penal, color="#6C3483"), overwrites=public_readonly(*justice, *staff)),
            T("ch_annonces", "annonces-municipales", "Annonces officielles de la mairie.",
              content=M("announcement", "📢 {{server}} ouvre ses portes",
                        "**Bienvenue en ville !**\n\nRetrouvez ici les annonces officielles : élections, nouveaux commerces, événements et avis de recherche.\n\n*— La Mairie*",
                        color="#D4AF37"), overwrites=public_readonly(*["role_maire", *staff])),
            T("ch_bienvenue", "bienvenue", "Accueil des nouveaux habitants.",
              content=M("welcome", "👋 Bienvenue en ville",
                        "Présente ton personnage dans **#presentation**, lis le **#regles** et choisis ton camp.",
                        color="#E14ECA"), overwrites=public_readonly(*staff)),
            T("ch_presentation", "presentation", "Présentation des personnages.", overwrites=[
                OW("@everyone", allow=E(STAFF_ALLOW, "create_public_threads")),
                OW("role_fondateur", allow=STAFF_ALLOW), OW("role_admin", allow=STAFF_ALLOW), OW("role_moderateur", allow=STAFF_ALLOW),
            ]),
        ]),
        C("cat_institutions", "VILLE & INSTITUTIONS", [
            T("ch_mairie", "mairie", "Mairie : annonces officielles et registre des entreprises.",
              content=M("info", "🏛️ Mairie de {{server}}",
                        "La mairie gère les entreprises, les licences et les plaintes administratives. Ouvre un dossier dans **#demarches-mairie**.\n\n**Horaires** : en permanence, via ticket.\n**Élections** : chaque mois, campagne dans **#centre-ville**.",
                        color="#D4AF37"), overwrites=public_readonly(*["role_maire", *staff])),
            T("ch_demarches", "demarches-mairie", "Démarches administratives : entreprises, licences, plaintes.",
              content=M("ticket_panel", "", "", ticket_key="ticket_entreprise"), overwrites=public_readonly(*["role_maire", *staff])),
            T("ch_tribunal", "tribunal", "Procès, plaidoiries et jugements.",
              content=M("info", "⚖️ Tribunal de la ville",
                        "Le tribunal juge les affaires pénales et civiles selon le **#code-penal**. Les avocats plaident, le juge rend son verdict et consigne la peine.",
                        color="#6C3483"), overwrites=public_readonly(*justice, *staff)),
            T("ch_commissariat", "commissariat", "Quartier général de la police municipale.",
              content=M("info", "👮 Commissariat central",
                        "Registre des gardes à vue, plaintes déposées et planning des patrouilles. Réservé à la police et au staff.",
                        color="#2E86C1"), overwrites=public_readonly(*police, *staff)),
            T("ch_hopital", "hopital", "Hôpital de la ville : soins, certificats, urgences.",
              content=M("info", "🏥 Hôpital de {{server}}",
                        "Les médecins soignent, délivrent les certificats et constatent les décès. Urgences : appelle le 15 en RP.\n\n**Tarifs** : consultation 100 €, intervention 300 €, certificat 50 €.",
                        color="#1ABC9C"), overwrites=public_readonly(*["role_medecin", *staff])),
        ]),
        C("cat_economie", "ÉCONOMIE & ENTREPRISES", [
            T("ch_entreprises", "entreprises", "Registre et discussion des entreprises de la ville."),
            T("ch_offres_emploi", "offres-emploi", "Offres et demandes d'emploi.", slowmode=60),
            T("ch_marche_noir", "marche-noir", "Petites annonces douteuses et trafics discrets…"),
            T("ch_avis_recherche", "avis-de-recherche", "Avis de recherche publiés par la police.",
              content=M("info", "🚔 Avis de recherche",
                        "La police publie ici les individus recherchés, les primes et les descriptions. Toute information peut être transmise au commissariat.",
                        color="#2E86C1"), overwrites=public_readonly(*police_staff)),
        ]),
        C("cat_rue", "RUES DE LA VILLE", [
            T("ch_general", "centre-ville", "Discussion générale en ville."),
            T("ch_hrp", "hrp", "Discussions hors rôle-play."),
            T("ch_suggestions", "suggestions", "Proposez vos idées pour la ville.", slowmode=30),
            V("ch_vocal_ville", "Place du village", overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_gang", "QG des gangs", user_limit=15, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
            V("ch_vocal_police", "Canal radio police", overwrites=police_voice_ows),
        ]),
        C("cat_candidatures", "CANDIDATURES", [
            T("ch_candidatures_police", "candidatures-police", "Rejoindre la police municipale.",
              content=M("ticket_panel", "", "", ticket_key="ticket_police"), overwrites=public_readonly(*["role_chef_police", *staff])),
            T("ch_metiers", "candidatures-metiers", "Exercer un métier de la ville : médecin, avocat, journaliste, entrepreneur.",
              content=M("info", "🎯 Les métiers de la ville",
                        "**Médecin** : ouvre un dossier à la mairie (**#demarches-mairie**) pour intégrer l'hôpital.\n**Avocat** : inscris-toi au barreau auprès du tribunal.\n**Chef d'entreprise** : dépose ton projet à la mairie pour obtenir ta licence.\n**Journaliste** : présente ton média dans **#centre-ville**.\n\n*Les gangs ne se recrutent pas par ticket : fais tes preuves dans les rues.*",
                        color="#E14ECA"), overwrites=public_readonly(*["role_maire", *staff])),
        ]),
        C("cat_support", "SUPPORT", [
            T("ch_support", "ouvrir-un-ticket", "Support et litiges hors rôle-play.",
              content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_staff", "STAFF", [
            T("ch_staff_general", "staff-general", "Coordination du staff.", overwrites=staff_only(*staff)),
            T("ch_casiers", "casiers-judiciaires", "Suivi des sanctions et des casiers.", overwrites=staff_only(*staff)),
            T("ch_logs", "logs-moderation", "Journal automatique des actions de modération.",
              content=M("info", "📋 Journal de modération",
                        "Ce salon reçoit automatiquement les logs du bot : messages supprimés, avertissements, tickets et arrivées.",
                        color="#6F7887"), overwrites=staff_only(*staff)),
            V("ch_vocal_staff", "Vocal Staff", overwrites=staff_only(*staff, write_keys=[])),
        ], overwrites=staff_only(*staff, write_keys=[])),
    ]
    return assemble(
        template_id="dark_rp",
        name="Ville Libre — Dark RP",
        description="Serveur Dark RP urbain : mairie, police, tribunal, hôpital, entreprises, gangs, code pénal et économie.",
        roles=roles, categories=cats,
        ticket_systems=[ts_police, ts_entreprise, ts_support],
        welcome=WELCOME("ch_bienvenue", "Bienvenue en ville, {{user}} !", welcome_msg, color="#E14ECA"),
        auto_messages=[
            AUTO("reglement", "🌃 Le règlement est dans **#regles** et le code pénal dans **#code-penal**.", channels=["ch_general", "ch_hrp"]),
            AUTO("police", "👮 Pour rejoindre la police : **#candidatures-police**.", channels=["ch_general", "ch_hrp"]),
            AUTO("entreprise", "🏛️ Pour créer une entreprise : **#demarches-mairie**.", channels=["ch_general", "ch_hrp"]),
            AUTO("tribunal", "⚖️ Les procès se déroulent dans **#tribunal** selon le **#code-penal**.", channels=["ch_general"]),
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
