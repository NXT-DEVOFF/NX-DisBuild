# NX-DisBuild

**Création et configuration de serveurs Discord par intelligence artificielle NVIDIA.**
Application Windows de bureau (PySide6) : interface 100 % française, thème sombre premium, 12 pages, SQLite, coffre Windows.

> NX-DisBuild ne demande **jamais** le jeton de votre compte Discord ni votre mot de passe.
> Seuls des **jetons de bots** officiels (portail développeur Discord) sont utilisés, et uniquement via l'API officielle (discord.py).

---

## 1. Lancer l'application

- **Télécharger** : [dernière version publiée sur GitHub Releases](https://github.com/NXT-DEVOFF/NX-DisBuild/releases/latest) : `NX-DisBuild.exe` et son empreinte `NX-DisBuild.exe.sha256` (aucune installation Python nécessaire).
- **Exécutable construit localement** : `dist\NX-DisBuild.exe`.
- **Depuis les sources** :

```bash
.venv/Scripts/python.exe main.py
```

Vérification autonome (sans ouvrir de fenêtre) :

```bash
NX-DisBuild.exe --self-test
# ou, après une construction locale :
dist\NX-DisBuild.exe --self-test
# ou depuis les sources :
.venv/Scripts/python.exe main.py --self-test
```

### Mises à jour de l'application

NX-DisBuild vérifie au lancement (option **Paramètres & sécurité → Général → Vérifier les mises à jour au démarrage**, activée par défaut) si une version plus récente est publiée dans [GitHub Releases](https://github.com/NXT-DEVOFF/NX-DisBuild/releases). Quand c'est le cas, une pastille « Mise à jour 1.1.0 » (numéro de la version publiée) apparaît dans la barre supérieure, une alerte Windows est émise si la fenêtre n'est pas active, et **Paramètres & sécurité → Données & à propos → Mises à jour de NX-DisBuild** affiche la version publiée, ses nouveautés et un bouton **Télécharger la mise à jour** qui ouvre la page GitHub de la version (exécutable `NX-DisBuild.exe` et empreinte SHA-256 joints). Le bouton **Vérifier les mises à jour** lance la recherche à tout moment. Aucune donnée n'est envoyée : seule l'API publique GitHub est lue.

---

## 2. Ce que fait NX-DisBuild

| Page | Rôle |
|------|------|
| **Tableau de bord** | Vue d'ensemble : serveurs, santé du plan (erreurs, conflits), activité récente, démarrage rapide. |
| **Studio IA** | Génère un plan complet de serveur (rôles, catégories, salons, permissions, messages, tickets, modération) avec NVIDIA NIM. Historique, exemples, amélioration d'un serveur existant, aperçu, création, remplacement, export JSON. |
| **Éditeur de serveur** | Structure (catégories, salons texte/vocal, sujets, mode lent, limites, surcharges de permissions), rôles (couleur, ordre, permissions, presets), messages par salon (embed, Markdown, aperçu), bienvenue, modération automatique (mots interdits + sanctions), réponses automatiques, notes, aperçu façon Discord. Enregistrement automatique. |
| **Permissions** | Gestionnaire visuel : rôles, permissions sensibles confirmées, **détection de conflits** avec correction en un clic, matrice d'accès par salon (autorisé / refusé / personnalisé / hérité, écriture) et ajustement des surcharges. |
| **Tickets** | Systèmes de tickets (support, recrutement, candidature, signalement, administratif) : embed, bouton, rôles du staff, catégorie, questions, message d'accueil, aperçu, **publication du panneau** par le bot, retrait, historique des tickets. |
| **Modèles** | 10 modèles prêts à l'emploi : Military RP, Police RP, Gendarmerie RP, SCP RP, Star Wars RP, Dark RP, Communauté gaming, Serveur communautaire, Serveur professionnel, Serveur support. Aperçu détaillé et création en un clic. |
| **Graphismes** | Générateur de logos, icônes, bannières et illustrations : NVIDIA NIM (FLUX.1 schnell / dev, Stable Diffusion XL) ou générateur local (Pillow, hors connexion). Galerie, définition comme icône du serveur actif, export. |
| **Déploiement** | Choix du bot et du serveur Discord cible, liste des serveurs du bot, vérification de l'accès et des permissions, options (messages, mise à jour, renommage, icône), **simulation** puis déploiement réel avec journal détaillé et rapport. |
| **Bots Discord** | Ajout d'un bot par jeton (stocké dans le coffre Windows), vérification du jeton, lien d'invitation officiel, démarrage / arrêt du bot en ligne, serveurs du bot, journal. **Hébergement sur un VPS Linux** (SSH par mot de passe ou clé) : installation du bot en service systemd, mise à jour, arrêt / démarrage, journal du VPS, désinstallation. Le bot tourne alors même quand ce PC est éteint. **Alertes Windows** en cas de déconnexion ou d'erreur d'un bot VPS. |
| **Sauvegardes** | Sauvegarde JSON de la structure (jamais les messages ni les membres), import / export de fichiers, restauration en nouveau serveur ou remplacement d'un plan, suppression. |
| **Modération & journaux** | Journal d'activité filtrable et exportable (JSON/CSV), avertissements (révocation), sanctions, historique des tickets. |
| **Paramètres & sécurité** | Clé API NVIDIA (coffre Windows, jamais réaffichée), URL, test de connexion, catalogue de modèles, paramètres de génération et d'images, options générales (dont les alertes Windows et la vérification des mises à jour), état du coffre, données et à propos, **mises à jour** (dernière version publiée sur GitHub Releases, nouveautés, bouton de téléchargement). |

---

## 3. Configuration de l'IA NVIDIA

1. Créez une clé API sur [build.nvidia.com](https://build.nvidia.com/models) (`nvapi-…`).
2. Dans NX-DisBuild : **Paramètres & sécurité → Intelligence artificielle**, collez la clé puis **Enregistrer la clé**.
3. La clé est chiffrée dans le **Gestionnaire d'identification Windows** (repli DPAPI). Elle n'est jamais écrite dans SQLite, les sauvegardes ou les journaux, et n'est jamais réaffichée.
4. Cliquez sur **Tester la connexion**, puis **Actualiser la liste** pour charger les modèles disponibles.

Modèle de chat par défaut : `z-ai/glm-5.3-flash` (modifiable). API compatible OpenAI : `https://integrate.api.nvidia.com/v1`.
Images : `https://ai.api.nvidia.com/v1/genai` (FLUX.1 schnell par défaut).

---

## 4. Configuration du bot Discord

1. Sur [discord.com/developers/applications](https://discord.com/developers/applications) : **New Application** → **Bot** → **Reset Token**, copiez le jeton.
2. Activez les **Privileged Gateway Intents** : *Server Members Intent* (bienvenue) et *Message Content Intent* (modération et réponses automatiques).
3. Dans NX-DisBuild : **Bots Discord → Ajouter un bot**, collez le jeton. Le jeton est vérifié puis stocké dans le coffre Windows.
4. Utilisez **Copier le lien d'invitation** (ou **Ouvrir dans le navigateur**) pour inviter le bot sur votre serveur avec les permissions requises (ou Administrateur).
5. Créez d'abord le serveur Discord vous-même (NX-DisBuild ne crée pas de serveur à votre place), puis lancez la **Simulation** et le **Déploiement** depuis la page Déploiement.

Le déploiement crée les rôles, catégories, salons, permissions, messages, embeds et panneaux de tickets manquants, met à jour l'existant et **ne supprime jamais** de rôle, salon ou message.

### Héberger un bot sur un VPS (facultatif)

Par défaut, le bot tourne sur ce PC. Vous pouvez aussi l'installer sur un VPS Linux (Debian, Ubuntu, Fedora…) pour qu'il reste en ligne quand ce PC est éteint.

1. Dans **Bots Discord**, ouvrez la fiche du bot puis, dans **3. Exécution du bot**, choisissez **Sur un VPS** et cliquez sur **Configurer le VPS…**. Indiquez l'adresse IP (ou le nom de domaine), le port SSH (22 par défaut), l'utilisateur SSH et la connexion : **mot de passe** ou **clé privée SSH** (avec sa phrase secrète si elle en a une).
2. Cliquez sur **Tester la connexion**. Le test affiche le système, la version de Python, la présence de systemd et l'espace disque libre. Il signale aussi ce qui manque : compte non root qui ne peut pas lancer `sudo` sans mot de passe, systemd absent, Python 3 absent (il est alors installé automatiquement).
3. Cliquez sur **Enregistrer**, puis sur **Installer sur le VPS** sur la carte du bot.
4. L'application envoie le bot et sa configuration sur le VPS : fichiers dans `/opt/nxdisbuild/bots/<id>`, environnement Python partagé `/opt/nxdisbuild/venv`, installation de `discord.py` et service systemd `nxdisbuild-bot-<id>.service` (redémarré automatiquement en cas d'erreur). Le jeton du bot est écrit dans `config.json` avec des droits restreints (`600`).
5. La carte du bot indique ensuite l'état du service systemd et l'état réel de connexion du bot à Discord (« VPS connecté », « VPS connexion… », « VPS reconnexion… », « VPS déconnecté », « VPS erreur Discord »…), actualisés toutes les 25 secondes. La fiche du bot détaille les deux états : **Service : actif / démarrage / arrêté / erreur** et **Discord : connecté (avec le nom du bot) / connexion / reconnexion / déconnecté / erreur**. Le bot écrit son état de connexion dans `/opt/nxdisbuild/bots/<id>/status.json` sur le VPS (battement de cœur toutes les 5 secondes). Si l'état Discord indique « état inconnu », cliquez sur **Mettre à jour sur le VPS** pour envoyer la version du bot qui écrit ce fichier. La fiche propose aussi **Mettre à jour sur le VPS** (quand la configuration du serveur, le jeton ou le code du bot a changé), **Arrêter / Démarrer**, **Journal du VPS** et **Désinstaller du VPS**. Après une nouvelle version de NX-DisBuild, la fiche d'un bot installé sur le VPS affiche **« Mise à jour du bot disponible »** quand le code du bot présent sur le VPS ne correspond plus à la version de l'application : cliquez sur **Mettre à jour sur le VPS**, ou sur **Tout mettre à jour sur le VPS** (en haut de la page Bots Discord) pour mettre à jour d'un coup tous les bots concernés.
6. Les tickets, avertissements et sanctions enregistrés par les bots hébergés sur le VPS (`/opt/nxdisbuild/bots/<id>/state.db`) sont remontés dans NX-DisBuild : synchronisation automatique toutes les 60 secondes (et à l'ouverture des pages) et bouton **Synchroniser le VPS** dans les pages **Tickets** et **Modération & journaux**. La colonne **Origine** indique « VPS · <nom du bot> » ou « Ce PC ». L'import est sans doublon et une révocation d'avertissement faite dans l'application est conservée lors des synchronisations suivantes.
7. **Alertes Windows** : l'icône NX-DisBuild reste dans la zone de notification (clic droit : Ouvrir / Quitter) et une notification Windows prévient quand un bot hébergé sur le VPS se déconnecte ou tombe en erreur (service ou connexion Discord), et quand un nouveau ticket, avertissement ou sanction est synchronisé. Les alertes s'affichent quand la fenêtre NX-DisBuild n'est pas active (un toast dans l'application suffit sinon). La surveillance des bots VPS et la synchronisation de l'activité continuent quand la fenêtre est réduite ou en arrière-plan. Une même panne n'est signalée qu'une seule fois. Les alertes Windows se désactivent dans **Paramètres & sécurité → Général → Alertes Windows**.

Le VPS doit être un Linux avec systemd et un accès Internet (pour installer `discord.py`). Si vous n'utilisez pas le compte `root`, ce compte doit pouvoir lancer `sudo` sans mot de passe. Les empreintes SSH des serveurs sont mémorisées dans `%LOCALAPPDATA%\NX-DisBuild\ssh\known_hosts`.

---

## 5. Coffre et sécurité

- Secrets gérés : `nvidia_api_key`, `bot_token_<id>` (jetons de bots uniquement), `vps_password` (mot de passe SSH du VPS) et `vps_key_passphrase` (phrase secrète de la clé SSH) pour l'hébergement VPS. L'hôte, le port, l'utilisateur, le mode d'authentification et le chemin de la clé SSH sont des paramètres ordinaires (`vps_host`, `vps_port`, `vps_user`, `vps_auth`, `vps_key_path`).
- Stockage : Gestionnaire d'identification Windows (keyring), repli DPAPI, dossier `%LOCALAPPDATA%\NX-DisBuild\vault`.
- Journaux filtrés (`security/redact.py`) : les motifs de clés et jetons sont masqués.
- Actions sensibles (suppression, remplacement de plan, déploiement réel, permissions critiques) : confirmation systématique (désactivable dans Paramètres → Général).

---

## 6. Données utilisateur

Dossier : `%LOCALAPPDATA%\NX-DisBuild` (surcharge possible : variable `NXDISBUILD_DATA_DIR`).

```
nxdisbuild.db   base SQLite (serveurs, bots, sauvegardes, historiques…)
backups/        fichiers de sauvegarde JSON
images/         visuels générés
exports/        exports
logs/           journaux applicatifs (nxdisbuild.log)
ssh/            empreintes SSH des VPS connus (known_hosts)
vault/          repli DPAPI éventuel
cache/          cache
```

---

## 7. Structure du projet

```
main.py            point d'entrée (+ --self-test)
core/              plan, permissions, contexte applicatif, paramètres, moteur Discord (alias nx_discord), hébergement VPS (vps.py), mises à jour GitHub Releases (updates.py)
ai/                client NVIDIA NIM, client images, prompts, planificateur
generators/        contenus (embeds), spécifications et générateur d'images local
templates/         10 modèles (librairie + définitions)
discord/           moteur Discord local (REST, déploiement, runtime bot, remote_runner.py = bot autonome pour VPS) — chargé sous l'alias nx_discord
backups/           sauvegarde / restauration JSON
database/          SQLite
security/          coffre Windows, rédaction des secrets
ui/                thème, icônes SVG, composants, widgets de plan, workers, notifications Windows (notifications.py), fenêtre principale
ui/pages/          12 pages de l'application
assets/            logo, icônes d'interface, logo.ico
tests/             tests de fumée (smoke_core.py), test de l'hébergement VPS (vps_test.py), test des mises à jour (updates_test.py)
build_exe.py       construction de l'exécutable PyInstaller (y compris les sources du bot envoyées sur le VPS)
.github/workflows/ci.yml       intégration continue GitHub Actions (compilation, tests, autotest, exécutable)
.github/workflows/release.yml  publication d'une version dans GitHub Releases (étiquette vX.Y.Z)
.github/release-notes/         notes de version rédigées à la main (<étiquette>.md), utilisées par release.yml
tools/make_ico.py  génération de assets/logo.ico depuis assets/logo.svg
```

Le dossier local `discord/` porte le même nom que la bibliothèque `discord.py` : `core/engine.py` importe d'abord la vraie bibliothèque, puis charge le moteur local sous l'alias `nx_discord`. Dans l'exécutable, le moteur est embarqué sous `_nx_discord_pkg`.

---

## 8. Développement et tests

```bash
.venv/Scripts/python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.venv/Scripts/python.exe tests/smoke_core.py
.venv/Scripts/python.exe tests/vps_test.py
.venv/Scripts/python.exe tests/updates_test.py
.venv/Scripts/python.exe main.py --self-test
.venv/Scripts/python.exe -m compileall -q main.py core ai generators templates backups database security discord ui
```

Pour vérifier les alertes Windows : définissez `NXDISBUILD_NOTIFY_LOG=C:\chemin\notifications.jsonl` avant `NX-DisBuild.exe --self-test` ; chaque notification émise y est écrite en JSON (titre, texte, `delivered` vrai si Windows l'a prise en charge).

Pour vérifier la lecture réelle de l'API GitHub Releases : définissez `NXDISBUILD_SELFTEST_UPDATE_API` (par exemple `https://api.github.com/repos/NXT-DEVOFF/NX-DisBuild/releases/latest`, ou l'URL d'un serveur de test) avant `--self-test` ; l'autotest interroge cette adresse et affiche la dernière version trouvée (ou le message d'erreur lisible, par exemple « Aucune version n'est encore publiée »).

### Intégration continue (GitHub Actions)

Le workflow `.github/workflows/ci.yml` s'exécute à chaque poussée sur un poste GitHub `windows-latest` avec Python 3.12 :

1. compilation de tous les modules Python (`compileall`) ;
2. tests `tests/smoke_core.py`, `tests/vps_test.py` et `tests/updates_test.py` ;
3. autotest des sources (`main.py --self-test`) ;
4. construction de `dist/NX-DisBuild.exe` (`build_exe.py`) puis autotest de l'exécutable (`build_exe.py --check`).

L'exécutable construit est publié en artefact du workflow (`NX-DisBuild-windows`). Aucun VPS ni jeton réel n'est utilisé : la vérification réelle contre un VPS reste facultative (`NXDISBUILD_SELFTEST_VPS_*`).

### Publier une version (GitHub Releases)

Le workflow `.github/workflows/release.yml` se déclenche quand une étiquette `v*` est poussée :

```bash
git tag v1.1.0
git push origin v1.1.0
```

1. Il vérifie que l'étiquette vaut `v` + `APP_VERSION` dans `core/paths.py` (`v1.1.0` pour `1.1.0`), ou `v` + `APP_VERSION` suivi d'un suffixe pour une pré-version (`v1.1.0-beta.1` avec `APP_VERSION` = `1.1.0`). Mettez donc `APP_VERSION` à jour et validez avant de créer l'étiquette.
2. Il rejoue la compilation, les trois tests, l'autotest des sources, construit l'exécutable et lance son autotest.
3. Il crée la version GitHub Releases `NX-DisBuild v1.1.0` avec les notes de version, l'exécutable `NX-DisBuild.exe` et son empreinte `NX-DisBuild.exe.sha256`. Si la version existe déjà, il remplace les fichiers joints. Une étiquette avec suffixe après `v` + `APP_VERSION` (par exemple `v1.1.0-beta.1`) est publiée comme pré-version.

Pour rédiger les notes à la main, créez `.github/release-notes/<étiquette>.md` (par exemple `.github/release-notes/v1.0.0.md`) : le workflow utilise ce fichier à la place des notes générées depuis les commits, et il met aussi les notes à jour si la version existe déjà.

Pour remplacer les fichiers joints et les notes d'une version déjà publiée sans déplacer son étiquette, lancez le workflow à la main (onglet **Actions** → **Publication d'une version** → **Run workflow**) avec l'étiquette (par exemple `v1.0.0`). Le contrôle `v` + `APP_VERSION` s'applique aussi : laissez la référence vide pour construire la référence du workflow (branche principale par défaut), ou indiquez l'étiquette dans la référence (par exemple `v1.0.0`) pour une version plus ancienne. Le code et les notes de version sont lus dans la référence construite.

Les applications installées voient alors la nouvelle version à leur prochaine vérification (au lancement ou avec **Vérifier les mises à jour**). La vérification lit la dernière version publiée par GitHub, qui ignore les pré-versions.

Voir `INSTALLATION.md` pour la construction de l'exécutable et le détail de l'installation.
