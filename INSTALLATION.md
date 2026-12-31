# Guide d'installation — NX-DisBuild

## 1. Prérequis

- **Windows 10 ou Windows 11** (64 bits).
- **Utilisation de l'exécutable** : aucun prérequis. Lancez `NX-DisBuild.exe`.
- **Utilisation depuis les sources / reconstruction** :
  - Python 3.12 (64 bits) — testé avec Python 3.12.7 ;
  - accès Internet pour installer les dépendances puis pour les appels NVIDIA et Discord.

Aucun droit administrateur n'est nécessaire : l'application écrit uniquement dans `%LOCALAPPDATA%\NX-DisBuild`
et dans le Gestionnaire d'identification Windows de l'utilisateur courant.

Pour héberger un bot sur un VPS (facultatif) : un VPS Linux avec systemd (Debian, Ubuntu, Fedora…), un accès SSH (mot de passe ou clé privée),
un accès Internet sur le VPS (pour installer `discord.py`) et le compte `root` ou un compte autorisé à lancer `sudo` sans mot de passe.

---

## 2. Installation de l'exécutable (recommandée)

Téléchargez `NX-DisBuild.exe` depuis la [dernière version publiée sur GitHub Releases](https://github.com/NXT-DEVOFF/NX-DisBuild/releases/latest) ; le fichier `NX-DisBuild.exe.sha256` donne son empreinte SHA-256. Après une construction locale (section 4), l'exécutable se trouve dans `dist\NX-DisBuild.exe`.

1. Copiez `NX-DisBuild.exe` où vous le souhaitez (par exemple sur le Bureau ou dans `C:\Program Files\NX-DisBuild\`).
2. Double-cliquez sur `NX-DisBuild.exe`. La fenêtre s'ouvre sur le Tableau de bord.
3. Vérification facultative en ligne de commande :

```bat
NX-DisBuild.exe --self-test
```

L'autotest (13 vérifications) contrôle : interface PySide6 (thème, icônes SVG), moteur Discord (vraie bibliothèque `discord.py` + modules `nx_discord`),
base SQLite, coffre Windows (écriture/lecture/suppression d'un secret de test), les 10 modèles, le flux sauvegarde/restauration,
le générateur d'images local, le gestionnaire de permissions, les générateurs de contenu, l'hébergement VPS (module SSH `paramiko`,
bundle du bot autonome, script du service systemd, chargement du bot hors ligne), le chargement des 12 pages dans la fenêtre principale,
les alertes Windows (bot VPS, activité synchronisée) et les mises à jour de l'application (GitHub Releases).
Code de sortie `0` si tout est conforme.
Pour obtenir un rapport texte : définissez `NXDISBUILD_SELFTEST_OUT=C:\chemin\rapport.txt` avant de lancer `--self-test`.

> L'exécutable est un fichier unique non signé numériquement : Windows SmartScreen peut afficher un avertissement au premier lancement
> (« Informations complémentaires » → « Exécuter quand même »). Le démarrage prend quelques secondes (extraction interne).

---

## 3. Installation depuis les sources

```bash
cd "C:\Users\Administrator\Documents\Discord\IA Build"
C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\python.exe main.py
```

Dépendances principales : PySide6, discord.py, requests, keyring, Pillow, paramiko (SSH pour l'hébergement des bots sur un VPS).
Développement : PyInstaller, pytest.

### Tests rapides

```bash
.venv\Scripts\python.exe tests\smoke_core.py          # fondations (modèles, contexte, sauvegardes, moteur, contenus, images)
.venv\Scripts\python.exe tests\vps_test.py            # hébergement VPS (serveur SSH simulé, sans vrai VPS ni vrai jeton)
.venv\Scripts\python.exe tests\updates_test.py        # mises à jour (API GitHub Releases simulée en local)
.venv\Scripts\python.exe main.py --self-test          # autotest complet
.venv\Scripts\python.exe -m compileall -q main.py core ai generators templates backups database security discord ui
```

À chaque poussée sur GitHub, le workflow `.github/workflows/ci.yml` exécute ces étapes sur un poste Windows (`windows-latest`, Python 3.12), construit l'exécutable, lance son autotest et le publie en artefact (`NX-DisBuild-windows`).

### Publier une version dans GitHub Releases

1. Modifiez `APP_VERSION` dans `core/paths.py` (par exemple `1.1.0`), validez et poussez.
2. Créez l'étiquette correspondante et poussez-la : `git tag v1.1.0` puis `git push origin v1.1.0`.
3. Le workflow `.github/workflows/release.yml` vérifie que l'étiquette vaut `v` + `APP_VERSION`, ou `v` + `APP_VERSION` suivi d'un suffixe pour une pré-version, rejoue les tests et l'autotest, construit `NX-DisBuild.exe`, lance son autotest, puis crée la version GitHub Releases avec les notes de version, `NX-DisBuild.exe` et `NX-DisBuild.exe.sha256`. Les notes viennent de `.github/release-notes/<étiquette>.md` si ce fichier existe (par exemple `.github/release-notes/v1.0.0.md`), sinon elles sont générées depuis les commits. Si la version existe déjà, les fichiers joints sont remplacés et les notes sont mises à jour quand le fichier existe. Une étiquette avec suffixe (par exemple `v1.1.0-beta.1` avec `APP_VERSION` = `1.1.0`) est publiée comme pré-version, ignorée par la vérification des mises à jour. Le workflow peut aussi être lancé à la main (onglet Actions → Publication d'une version → Run workflow) avec une étiquette pour remplacer ses fichiers joints et mettre à jour ses notes sans déplacer l'étiquette ; le code et les notes sont lus dans la référence construite (référence du workflow, branche principale par défaut, ou l'étiquette pour une version plus ancienne) et le contrôle `v` + `APP_VERSION` s'applique aussi.

Les applications installées détectent la nouvelle version au lancement (option **Paramètres & sécurité → Général → Vérifier les mises à jour au démarrage**, activée par défaut) ou avec le bouton **Vérifier les mises à jour** dans **Paramètres & sécurité → Données & à propos**. La carte **Mises à jour de NX-DisBuild** affiche alors la version publiée, ses nouveautés et ouvre la page GitHub de la version pour télécharger le nouvel exécutable.

---

## 4. Reconstruire l'exécutable

```bash
.venv\Scripts\python.exe build_exe.py          # construit dist\NX-DisBuild.exe
.venv\Scripts\python.exe build_exe.py --check  # lance --self-test sur l'exécutable et affiche le rapport
```

Fonctionnement de `build_exe.py` :

1. Copie `main.py`, `core/`, `ui/`, `ai/`, `generators/`, `templates/`, `backups/`, `database/`, `security/`, `assets/` dans `build/_stage`
   **sans** le dossier local `discord/` (afin que PyInstaller analyse la vraie bibliothèque `discord.py` du virtualenv).
2. Copie les sources du bot autonome dans `build/_remote_src` (`stage_remote_src()`, liste `REMOTE_FILES`) : `core/__init__.py`, `core/plan.py`,
   `core/permissions.py`, `core/utils.py`, `generators/__init__.py` et `generators/content.py`. Au moment de l'installation sur un VPS,
   `core/vps.py` ajoute à cet envoi trois modules du moteur `discord/` (`__init__.py`, `rest.py`, `runtime.py`, déployés en `nx_discord/`),
   `discord/remote_runner.py` (déployé en `run_bot.py`) et `config.json` (jeton du bot) : 11 fichiers au total.
3. Lance PyInstaller en mode fichier unique sans console, avec :
   - `--add-data "discord;_nx_discord_pkg"` : moteur Discord local embarqué sous l'alias `nx_discord` ;
   - `--add-data "build/_remote_src;_nx_remote_src"` : sources du bot autonome embarquées, envoyées au VPS lors de l'installation ;
   - `paramiko` et ses dépendances (cryptography, bcrypt, PyNaCl) sont embarqués automatiquement car `core/vps.py` importe `paramiko` au chargement ;
   - `--add-data "assets;assets"` : logo et icônes SVG ;
   - `--collect-all keyring --copy-metadata keyring` : accès au Gestionnaire d'identification Windows ;
   - `--collect-submodules discord` et imports cachés `win32ctypes` ;
   - `--hidden-import` pour chaque page `ui.pages.*` et chaque définition `templates.defs.*` : ces modules sont chargés
     dynamiquement (`importlib`), PyInstaller ne les voit pas seul. La liste est produite par `dynamic_hidden_imports()`
     dans `build_exe.py`. Sans eux, l'exe échoue à l'autotest (pages et modèles introuvables) ;
   - `--icon assets/logo.ico` (icône multi-tailles générée par `tools/make_ico.py`).
4. Produit `dist/NX-DisBuild.exe`.

Pour régénérer l'icône : `.venv\Scripts\python.exe tools\make_ico.py`.

---

## 5. Premier démarrage

1. **Paramètres & sécurité → Intelligence artificielle** : enregistrez votre clé API NVIDIA (`nvapi-…`), testez la connexion, actualisez la liste des modèles.
2. **Studio IA** : décrivez votre serveur (ou partez d'un **Modèle** dans la page Modèles) et générez un plan.
3. **Éditeur de serveur / Permissions / Tickets** : personnalisez la structure, les rôles, les accès, les messages et les panneaux de tickets.
4. **Bots Discord** : ajoutez le jeton d'un bot, invitez-le sur votre serveur Discord (créé au préalable par vous dans Discord).
5. **Déploiement** : vérifiez l'accès, lancez une **Simulation**, puis **Déployer sur Discord**.
6. **Bots Discord → fiche du bot → 3. Exécution du bot → Sur un VPS** (facultatif) : cliquez sur **Configurer le VPS…**,
   renseignez l'accès SSH (mot de passe ou clé privée), cliquez sur **Tester la connexion**, enregistrez, puis cliquez sur **Installer sur le VPS**.
   Le bot est alors lancé par le service systemd `nxdisbuild-bot-<id>.service` et reste en ligne quand ce PC est éteint.
7. **Bots Discord → Démarrer le bot** (si le bot tourne sur ce PC, hébergement « Sur ce PC ») : le bot gère alors les tickets, la bienvenue, les réponses automatiques et la modération configurés.

---

## 6. Dépannage

| Symptôme | Cause probable | Solution |
|----------|----------------|----------|
| « Aucune clé API NVIDIA » dans le Studio IA | Clé absente du coffre | Paramètres → Intelligence artificielle → Enregistrer la clé. |
| Test NVIDIA en erreur 401 | Clé invalide / révoquée | Créez une nouvelle clé sur build.nvidia.com et remplacez-la. |
| Test NVIDIA en erreur 402/429 | Crédits insuffisants / limite de débit | Vérifiez votre compte NVIDIA ou patientez avant de réessayer. |
| « Jeton de bot invalide » | Jeton copié incomplet ou révoqué | Portail développeur Discord → Bot → Reset Token, copiez le jeton complet. |
| Le bot ne se connecte pas : « intents privilégiés » | Intents non activés | Portail développeur → Bot → Privileged Gateway Intents : activez *Server Members Intent* et *Message Content Intent*. |
| Déploiement : permissions manquantes | Bot invité sans les droits requis | Réinvitez le bot avec Administrateur ou les permissions listées par « Vérifier l'accès ». |
| Hiérarchie des rôles non appliquée | Rôle du bot trop bas | Placez le rôle du bot au-dessus des rôles à gérer dans Discord → Paramètres du serveur → Rôles. |
| Le panneau de tickets ne répond pas | Bot arrêté ou panneau non publié | Publiez le panneau (page Tickets) et démarrez le bot (page Bots Discord). |
| Test du VPS : « Authentification refusée par le VPS… », « Connexion refusée sur hôte:port » ou « ne répond pas (délai dépassé) » | Adresse, port, identifiant ou mot de passe/clé incorrects ; serveur SSH arrêté, port 22 fermé ou filtre réseau | Vérifiez l'adresse IP, le port SSH, l'utilisateur et le mot de passe. Avec une clé, autorisez la clé publique sur le VPS (`~/.ssh/authorized_keys`). Avec un mot de passe, activez l'authentification par mot de passe dans `sshd_config`. Ouvrez le port 22 dans le pare-feu du VPS. |
| VPS : « n'est pas root et sudo sans mot de passe est refusé » | Compte SSH sans droit d'installation | Utilisez le compte `root`, ou autorisez `sudo` sans mot de passe pour ce compte (`NOPASSWD` dans `sudoers`). |
| VPS : « systemd est introuvable sur ce VPS » | Distribution sans systemd | Utilisez un VPS Linux avec systemd (Debian, Ubuntu, Fedora…). |
| VPS : « Installation de la bibliothèque discord.py impossible » | VPS sans accès Internet ou disque plein | Vérifiez l'accès Internet du VPS et l'espace disque libre. |
| Pastilles « VPS injoignable », « VPS erreur » ou « VPS erreur Discord » | VPS éteint, réseau coupé, service en échec ou connexion Discord refusée | Vérifiez le VPS et l'accès SSH, puis cliquez sur **Journal du VPS** (page Bots Discord) pour voir la cause. L'état se rafraîchit toutes les 25 secondes. |
| « Mise à jour du bot disponible » | Le code du bot installé sur le VPS date d'une version précédente de NX-DisBuild | Cliquez sur **Mettre à jour sur le VPS** dans la fiche du bot, ou sur **Tout mettre à jour sur le VPS** en haut de la page Bots Discord. |
| Tickets, avertissements ou sanctions d'un bot VPS absents de l'application | Synchronisation pas encore faite, bot jamais installé sur le VPS ou VPS injoignable | Cliquez sur **Synchroniser le VPS** (pages Tickets ou Modération & journaux). La synchronisation automatique a lieu toutes les 60 secondes et un message indique la cause de l'échec. La colonne **Origine** indique « VPS · <nom du bot> » ou « Ce PC ». |
| « Discord : état inconnu » ou « État de connexion Discord indisponible » | Bot installé avant l'ajout de l'état de connexion Discord, ou bot figé (plus de battement de cœur depuis 30 s) | Cliquez sur **Mettre à jour sur le VPS** (page Bots Discord, fiche du bot). Si l'état reste inconnu alors que le service est actif, consultez le **Journal du VPS**. |
| Coffre indisponible | Gestionnaire d'identification Windows inaccessible | Vérifiez votre session Windows ; l'application bascule automatiquement sur le chiffrement DPAPI. |
| L'application ne démarre pas | Rapport d'erreur | Consultez `%LOCALAPPDATA%\NX-DisBuild\logs\nxdisbuild.log`. |

---

## 7. Désinstallation

1. Pour chaque bot hébergé sur un VPS : page **Bots Discord → Désinstaller du VPS**. Cela supprime le service `nxdisbuild-bot-<id>.service` et le dossier `/opt/nxdisbuild/bots/<id>` du VPS. L'environnement Python partagé `/opt/nxdisbuild/venv` reste sur le VPS : supprimez-le avec `rm -rf /opt/nxdisbuild` si vous n'utilisez plus l'hébergement VPS.
2. Supprimez `NX-DisBuild.exe`.
3. Supprimez le dossier `%LOCALAPPDATA%\NX-DisBuild` (base, sauvegardes, images, journaux, empreintes SSH `ssh/known_hosts`).
4. Supprimez les secrets du coffre : dans NX-DisBuild, supprimez la clé NVIDIA (Paramètres → IA) et chaque bot (page Bots Discord → Supprimer le bot) avant de désinstaller, ou via le Gestionnaire d'identification Windows → Informations d'identification Windows → Génériques → `NX-DisBuild`. Les secrets du VPS (`vps_password` et `vps_key_passphrase`) ne sont pas supprimés par ces boutons de l'application : effacez-les aussi dans le Gestionnaire d'identification Windows.
