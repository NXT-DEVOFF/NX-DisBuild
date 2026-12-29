"""Modèle « Serveur support » — centre d'aide, base de connaissances et tickets."""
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
    staff = ["role_agent_support", "role_responsable_support", "role_moderateur", "role_admin", "role_fondateur"]
    billing = ["role_responsable_support", "role_admin", "role_fondateur"]
    roles = [
        R("role_visiteur", "Visiteur", "#95A5A6", (), hoist=True, desc="Visiteur arrivant sur le serveur de support."),
        R("role_client", "Client", "#3498DB", P_MEMBER, hoist=True, desc="Client ou utilisateur du service."),
        R("role_client_verifie", "Client vérifié", "#1ABC9C", E(P_MEMBER, "create_public_threads"), hoist=True, desc="Client dont le compte a été vérifié par l'équipe support."),
        R("role_agent_support", "Agent support", "#F0A020", E(P_MEMBER, "pin_messages", "manage_messages", "manage_threads", "create_public_threads"), hoist=True, mentionable=True, desc="Agent de support : traite les tickets et met à jour la base de connaissances."),
        R("role_responsable_support", "Responsable support", "#E67E22", E(P_MEMBER, "pin_messages", "manage_messages", "manage_threads", "create_public_threads", "mention_everyone", "kick_members", "moderate_members"), hoist=True, mentionable=True, desc="Responsable de l'équipe support et de la satisfaction client."),
        R("role_annonces", "Annonces", "#5865F2", (), mentionable=True, desc="Rôle mentionné lors des annonces importantes (statut, maintenance)."),
        R("role_moderateur", "Modérateur", "#9B59B6", P_MOD, hoist=True, desc="Modération de la communauté d'entraide."),
        R("role_admin", "Administrateur", "#5865F2", P_ADMIN, hoist=True, desc="Administration du serveur."),
        R("role_fondateur", "Fondateur", "#E74C3C", P_FOUNDER, hoist=True, desc="Propriétaire du centre d'aide."),
    ]

    regles = """
**🎫 RÈGLEMENT — {{server}}**

**1. Respect et courtoisie**
• Traitez les autres membres et l'équipe support avec respect.
• Insultes, provocations, harcèlement et propos discriminatoires sont interdits.
• Les échanges dans les tickets sont confidentiels : ne les diffusez pas sans accord.

**2. Utilisation du support**
• Avant d'ouvrir un ticket, consultez la **base de connaissances** (FAQ, guides, tutoriels).
• Un seul ticket par demande : ne multipliez pas les tickets pour un même sujet.
• Décrivez précisément votre problème : étapes, message d'erreur, captures d'écran.
• Les tickets sont traités par ordre d'arrivée ; merci de ne pas relancer l'équipe toutes les cinq minutes.
• Toute demande de données personnelles (mot de passe, code de carte bancaire) est frauduleuse : l'équipe support ne les demande jamais.

**3. Communauté d'entraide**
• L'entraide entre membres est encouragée dans **#entraide**.
• Pas de spam, de publicité ni de liens suspects.

**4. Sanctions**
• Avertissement, mute, expulsion ou bannissement selon la gravité.
• Les abus de tickets (spam, insultes envers l'équipe) entraînent une suspension du support.

*Merci de votre confiance : notre objectif est de vous répondre vite et bien.*
"""
    welcome_msg = """
Bienvenue sur **{{server}}**, {{user}} ! 🎫

Notre équipe est là pour vous aider.
Pour aller vite :
1. Consultez la **FAQ** dans **#faq** et les **guides** dans **#guides**
2. Vérifiez l'état des services dans **#statut-des-services**
3. Si besoin, ouvrez un ticket dans **#ouvrir-un-ticket**

*Plus votre demande est détaillée, plus notre réponse sera rapide.*
"""
    ts_support = TS(
        "ticket_support", "support", "Support technique",
        title="🛠️ Support technique — Ouvrir un ticket", description="**Une question ou un problème avec votre service ?**\n\nAvant d'ouvrir un ticket, vérifiez la **FAQ** et l'état des services dans **#statut-des-services**. Si le problème persiste, cliquez ci-dessous : un agent support vous répondra dans un salon privé.",
        support_roles=staff, category_name="SUPPORT — TICKETS", color="#F0A020", button_label="Ouvrir un ticket", emoji="🛠️",
        welcome="Bonjour {{user}}, merci d'avoir ouvert un ticket de support technique. Un agent va vous prendre en charge. Merci de répondre aux questions ci-dessous.",
        questions=["Décris précisément le problème rencontré (étapes, message d'erreur).", "Depuis quand et sur quel appareil / navigateur le problème survient-il ?", "As-tu déjà essayé une solution (redémarrage, autre navigateur, vérification du statut) ?"],
    )
    ts_bug = TS(
        "ticket_bug", "report", "Signalement de bug",
        title="🐛 Signaler un bug", description="**Vous avez découvert un dysfonctionnement ?**\n\nSignalez-le ici. Un bug reproductible et bien décrit a beaucoup plus de chances d'être corrigé rapidement. Joignez captures d'écran et messages d'erreur.",
        support_roles=staff, category_name="BUGS — TICKETS", color="#E74C3C", button_label="Signaler un bug", emoji="🐛",
        welcome="Merci {{user}} de contribuer à l'amélioration du service ! Un agent technique va reproduire et analyser le bug.",
        questions=["Que faisais-tu quand le bug est apparu ?", "Quel était le comportement attendu et le comportement observé ?", "Peux-tu le reproduire à chaque fois ? Fournis captures ou vidéo si possible."],
    )
    ts_facturation = TS(
        "ticket_facturation", "admin", "Facturation & compte",
        title="💳 Facturation & compte — Ouvrir un ticket", description="**Question sur une facture, un abonnement ou votre compte ?**\n\nOuvre un ticket : l'équipe administrative te répondra en privé. Ne communique jamais tes identifiants ou ton code de carte bancaire dans un salon public.",
        support_roles=billing, category_name="FACTURATION — TICKETS", color="#9B59B6", button_label="Contacter la facturation", emoji="💳",
        welcome="Bonjour {{user}}, merci de nous avoir contactés. Un responsable va traiter ta demande de facturation ou de compte. Merci de préciser ta demande sans communiquer de données bancaires complètes.",
        questions=["Quel est l'objet de ta demande (facture, abonnement, accès au compte) ?", "Indique la référence ou l'adresse e-mail associée à ton compte (jamais de mot de passe)."],
    )
    ts_candidature = TS(
        "ticket_candidature", "recruitment", "Candidature agent support",
        title="🎯 Candidature — Rejoindre l'équipe support", description="**Envie de rejoindre l'équipe support de {{server}} ?**\n\nNous recherchons des agents patients, rigoureux et à l'écoute. Dépose ta candidature ci-dessous : un responsable support te contactera pour un entretien.",
        support_roles=billing, category_name="CANDIDATURES — TICKETS", color="#3498DB", button_label="Déposer ma candidature", emoji="🎯",
        welcome="Merci {{user}} pour ta candidature ! Un responsable support va étudier ton dossier et te contacter.",
        questions=["Depuis combien de temps utilises-tu le service ?", "Pourquoi veux-tu rejoindre l'équipe support ?", "Quelles sont tes disponibilités hebdomadaires ?", "Donne un exemple de situation où tu as aidé quelqu'un à résoudre un problème."],
    )
    cats = [
        C("cat_information", "INFORMATIONS", [
            T("ch_regles", "regles", "Règlement du serveur support.", content=M("rules", "🎫 Règlement de {{server}}", regles, color="#F0A020"), overwrites=public_readonly(*staff)),
            T("ch_annonces_statut", "annonces-et-maintenance", "Annonces de maintenance et nouvelles fonctionnalités.", content=M("announcement", "📢 Bienvenue sur {{server}}", "**{{server}} — Centre d'aide officiel**\n\nRetrouvez ici les annonces importantes : maintenances planifiées, nouvelles fonctionnalités et évolutions du support.\n\nAvant toute demande, consultez la base de connaissances et l'état des services.", color="#F0A020"), overwrites=public_readonly(*staff)),
            T("ch_nouveautes", "nouveautes", "Nouveautés du service et de la base de connaissances.", overwrites=public_readonly(*staff)),
            T("ch_bienvenue", "bienvenue", "Message d'accueil des nouveaux membres.", content=M("welcome", "👋 Bienvenue sur {{server}}", "Nouveaux arrivants : consultez la FAQ, les guides et l'état des services avant d'ouvrir un ticket.", color="#F0A020"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_connaissances", "BASE DE CONNAISSANCES", [
            T("ch_faq", "faq", "Questions fréquentes et réponses rapides.", content=M("info", "❓ Questions fréquentes (FAQ)", "**Comment réinitialiser mon mot de passe ?** Utilise le lien « Mot de passe oublié » sur la page de connexion, puis vérifie tes spams.\n\n**Comment vérifier mon compte ?** Ouvre un ticket dans **#facturation-et-compte** avec ta référence client.\n\n**Comment suivre un incident ?** Consulte **#statut-des-services**.\n\n**Ma question n'est pas ici ?** Ouvre un ticket dans **#ouvrir-un-ticket**.", color="#F0A020"), overwrites=public_readonly(*staff)),
            T("ch_guides", "guides", "Guides pas à pas pour utiliser le service.", content=M("info", "📚 Guides essentiels", "**Bien démarrer** : crée ton compte, vérifie ton adresse e-mail et active la double authentification.\n**Paiement** : consulte tes factures depuis l'espace client ; pour toute anomalie, ouvre un ticket de facturation.\n**Application mobile** : télécharge l'application officielle et connecte-toi avec les mêmes identifiants.", color="#F0A020"), overwrites=public_readonly(*staff)),
            T("ch_tutoriels", "tutoriels", "Tutoriels avancés et bonnes pratiques.", overwrites=public_readonly(*staff)),
            T("ch_statut", "statut-des-services", "État des services en temps réel.", content=M("info", "📡 État des services", "🟢 **Services principaux** : opérationnels\n🟢 **Espace client** : opérationnel\n🟢 **Support par tickets** : opérationnel\n\nEn cas d'incident, une annonce est publiée dans **#annonces-et-maintenance** et ce message est mis à jour.", color="#3FB950"), overwrites=public_readonly(*staff)),
        ]),
        C("cat_tickets", "OUVRIR UN TICKET", [
            T("ch_support", "ouvrir-un-ticket", "Ouvre un ticket de support technique.", content=M("ticket_panel", "", "", ticket_key="ticket_support"), overwrites=public_readonly(*staff)),
            T("ch_bug", "signaler-un-bug", "Signale un dysfonctionnement reproductible.", content=M("ticket_panel", "", "", ticket_key="ticket_bug"), overwrites=public_readonly(*staff)),
            T("ch_facturation", "facturation-et-compte", "Contacte l'équipe facturation et comptes.", content=M("ticket_panel", "", "", ticket_key="ticket_facturation"), overwrites=public_readonly(*billing)),
            T("ch_candidature", "candidature-support", "Dépose ta candidature pour rejoindre l'équipe support.", content=M("ticket_panel", "", "", ticket_key="ticket_candidature"), overwrites=public_readonly(*billing)),
        ]),
        C("cat_communaute", "COMMUNAUTÉ", [
            T("ch_discussion", "discussion", "Échanges libres entre membres de la communauté."),
            T("ch_entraide", "entraide", "Aide entre membres : pose tes questions et partage tes astuces."),
            V("ch_vocal_communaute", "Vocal Entraide", user_limit=20, overwrites=[OW("@everyone", allow=VOICE_ALLOW)]),
        ]),
        C("cat_equipe", "ÉQUIPE SUPPORT", [
            T("ch_tickets_en_cours", "tickets-en-cours", "Suivi interne des tickets ouverts et de leur avancement.", content=M("info", "📋 Suivi des tickets", "Ce salon sert à coordonner l'équipe : tickets sensibles, escalades et rappels de procédure. Les tickets eux-mêmes sont gérés dans leurs salons privés respectifs.", color="#F0A020"), overwrites=staff_only(*staff)),
            T("ch_logs", "logs-support", "Journal automatique des tickets et actions de modération.", content=M("info", "📋 Journal du support", "Ce salon reçoit automatiquement les logs du bot : ouvertures et fermetures de tickets, avertissements, messages supprimés et arrivées.", color="#6F7887"), overwrites=staff_only(*staff)),
            V("ch_vocal_support", "Vocal Support", overwrites=staff_only(*staff, write_keys=[])),
        ], overwrites=staff_only(*staff, write_keys=[])),
    ]
    return assemble(
        template_id="support",
        name="Centre d'aide — Serveur support",
        description="Serveur de support client : base de connaissances (FAQ, guides, tutoriels, statut), quatre files de tickets (support, bug, facturation, candidature), communauté d'entraide et espace équipe.",
        roles=roles, categories=cats,
        ticket_systems=[ts_support, ts_bug, ts_facturation, ts_candidature],
        welcome=WELCOME("ch_bienvenue", "Bienvenue sur {{server}}, {{user}} !", welcome_msg, color="#F0A020"),
        auto_messages=[
            AUTO("ticket", "🎫 Pour ouvrir un ticket, rendez-vous dans **#ouvrir-un-ticket** (support technique), **#signaler-un-bug** (bug) ou **#facturation-et-compte** (facturation).", channels=["ch_discussion", "ch_entraide"]),
            AUTO("statut", "📡 L'état des services est publié dans **#statut-des-services** et les incidents dans **#annonces-et-maintenance**.", channels=["ch_discussion", "ch_entraide"]),
            AUTO("bug", "🐛 Pour signaler un bug reproductible, utilise **#signaler-un-bug** avec un maximum de détails (étapes, captures, message d'erreur).", channels=["ch_discussion", "ch_entraide"]),
            AUTO("facture", "💳 Pour toute question de facture ou d'abonnement, ouvre un ticket dans **#facturation-et-compte**.", channels=["ch_discussion", "ch_entraide"]),
        ],
        moderation=MODERATION(
            words=["connard", "salope", "fdp", "ntm", "pute"], log_channel="ch_logs",
            warn_message="⚠️ {user}, message supprimé : langage interdit sur le serveur de support.",
            sanctions=[SANCTION("insulte", "mute", 60), SANCTION("spam", "warn"), SANCTION("publicite", "kick"), SANCTION("abus de tickets", "mute", 240), SANCTION("contenu illégal", "ban")],
        ),
        everyone_permissions=EVERYONE_BASE,
        notes=[
            "Le bot doit être placé au-dessus du rôle « Administrateur » pour gérer les rôles et créer les salons de tickets.",
            "Activez les intents « Server Members » et « Message Content » dans le portail développeur Discord pour les tickets et la modération.",
            "L'équipe support ne demande jamais de mot de passe ni de code bancaire complet : rappelez-le dans les tickets.",
        ],
    )
