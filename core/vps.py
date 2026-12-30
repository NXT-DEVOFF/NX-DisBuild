"""Hébergement des bots Discord sur un VPS Linux (SSH) à la place de ce PC.

- Configuration : hôte, port, utilisateur, authentification par mot de passe ou clé SSH.
  Le mot de passe et la phrase secrète sont conservés uniquement dans le coffre Windows.
- Transport : SSH (paramiko), sans dépendre du client OpenSSH de Windows.
- Déploiement : le bot autonome (même moteur que sur ce PC), sa configuration (config.json) et la
  bibliothèque discord.py sont installés dans /opt/nxdisbuild, puis lancés par un service systemd
  `nxdisbuild-bot-<id>.service` : le bot tourne alors même quand ce PC est éteint.
- État réel : le bot écrit `status.json` dans son dossier distant (état du service systemd et état de
  connexion à la passerelle Discord). Le statut affiché combine `systemctl is-active` et ce fichier.
"""
from __future__ import annotations

import hashlib
import json
import posixpath
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:  # importé au niveau module pour que PyInstaller embarque paramiko et ses dépendances
    import paramiko  # type: ignore
except Exception:  # pragma: no cover - installation incomplète
    paramiko = None

from core import paths
from core.context import BOT_TOKEN_PREFIX
from core.utils import now_iso

VPS_PASSWORD_SECRET = "vps_password"
VPS_PASSPHRASE_SECRET = "vps_key_passphrase"
REMOTE_BASE = "/opt/nxdisbuild"
SERVICE_PREFIX = "nxdisbuild-bot-"

# Sources Python copiées sur le VPS (en plus du paquet moteur `discord/`).
REMOTE_SOURCE_FILES = (
    "core/__init__.py", "core/plan.py", "core/permissions.py", "core/utils.py",
    "generators/__init__.py", "generators/content.py",
)


class VpsError(Exception):
    """Erreur liée à l'hébergement VPS (message destiné à l'utilisateur)."""

    def __init__(self, message: str, details: str = ""):
        super().__init__(message)
        self.message = message
        self.details = details

    def __str__(self) -> str:
        if self.details:
            return f"{self.message}\n{self.details}".strip()
        return self.message


# ---------------------------------------------------------------------------
# Configuration (paramètres non secrets + coffre Windows pour les secrets)
# ---------------------------------------------------------------------------
@dataclass
class VpsConfig:
    host: str = ""
    port: int = 22
    user: str = "root"
    auth: str = "password"  # "password" | "key"
    key_path: str = ""
    password: str = ""
    passphrase: str = ""

    @property
    def label(self) -> str:
        base = f"{self.user or 'root'}@{self.host or '—'}"
        return base if int(self.port or 22) == 22 else f"{base}:{self.port}"

    def problems(self) -> list[str]:
        errs: list[str] = []
        if not (self.host or "").strip():
            errs.append("Adresse du VPS manquante.")
        if not (self.user or "").strip():
            errs.append("Utilisateur SSH manquant.")
        try:
            port = int(self.port)
        except (TypeError, ValueError):
            port = 0
        if not 1 <= port <= 65535:
            errs.append("Port SSH invalide.")
        if self.auth == "key":
            if not (self.key_path or "").strip():
                errs.append("Fichier de clé SSH manquant.")
            elif not Path(self.key_path).expanduser().is_file():
                errs.append(f"Fichier de clé SSH introuvable : {self.key_path}")
        elif not self.password:
            errs.append("Mot de passe du VPS manquant.")
        return errs

    def ready(self) -> bool:
        return not self.problems()


def load_config(ctx: Any) -> VpsConfig:
    """Lit la configuration du VPS (paramètres + secrets du coffre Windows)."""
    settings = ctx.settings
    host = str(settings.get("vps_host") or "").strip()
    try:
        port = int(settings.get("vps_port") or 22)
    except (TypeError, ValueError):
        port = 22
    user = str(settings.get("vps_user") or "root").strip() or "root"
    auth = str(settings.get("vps_auth") or "password").strip()
    if auth not in ("password", "key"):
        auth = "password"
    key_path = str(settings.get("vps_key_path") or "").strip()
    password = passphrase = ""
    try:
        password = ctx.vault.get_secret(VPS_PASSWORD_SECRET) or ""
        passphrase = ctx.vault.get_secret(VPS_PASSPHRASE_SECRET) or ""
    except Exception:
        pass
    return VpsConfig(host=host, port=port, user=user, auth=auth, key_path=key_path, password=password, passphrase=passphrase)


def save_config(ctx: Any, cfg: VpsConfig) -> None:
    """Enregistre la configuration ; les secrets vont dans le coffre Windows, jamais dans SQLite."""
    ctx.settings.set("vps_host", (cfg.host or "").strip())
    ctx.settings.set("vps_port", int(cfg.port))
    ctx.settings.set("vps_user", (cfg.user or "").strip() or "root")
    ctx.settings.set("vps_auth", "key" if cfg.auth == "key" else "password")
    ctx.settings.set("vps_key_path", (cfg.key_path or "").strip())
    if cfg.auth == "key":
        if cfg.passphrase:
            ctx.vault.set_secret(VPS_PASSPHRASE_SECRET, cfg.passphrase)
        else:
            try:
                ctx.vault.delete_secret(VPS_PASSPHRASE_SECRET)
            except Exception:
                pass
        try:
            ctx.vault.delete_secret(VPS_PASSWORD_SECRET)
        except Exception:
            pass
    else:
        if cfg.password:
            ctx.vault.set_secret(VPS_PASSWORD_SECRET, cfg.password)
        try:
            ctx.vault.delete_secret(VPS_PASSPHRASE_SECRET)
        except Exception:
            pass
    ctx.notify("vps")


def is_configured(cfg: VpsConfig) -> bool:
    return cfg.ready()


def require_config(cfg: VpsConfig) -> None:
    problems = cfg.problems()
    if problems:
        raise VpsError("Configuration du VPS incomplète : " + " ".join(problems))


# ---------------------------------------------------------------------------
# Hébergement choisi pour chaque bot (« local » = ce PC, « vps » = VPS)
# ---------------------------------------------------------------------------
def bot_meta(bot: dict[str, Any] | None) -> dict[str, Any]:
    if not bot:
        return {}
    try:
        data = json.loads(bot.get("config_json") or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def bot_host_mode(bot: dict[str, Any] | None) -> str:
    return "vps" if bot_meta(bot).get("host") == "vps" else "local"


def update_bot_meta(db: Any, bot_id: int, **values: Any) -> None:
    """Met à jour des clés de `bots.config_json` (ex. host=vps, vps_config_hash=…)."""
    bot = db.get_bot(bot_id)
    if bot is None:
        return
    data = bot_meta(bot)
    for key, value in values.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    db.update_bot(bot_id, config_json=json.dumps(data, ensure_ascii=False))


# ---------------------------------------------------------------------------
# Contenu envoyé sur le VPS : configuration du bot + fichiers du moteur
# ---------------------------------------------------------------------------
def remote_token(ctx: Any, bot: dict[str, Any]) -> str:
    ref = bot.get("token_ref") or f"{BOT_TOKEN_PREFIX}{bot['id']}"
    try:
        token = ctx.vault.get_secret(ref) or ""
    except Exception as exc:
        raise VpsError("Impossible de lire le jeton du bot dans le coffre Windows.", str(exc)) from exc
    token = token.strip()
    if not token:
        raise VpsError("Aucun jeton enregistré pour ce bot : ajoutez un jeton avant de l'installer sur le VPS.")
    return token


def build_remote_config(ctx: Any, bot: dict[str, Any]) -> dict[str, Any]:
    """Configuration autonome du bot : configurations de serveurs + systèmes de tickets connus."""
    guilds: dict[str, Any] = {}
    for row in ctx.db.list_guild_configs():
        gid = str(row.get("guild_id") or "")
        if not gid:
            continue
        try:
            channels = json.loads(row.get("channels_json") or "{}")
        except (TypeError, ValueError):
            channels = {}
        if not isinstance(channels, dict):
            channels = {}
        if "channels" not in channels and "roles" not in channels:
            channels = {"channels": channels, "roles": {}}
        try:
            config = json.loads(row.get("config_json") or "{}")
        except (TypeError, ValueError):
            config = {}
        guilds[gid] = {
            "server_id": row.get("server_id"),
            "channels": channels,
            "config": config if isinstance(config, dict) else {},
        }
    systems: list[dict[str, Any]] = []
    for r in ctx.db.list_ticket_systems():
        try:
            tcfg = json.loads(r.get("config_json") or "{}")
        except (TypeError, ValueError):
            tcfg = {}
        systems.append({
            "id": r.get("id"), "key": r.get("key"), "name": r.get("name"), "type": r.get("type"),
            "server_id": r.get("server_id"), "guild_id": r.get("guild_id"),
            "panel_guild_id": r.get("panel_guild_id"), "panel_channel_id": r.get("panel_channel_id"),
            "panel_message_id": r.get("panel_message_id"),
            "config": tcfg if isinstance(tcfg, dict) else {},
        })
    return {
        "bot_id": int(bot["id"]),
        "bot_name": str(bot.get("name") or f"Bot {bot['id']}"),
        "generated_at": now_iso(),
        "guilds": guilds,
        "ticket_systems": systems,
    }


def config_fingerprint(remote_cfg: dict[str, Any], token: str | None = None) -> str:
    """Empreinte stable de la configuration (sans la date de génération) et du jeton (empreinte SHA-256)."""
    data = dict(remote_cfg)
    data.pop("generated_at", None)
    if token:
        data["_token_digest"] = hashlib.sha256(token.encode("utf-8")).hexdigest()
    blob = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def current_fingerprint(ctx: Any, bot: dict[str, Any]) -> str:
    """Empreinte de ce que le VPS devrait avoir (configuration + jeton actuel du bot)."""
    return config_fingerprint(build_remote_config(ctx, bot), token=remote_token(ctx, bot))


def source_files() -> dict[str, Path]:
    """Fichiers locaux à copier sur le VPS : nom distant → chemin local."""
    eng = paths.engine_package_dir()
    root = paths.remote_src_root()
    files: dict[str, Path] = {
        "run_bot.py": eng / "remote_runner.py",
        "nx_discord/__init__.py": eng / "__init__.py",
        "nx_discord/rest.py": eng / "rest.py",
        "nx_discord/runtime.py": eng / "runtime.py",
    }
    for rel in REMOTE_SOURCE_FILES:
        files[rel] = root / rel
    return files


_CODE_FINGERPRINT_CACHE: dict[str, Any] = {"signature": None, "fingerprint": ""}


def code_fingerprint() -> str:
    """Empreinte SHA-256 du code du bot envoyé sur le VPS (sans la configuration ni le jeton).

    Le résultat est mis en cache tant que la liste, la taille et la date de modification des fichiers
    du moteur ne changent pas (le calcul n'est pas refait à chaque rafraîchissement de l'interface).
    """
    files = source_files()
    signature_parts: list[tuple[str, str, int, int]] = []
    for name in sorted(files):
        path = files[name]
        try:
            st = path.stat()
            signature_parts.append((name, str(path), int(st.st_mtime_ns), int(st.st_size)))
        except OSError:
            signature_parts.append((name, str(path), -1, -1))
    signature = tuple(signature_parts)
    if _CODE_FINGERPRINT_CACHE.get("signature") == signature and _CODE_FINGERPRINT_CACHE.get("fingerprint"):
        return str(_CODE_FINGERPRINT_CACHE["fingerprint"])
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(files[name].read_bytes())
        digest.update(b"\0")
    value = digest.hexdigest()
    _CODE_FINGERPRINT_CACHE.update({"signature": signature, "fingerprint": value})
    return value


def code_update_available(bot: dict[str, Any] | None, current: str | None = None) -> bool:
    """Vrai quand le code du bot installé sur le VPS ne correspond plus à cette version de NX-DisBuild.

    - Bot jamais installé (aucune trace d'installation) : pas de mise à jour.
    - Bot installé par une version antérieure (empreinte du code absente) : mise à jour disponible.
    """
    meta = bot_meta(bot)
    if not meta.get("vps_installed_at") and not meta.get("vps_code_hash"):
        return False
    return str(meta.get("vps_code_hash") or "") != (current or code_fingerprint())


def build_bundle(ctx: Any, bot: dict[str, Any], token: str | None = None,
                 remote_cfg: dict[str, Any] | None = None) -> dict[str, bytes]:
    """Contenu complet du bot pour le VPS : {chemin relatif: contenu}."""
    if token is None:
        token = remote_token(ctx, bot)
    remote = dict(remote_cfg) if remote_cfg is not None else build_remote_config(ctx, bot)
    remote["token"] = token
    bundle: dict[str, bytes] = {}
    for name, path in source_files().items():
        if not path.is_file():
            raise VpsError(f"Fichier du moteur introuvable : {name} ({path}).")
        bundle[name] = path.read_bytes()
    bundle["config.json"] = json.dumps(remote, ensure_ascii=False, indent=1).encode("utf-8")
    return bundle


# ---------------------------------------------------------------------------
# Transport SSH
# ---------------------------------------------------------------------------
@dataclass
class ExecResult:
    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0


def _sq(text: str) -> str:
    """Échappe une chaîne pour un littéral shell entre apostrophes."""
    return "'" + str(text).replace("'", "'\"'\"'") + "'"


def service_name(bot_id: int) -> str:
    return f"{SERVICE_PREFIX}{int(bot_id)}.service"


def bot_dir(bot_id: int) -> str:
    return f"{REMOTE_BASE}/bots/{int(bot_id)}"


def _known_hosts_file() -> Path:
    folder = paths.data_root() / "ssh"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "known_hosts"


def _explain_connect_error(exc: BaseException, cfg: VpsConfig) -> str:
    text = str(exc) or exc.__class__.__name__
    low = text.lower()
    nvc = getattr(getattr(paramiko, "ssh_exception", None), "NoValidConnectionsError", None) if paramiko is not None else None
    if nvc is not None and isinstance(exc, nvc):
        sub = list(getattr(exc, "errors", {}).values())
        if any(isinstance(e, ConnectionRefusedError) for e in sub):
            return f"Connexion refusée sur {cfg.host}:{cfg.port}. Vérifiez que le serveur SSH du VPS est actif et que le port est correct."
        if any(isinstance(e, (socket.timeout, TimeoutError)) for e in sub):
            return f"Le VPS {cfg.host}:{cfg.port} ne répond pas (délai dépassé). Vérifiez l'adresse et que le port SSH est ouvert."
        return f"Impossible de joindre le VPS {cfg.host}:{cfg.port}. Vérifiez l'adresse et le port SSH."
    if isinstance(exc, socket.gaierror) or "getaddrinfo" in low or "name or service not known" in low:
        return f"Adresse du VPS introuvable : « {cfg.host} ». Vérifiez l'adresse IP ou le nom de domaine."
    if isinstance(exc, (socket.timeout, TimeoutError)) or "timed out" in low:
        return f"Le VPS {cfg.host}:{cfg.port} ne répond pas (délai dépassé). Vérifiez l'adresse et que le port SSH est ouvert."
    if isinstance(exc, ConnectionRefusedError) or "refused" in low:
        return f"Connexion refusée sur {cfg.host}:{cfg.port}. Vérifiez que le serveur SSH du VPS est actif et que le port est correct."
    if "encrypted" in low or "private key" in low or "passphrase" in low:
        return "Clé SSH illisible ou phrase secrète incorrecte."
    if "banner" in low:
        return f"Le service sur {cfg.host}:{cfg.port} ne semble pas être un serveur SSH."
    return f"Connexion SSH impossible : {text}"


def connect(cfg: VpsConfig, timeout: float = 20.0) -> Any:
    """Ouvre une connexion SSH vers le VPS (mot de passe ou clé privée)."""
    require_config(cfg)
    pk = paramiko
    if pk is None:
        raise VpsError("Le module SSH (paramiko) est absent de cette installation. Réinstallez NX-DisBuild.")
    client = pk.SSHClient()
    known = _known_hosts_file()
    if known.exists():
        try:
            client.load_host_keys(str(known))
        except Exception:
            pass
    client.set_missing_host_key_policy(pk.AutoAddPolicy())
    kwargs: dict[str, Any] = {
        "hostname": cfg.host.strip(), "port": int(cfg.port), "username": cfg.user.strip(),
        "timeout": timeout, "banner_timeout": timeout, "auth_timeout": timeout,
        "look_for_keys": False, "allow_agent": False,
    }
    if cfg.auth == "key":
        kwargs["key_filename"] = str(Path(cfg.key_path).expanduser())
        kwargs["passphrase"] = cfg.passphrase or None
    else:
        kwargs["password"] = cfg.password
    try:
        client.connect(**kwargs)
    except pk.BadHostKeyException as exc:
        client.close()
        raise VpsError(
            "L'empreinte SSH de ce VPS a changé depuis la dernière connexion. Si vous n'avez pas remplacé le serveur, "
            "ne continuez pas ; sinon supprimez le fichier known_hosts du dossier de données de NX-DisBuild."
        ) from exc
    except pk.PasswordRequiredException as exc:
        client.close()
        raise VpsError("La clé SSH est protégée par une phrase secrète : renseignez-la dans la configuration du VPS.") from exc
    except pk.AuthenticationException as exc:
        client.close()
        if cfg.auth == "key":
            raise VpsError("Authentification refusée par le VPS. Vérifiez l'utilisateur et la clé SSH (clé publique autorisée sur le VPS).") from exc
        raise VpsError("Authentification refusée par le VPS. Vérifiez l'utilisateur et le mot de passe.") from exc
    except Exception as exc:
        client.close()
        raise VpsError(_explain_connect_error(exc, cfg)) from exc
    try:
        client.save_host_keys(str(known))
    except Exception:
        pass
    return client


class RemoteSession:
    """Session SSH ouverte : commandes (avec entrée standard) et transferts de fichiers."""

    def __init__(self, cfg: VpsConfig, timeout: float = 20.0):
        self.cfg = cfg
        self.client = connect(cfg, timeout)

    def close(self) -> None:
        try:
            self.client.close()
        except Exception:
            pass

    def __enter__(self) -> "RemoteSession":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def run(self, command: str, *, stdin_bytes: bytes | None = None, timeout: float = 120.0) -> ExecResult:
        try:
            stdin, stdout, stderr = self.client.exec_command(command, timeout=timeout, get_pty=False)
            if stdin_bytes is not None:
                stdin.write(stdin_bytes)
                stdin.flush()
            try:
                stdin.channel.shutdown_write()
            except Exception:
                pass
            out_b = stdout.read()
            err_b = stderr.read()
            code = stdout.channel.recv_exit_status()
        except (socket.timeout, TimeoutError) as exc:
            raise VpsError("Le VPS n'a pas répondu dans le délai imparti.") from exc
        except VpsError:
            raise
        except Exception as exc:
            raise VpsError(f"Commande distante impossible : {exc}") from exc
        return ExecResult(int(code), out_b.decode("utf-8", "replace"), err_b.decode("utf-8", "replace"))

    def run_stream(self, command: str, stdin_text: str, on_line: Callable[[str], None], timeout: float = 600.0) -> tuple[int, str, list[str]]:
        """Exécute une commande en lisant sa sortie ligne par ligne (progression en direct).

        Une exception levée par `on_line` (annulation, VpsError) interrompt la lecture et ferme le canal.
        """
        channel = None
        try:
            stdin, stdout, _stderr = self.client.exec_command(command, timeout=timeout, get_pty=False)
            stdin.write(stdin_text.encode("utf-8"))
            stdin.flush()
            try:
                stdin.channel.shutdown_write()
            except Exception:
                pass
            channel = stdout.channel
            channel.settimeout(0.0)
            lines: list[str] = []
            buf = b""

            def _emit(raw: bytes) -> None:
                line = raw.decode("utf-8", "replace").rstrip("\r")
                lines.append(line)
                on_line(line)

            while True:
                if channel.recv_ready():
                    chunk = channel.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        raw, buf = buf.split(b"\n", 1)
                        _emit(raw)
                elif channel.exit_status_ready():
                    time.sleep(0.05)
                    if not channel.recv_ready():
                        if buf:
                            _emit(buf)
                            buf = b""
                        break
                else:
                    time.sleep(0.05)
            code = channel.recv_exit_status()
            err = ""
            while channel.recv_stderr_ready():
                part = channel.recv_stderr(65536)
                if not part:
                    break
                err += part.decode("utf-8", "replace")
            return int(code), err, lines
        except VpsError:
            raise
        except (socket.timeout, TimeoutError) as exc:
            raise VpsError("Le VPS n'a pas répondu dans le délai imparti pendant l'opération.") from exc
        except Exception as exc:
            raise VpsError(f"Exécution de la commande distante impossible : {exc}") from exc
        finally:
            if channel is not None:
                try:
                    channel.close()
                except Exception:
                    pass

    def put(self, remote_path: str, data: bytes) -> None:
        parent = posixpath.dirname(remote_path)
        cmd = f"mkdir -p {_sq(parent)} && cat > {_sq(remote_path)}"
        res = self.run(cmd, stdin_bytes=data, timeout=60)
        if res.code != 0:
            raise VpsError(f"Transfert du fichier {posixpath.basename(remote_path)} impossible.", (res.err or res.out).strip())


# ---------------------------------------------------------------------------
# Diagnostic, statut, actions, journal
# ---------------------------------------------------------------------------
_SUDO_PREAMBLE = """SUDO=""
if [ "$(id -u)" -ne 0 ]; then
  SUDO="sudo -n"
  if ! $SUDO true >/dev/null 2>&1; then echo "NX_PRIV=no"; exit 0; fi
fi
"""

DIAG_SCRIPT = r'''echo "NX_PING=$(id -un 2>/dev/null || echo inconnu)"
if [ -r /etc/os-release ]; then (. /etc/os-release 2>/dev/null; echo "NX_OS=$PRETTY_NAME"); else echo "NX_OS=$(uname -sr 2>/dev/null)"; fi
echo "NX_UID=$(id -u 2>/dev/null)"
if [ "$(id -u)" = "0" ] || sudo -n true >/dev/null 2>&1; then echo "NX_PRIV=yes"; else echo "NX_PRIV=no"; fi
if command -v python3 >/dev/null 2>&1; then echo "NX_PY=$(python3 --version 2>&1 | head -n 1)"; else echo "NX_PY=none"; fi
if command -v systemctl >/dev/null 2>&1; then echo "NX_SYSTEMD=yes"; else echo "NX_SYSTEMD=no"; fi
echo "NX_DISK=$(df -Pk / 2>/dev/null | awk 'NR==2 {print $4}')"
echo "NX_MEM=$(awk '/MemTotal/ {print $2}' /proc/meminfo 2>/dev/null)"
echo "NX_DONE=1"
'''


def _parse_markers(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("NX_") and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def _human_kb(kb: int) -> str:
    if kb <= 0:
        return "?"
    if kb >= 1024 * 1024:
        return f"{kb / 1024 / 1024:.1f} Go"
    return f"{max(1, kb // 1024)} Mo"


def test_connection(cfg: VpsConfig) -> dict[str, Any]:
    """Teste la connexion SSH et résume le VPS (système, Python, systemd, privilèges, espace)."""
    with RemoteSession(cfg) as remote:
        res = remote.run(DIAG_SCRIPT, timeout=40)
    data = _parse_markers(res.out)
    if not data:
        detail = (res.err or res.out).strip()
        raise VpsError("Le diagnostic du VPS n'a pas répondu correctement.", detail)
    user = data.get("NX_PING") or cfg.user
    uid = data.get("NX_UID") or ""
    privileged = data.get("NX_PRIV") == "yes"
    systemd_ok = data.get("NX_SYSTEMD") == "yes"
    python = data.get("NX_PY") or "none"
    try:
        disk_kb = int(data.get("NX_DISK") or 0)
    except ValueError:
        disk_kb = 0
    try:
        mem_kb = int(data.get("NX_MEM") or 0)
    except ValueError:
        mem_kb = 0
    os_name = data.get("NX_OS") or "Linux"
    warnings: list[str] = []
    if not privileged:
        warnings.append("Le compte n'est pas root et « sudo » sans mot de passe est refusé : utilisez le compte root (ou autorisez sudo sans mot de passe) pour installer le bot.")
    if not systemd_ok:
        warnings.append("systemd est introuvable sur ce VPS : l'installation automatique en service n'est pas possible sur cette distribution.")
    if python == "none":
        warnings.append("Python 3 est absent : il sera installé automatiquement pendant l'installation (apt, dnf, yum ou apk).")
    if disk_kb and disk_kb < 1024 * 1024:
        warnings.append(f"Espace disque faible sur le VPS ({_human_kb(disk_kb)} libres) : prévoyez au moins 1 Go libre.")
    if mem_kb and mem_kb < 256 * 1024:
        warnings.append(f"Mémoire faible sur le VPS ({_human_kb(mem_kb)}) : le bot peut manquer de mémoire.")
    py_txt = python if python != "none" else "Python 3 absent (installation automatique)"
    parts = [f"{os_name} ({user}{', root' if uid == '0' else ''})", py_txt, "systemd présent" if systemd_ok else "systemd absent"]
    if disk_kb:
        parts.append(f"{_human_kb(disk_kb)} libres")
    summary = "Connexion réussie : " + ", ".join(parts) + "."
    return {
        "host": cfg.host, "port": cfg.port, "user": user, "os": os_name, "uid": uid,
        "privileged": privileged, "python": python, "systemd": systemd_ok,
        "disk_kb": disk_kb, "mem_kb": mem_kb, "warnings": warnings, "summary": summary,
        "ok": privileged and systemd_ok,
    }


# Un fichier status.json plus vieux que ce délai est considéré comme figé (le bot ne signale plus son état).
STATUS_STALE_SECONDS = 30
_DISCORD_CONNECTIONS = ("connected", "connecting", "reconnecting", "disconnected", "error")
_DISCORD_CONNECTION_LABELS = {
    "connected": "connecté", "connecting": "connexion en cours", "reconnecting": "reconnexion en cours",
    "disconnected": "déconnecté", "error": "erreur", "unknown": "inconnu",
}


# Lecture de status.json sur le VPS (état réel écrit par le bot) : bloc commun au statut et aux actions.
_READ_STATUS_SH = (
    'if [ -f "$APPDIR/status.json" ]; then\n'
    '  echo "NX_NOW=$(date +%s)"\n'
    '  echo "NX_STATUS_BEGIN"\n'
    '  $SUDO cat "$APPDIR/status.json" 2>/dev/null || true\n'
    '  echo\n'
    '  echo "NX_STATUS_END"\n'
    'fi\n'
)


def _status_script(bot_id: int) -> str:
    svc = service_name(bot_id)
    appdir = bot_dir(bot_id)
    return (
        _SUDO_PREAMBLE
        + f"SVC={_sq(svc)}\n"
        + 'UNIT="/etc/systemd/system/$SVC"\n'
        + f"APPDIR={_sq(appdir)}\n"
        + 'if [ ! -f "$UNIT" ]; then echo "NX_STATE=not_installed"; exit 0; fi\n'
        + 'echo "NX_STATE=$($SUDO systemctl is-active "$SVC" 2>/dev/null || true)"\n'
        + 'echo "NX_ENABLED=$($SUDO systemctl is-enabled "$SVC" 2>/dev/null || true)"\n'
        + 'echo "NX_SINCE=$($SUDO systemctl show -p ActiveEnterTimestamp --value "$SVC" 2>/dev/null || true)"\n'
        + _READ_STATUS_SH
    )


def _extract_remote_status(out: str) -> tuple[dict[str, Any] | None, int, bool]:
    """Extrait status.json (écrit par le bot sur le VPS), l'heure du VPS et la présence du bloc."""
    lines = (out or "").splitlines()
    begin: int | None = None
    end: int | None = None
    for idx, line in enumerate(lines):
        text = line.strip()
        if text == "NX_STATUS_BEGIN" and begin is None:
            begin = idx
        elif text == "NX_STATUS_END" and begin is not None:
            end = idx
            break
    data = _parse_markers(out)
    try:
        now = int(float(data.get("NX_NOW") or 0))
    except (TypeError, ValueError):
        now = 0
    if begin is None or end is None:
        return None, now, False
    raw = "\n".join(lines[begin + 1:end]).strip()
    if not raw:
        return None, now, True
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return None, now, True
    return (payload if isinstance(payload, dict) else None), now, True


def _discord_unknown(message: str) -> dict[str, Any]:
    return {"state": "unknown", "connected": False, "user": "", "message": message, "age": None, "stale": False}


def _payload_connection(payload: dict[str, Any]) -> str:
    conn = str(payload.get("connection") or "").strip().lower()
    if conn in _DISCORD_CONNECTIONS:
        return conn
    state = str(payload.get("state") or "").strip().lower()
    return {"running": "connected", "starting": "connecting", "error": "error", "stopped": "disconnected"}.get(state, "unknown")


def _parse_discord_status(service_state: str, payload: dict[str, Any] | None, now: int, present: bool = False) -> dict[str, Any]:
    """État réel de connexion Discord : d'après status.json quand le service tourne, sinon selon systemd."""
    if service_state == "not_installed":
        return _discord_unknown("Bot non installé sur le VPS.")
    if service_state == "unknown":
        return _discord_unknown("État de connexion Discord inconnu.")
    conn = _payload_connection(payload) if payload else "unknown"
    user = str((payload or {}).get("user") or "").strip()
    payload_msg = str((payload or {}).get("message") or "").strip()
    payload_state = str((payload or {}).get("state") or "").strip().lower()
    age: int | None = None
    updated = (payload or {}).get("updated_at")
    if isinstance(updated, (int, float)) and now:
        age = max(0, int(now - float(updated)))
    fresh = age is not None and age <= STATUS_STALE_SECONDS
    result: dict[str, Any] = {"state": "unknown", "connected": False, "user": user, "age": age,
                              "stale": not fresh, "message": ""}
    if service_state == "stopped":
        if payload and conn == "error":
            result.update(state="error", message=payload_msg or "Erreur de connexion Discord lors du dernier démarrage.")
        else:
            result.update(state="disconnected", message="Non connecté à Discord (service arrêté sur le VPS).")
        return result
    if service_state == "error":
        msg = "Le service est en erreur sur le VPS : le bot n'est pas connecté à Discord."
        if payload and conn == "error" and payload_msg:
            msg += f" Dernière erreur : {payload_msg}"
        result.update(state="error", message=msg)
        return result
    if service_state == "starting":
        result.update(state="connecting", stale=False, message="Connexion à Discord en cours…")
        return result
    # Service actif : seul le fichier écrit par le bot donne l'état réel de la passerelle Discord.
    if payload is None:
        if present:
            return _discord_unknown("Fichier d'état du bot illisible : consultez le journal du VPS.")
        return _discord_unknown(
            "État de connexion Discord indisponible : le bot ne l'a pas encore signalé. "
            "Patientez quelques secondes ou mettez à jour le bot sur le VPS."
        )
    if not fresh:
        last = _DISCORD_CONNECTION_LABELS.get(conn, "inconnu")
        result.update(stale=True,
                      message=f"Le bot ne signale plus sa connexion Discord (dernier état : {last}). Vérifiez le journal du VPS.")
        return result
    result["stale"] = False
    if payload_state in ("stopped", "error") and conn in ("disconnected", "error"):
        # Ancien fichier d'un arrêt ou d'une erreur précédente : le service vient de redémarrer, le bot se connecte.
        result.update(state="connecting", message="Connexion à Discord en cours…")
    elif conn == "connected":
        result.update(state="connected", connected=True,
                      message=f"Connecté à Discord en tant que {user}." if user else "Connecté à Discord.")
    elif conn == "connecting":
        result.update(state="connecting", message="Connexion à Discord…")
    elif conn == "reconnecting":
        result.update(state="reconnecting", message=payload_msg or "Déconnexion de Discord : tentative de reconnexion…")
    elif conn == "disconnected":
        result.update(state="disconnected", message=payload_msg or "Déconnecté de Discord.")
    elif conn == "error":
        result.update(state="error", message=payload_msg or "Erreur de connexion Discord.")
    else:
        result.update(message="État de connexion Discord inconnu.")
    return result


def _parse_status(out: str) -> dict[str, Any]:
    data = _parse_markers(out)
    if data.get("NX_PRIV") == "no":
        return {
            "state": "unknown", "raw": "unknown", "enabled": "",
            "message": "Accès root ou sudo sans mot de passe nécessaire sur le VPS.",
            "discord": _discord_unknown("Accès root ou sudo nécessaire pour lire l'état de connexion Discord."),
        }
    raw = data.get("NX_STATE") or "unknown"
    enabled = data.get("NX_ENABLED") or ""
    payload, now, present = _extract_remote_status(out)
    if raw == "not_installed":
        base = {"state": "not_installed", "raw": raw, "enabled": "", "message": "Non installé sur le VPS"}
    elif raw == "active":
        since = (data.get("NX_SINCE") or "").strip()
        message = "Actif sur le VPS" + (f" depuis le {since}" if since else "")
        base = {"state": "running", "raw": raw, "enabled": enabled, "message": message}
    elif raw in ("activating", "reloading"):
        base = {"state": "starting", "raw": raw, "enabled": enabled, "message": "Démarrage sur le VPS…"}
    elif raw == "failed":
        base = {"state": "error", "raw": raw, "enabled": enabled, "message": "Erreur du service sur le VPS (consultez le journal du VPS)."}
    elif raw in ("inactive", "deactivating"):
        base = {"state": "stopped", "raw": raw, "enabled": enabled, "message": "Arrêté sur le VPS"}
    else:
        base = {"state": "unknown", "raw": raw, "enabled": enabled, "message": f"État du VPS inconnu ({raw})"}
    base["discord"] = _parse_discord_status(base["state"], payload, now, present)
    return base


def _status_with(remote: RemoteSession, bot_id: int) -> dict[str, Any]:
    res = remote.run(_status_script(bot_id), timeout=40)
    return _parse_status(res.out)


def bot_status(cfg: VpsConfig, bot_id: int) -> dict[str, Any]:
    with RemoteSession(cfg) as remote:
        return _status_with(remote, bot_id)


def status_many(cfg: VpsConfig, bot_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Interroge l'état de plusieurs bots avec une seule connexion SSH."""
    out: dict[int, dict[str, Any]] = {}
    if not bot_ids:
        return out
    with RemoteSession(cfg) as remote:
        for bid in bot_ids:
            out[int(bid)] = _status_with(remote, int(bid))
    return out


def _simple_action_script(bot_id: int, verb: str) -> str:
    svc = service_name(bot_id)
    appdir = bot_dir(bot_id)
    return (
        _SUDO_PREAMBLE
        + f"SVC={_sq(svc)}\n"
        + 'UNIT="/etc/systemd/system/$SVC"\n'
        + f"APPDIR={_sq(appdir)}\n"
        + 'if [ ! -f "$UNIT" ]; then echo "NX_ERR:Le bot n\'est pas installé sur ce VPS. Cliquez d\'abord sur « Installer sur le VPS »."; exit 2; fi\n'
        + f'if ! $SUDO systemctl {verb} "$SVC" >/dev/null 2>&1; then\n'
        + '  echo "NX_ERR:La commande systemctl a échoué sur le VPS."\n'
        + '  $SUDO journalctl -u "$SVC" -n 8 --no-pager -o cat 2>/dev/null | while IFS= read -r line; do echo "NX_ERR:$line"; done\n'
        + '  exit 3\n'
        + 'fi\n'
        + 'sleep 2\n'
        + 'ST=$($SUDO systemctl is-active "$SVC" 2>/dev/null || true)\n'
        + 'echo "NX_STATE=$ST"\n'
        + _READ_STATUS_SH
        + 'if [ "$ST" != "active" ] && [ "$ST" != "activating" ]; then\n'
        + '  $SUDO journalctl -u "$SVC" -n 8 --no-pager -o cat 2>/dev/null | while IFS= read -r line; do echo "NX_LOG:$line"; done\n'
        + 'fi\n'
    )


def _uninstall_script(bot_id: int) -> str:
    svc = service_name(bot_id)
    appdir = bot_dir(bot_id)
    return (
        _SUDO_PREAMBLE
        + f"SVC={_sq(svc)}\n"
        + f"APPDIR={_sq(appdir)}\n"
        + '$SUDO systemctl disable --now "$SVC" >/dev/null 2>&1 || true\n'
        + '$SUDO rm -f "/etc/systemd/system/$SVC"\n'
        + '$SUDO systemctl daemon-reload >/dev/null 2>&1 || true\n'
        + '$SUDO rm -rf "$APPDIR"\n'
        + 'echo "NX_UNINSTALL_OK"\n'
        + 'echo "NX_STATE=not_installed"\n'
    )


def bot_action(cfg: VpsConfig, bot_id: int, action: str) -> dict[str, Any]:
    """Démarre, arrête ou désinstalle le service du bot sur le VPS."""
    action = str(action or "").strip().lower()
    if action not in ("start", "stop", "uninstall"):
        raise VpsError(f"Action VPS inconnue : {action}.")
    if action == "uninstall":
        script = _uninstall_script(bot_id)
    else:
        script = _simple_action_script(bot_id, action)
    with RemoteSession(cfg) as remote:
        res = remote.run(script, timeout=90 if action == "uninstall" else 60)
    lines = [ln.strip() for ln in res.out.splitlines()]
    errors = [ln[7:].strip() for ln in lines if ln.startswith("NX_ERR:")]
    logs = [ln[7:].strip() for ln in lines if ln.startswith("NX_LOG:")]
    if action == "uninstall":
        if res.code != 0 or "NX_UNINSTALL_OK" not in lines:
            raise VpsError("La désinstallation du VPS a échoué.", "\n".join(errors) or (res.err or res.out).strip())
        return _parse_status(res.out)
    if res.code != 0 or errors:
        raise VpsError(
            "Le démarrage du bot sur le VPS a échoué." if action == "start" else "L'arrêt du bot sur le VPS a échoué.",
            "\n".join(errors) or (res.err or res.out).strip(),
        )
    status = _parse_status(res.out)
    status["logs"] = "\n".join(logs[-8:])
    return status


def fetch_logs(cfg: VpsConfig, bot_id: int, lines: int = 120) -> str:
    """Dernières lignes du journal systemd du bot sur le VPS."""
    svc = service_name(bot_id)
    n = max(10, min(int(lines or 120), 400))
    script = (
        _SUDO_PREAMBLE
        + f"SVC={_sq(svc)}\n"
        + 'UNIT="/etc/systemd/system/$SVC"\n'
        + 'if [ ! -f "$UNIT" ]; then echo "NX_ERR:Le bot n\'est pas installé sur ce VPS."; exit 2; fi\n'
        + f'$SUDO journalctl -u "$SVC" -n {n} --no-pager -o cat 2>/dev/null || true\n'
    )
    with RemoteSession(cfg) as remote:
        res = remote.run(script, timeout=45)
    text = (res.out or "").strip()
    err_lines = [ln[7:].strip() for ln in text.splitlines() if ln.startswith("NX_ERR:")]
    if err_lines or res.code == 2:
        raise VpsError("Journal du VPS indisponible.", "\n".join(err_lines) or (res.err or "").strip())
    return text


# ---------------------------------------------------------------------------
# Script d'installation (exécuté sur le VPS via « sh -s »)
# ---------------------------------------------------------------------------
_INSTALL_TEMPLATE = r'''BOT_ID=@BOT_ID@
SVC="nxdisbuild-bot-${BOT_ID}.service"
UNIT="/etc/systemd/system/${SVC}"
BASE="/opt/nxdisbuild"
VENV="$BASE/venv"
APPDIR="$BASE/bots/${BOT_ID}"
SRC=@SRC@
SUDO=""
if [ "$(id -u)" -ne 0 ]; then
  SUDO="sudo -n"
  if ! $SUDO true >/dev/null 2>&1; then
    echo "NX_ERR:L'utilisateur $(id -un) n'est pas root et sudo sans mot de passe est refusé. Utilisez le compte root."
    exit 3
  fi
fi
fail() { echo "NX_ERR:$1"; exit 1; }
cleanup() { rm -rf "$SRC" >/dev/null 2>&1 || true; }
trap cleanup EXIT
if ! command -v systemctl >/dev/null 2>&1; then
  fail "systemd est introuvable sur ce VPS : distribution non prise en charge pour un service automatique."
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "NX_STEP:Installation de Python 3 (paquets du système)…"
  if command -v apt-get >/dev/null 2>&1; then
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get update -qq >/dev/null 2>&1 || true
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv python3-pip >/dev/null 2>&1 || fail "Installation de Python 3 impossible (apt-get)."
  elif command -v dnf >/dev/null 2>&1; then
    $SUDO dnf install -y -q python3 python3-pip >/dev/null 2>&1 || fail "Installation de Python 3 impossible (dnf)."
  elif command -v yum >/dev/null 2>&1; then
    $SUDO yum install -y -q python3 python3-pip >/dev/null 2>&1 || fail "Installation de Python 3 impossible (yum)."
  elif command -v apk >/dev/null 2>&1; then
    $SUDO apk add --no-cache python3 py3-pip >/dev/null 2>&1 || fail "Installation de Python 3 impossible (apk)."
  else
    fail "python3 est introuvable et aucun gestionnaire de paquets connu (apt, dnf, yum, apk) n'a été trouvé."
  fi
  command -v python3 >/dev/null 2>&1 || fail "python3 reste introuvable après installation."
fi
echo "NX_STEP:Python $($SUDO python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || echo 3) détecté."
if [ ! -x "$VENV/bin/python" ]; then
  echo "NX_STEP:Création de l'environnement Python isolé…"
  $SUDO mkdir -p "$BASE"
  if ! $SUDO python3 -m venv "$VENV" >/dev/null 2>&1; then
    if command -v apt-get >/dev/null 2>&1; then
      $SUDO env DEBIAN_FRONTEND=noninteractive apt-get update -qq >/dev/null 2>&1 || true
      $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv >/dev/null 2>&1 || true
    elif command -v dnf >/dev/null 2>&1; then
      $SUDO dnf install -y -q python3-pip >/dev/null 2>&1 || true
    elif command -v yum >/dev/null 2>&1; then
      $SUDO yum install -y -q python3-pip >/dev/null 2>&1 || true
    fi
    $SUDO rm -rf "$VENV"
    $SUDO python3 -m venv "$VENV" >/dev/null 2>&1 || fail "Création de l'environnement Python impossible (paquet python3-venv manquant ?)."
  fi
fi
echo "NX_STEP:Installation des fichiers du bot…"
$SUDO rm -rf "$APPDIR"
$SUDO mkdir -p "$APPDIR"
$SUDO cp -R "$SRC/." "$APPDIR/" || fail "Copie des fichiers du bot impossible."
$SUDO chmod -R go-rwx "$APPDIR" || true
$SUDO chmod 600 "$APPDIR/config.json" || fail "Protection du fichier de configuration impossible."
echo "NX_STEP:Installation de la bibliothèque discord.py…"
PIPLOG="/tmp/nxdisbuild_pip_$$.log"
if ! $SUDO "$VENV/bin/pip" install --quiet --disable-pip-version-check "discord.py>=2.4,<3" >"$PIPLOG" 2>&1; then
  tail -n 6 "$PIPLOG" | while IFS= read -r line; do echo "NX_ERR:$line"; done
  rm -f "$PIPLOG" >/dev/null 2>&1 || true
  fail "Installation de la bibliothèque discord.py impossible (accès Internet du VPS ou espace disque insuffisant)."
fi
rm -f "$PIPLOG" >/dev/null 2>&1 || true
echo "NX_STEP:Configuration du service systemd…"
$SUDO tee "$UNIT" >/dev/null <<UNITEOF
[Unit]
Description=NX-DisBuild - bot Discord ${BOT_ID}
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${APPDIR}
ExecStart=${VENV}/bin/python ${APPDIR}/run_bot.py
Restart=on-failure
RestartSec=10
Environment=PYTHONUNBUFFERED=1
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
UNITEOF
$SUDO systemctl daemon-reload >/dev/null 2>&1 || fail "systemctl daemon-reload a échoué sur le VPS."
$SUDO systemctl enable "$SVC" >/dev/null 2>&1 || true
echo "NX_STEP:Démarrage du service…"
$SUDO systemctl restart "$SVC" >/dev/null 2>&1 || fail "Le service n'a pas pu être démarré sur le VPS."
sleep 2
STATE=$($SUDO systemctl is-active "$SVC" 2>/dev/null || true)
echo "NX_STATE=$STATE"
if [ "$STATE" != "active" ] && [ "$STATE" != "activating" ] && [ "$STATE" != "reloading" ]; then
  $SUDO journalctl -u "$SVC" -n 8 --no-pager -o cat 2>/dev/null | while IFS= read -r line; do echo "NX_ERR:$line"; done
  fail "Le service s'est arrêté juste après le démarrage (jeton refusé ou erreur au démarrage)."
fi
echo "NX_INSTALL_OK"
'''


def install_script(bot_id: int, src_dir: str) -> str:
    """Script shell d'installation du bot sur le VPS (fichiers déjà envoyés dans src_dir)."""
    return _INSTALL_TEMPLATE.replace("@BOT_ID@", str(int(bot_id))).replace("@SRC@", _sq(src_dir))


def install_bot(ctx: Any, bot_id: int, cfg: VpsConfig, progress: Callable[[str], None] | None = None,
                is_cancelled: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Envoie le bot et sa configuration sur le VPS puis installe et démarre le service systemd."""
    def step(msg: str) -> None:
        if progress is not None:
            try:
                progress(msg)
            except Exception:
                pass

    def check_cancel() -> None:
        if is_cancelled is not None and is_cancelled():
            raise VpsError("Installation annulée.")

    bot = ctx.db.get_bot(bot_id)
    if not bot:
        raise VpsError("Bot introuvable.")
    require_config(cfg)
    step("Préparation des fichiers du bot…")
    token = remote_token(ctx, bot)
    remote_cfg = build_remote_config(ctx, bot)
    fingerprint = config_fingerprint(remote_cfg, token=token)
    code_hash = code_fingerprint()
    bundle = build_bundle(ctx, bot, token=token, remote_cfg=remote_cfg)
    check_cancel()
    steps: list[str] = []
    with RemoteSession(cfg) as remote:
        step("Connexion au VPS…")
        res = remote.run("mktemp -d /tmp/nxdisbuild.XXXXXX", timeout=30)
        tmpdir = (res.out.strip().splitlines() or [""])[0].strip()
        if res.code != 0 or not tmpdir.startswith("/tmp/"):
            raise VpsError("Impossible de créer un dossier temporaire sur le VPS.", (res.err or res.out).strip())
        try:
            step("Envoi des fichiers du bot…")
            for rel in sorted(bundle):
                check_cancel()
                remote.put(f"{tmpdir}/{rel}", bundle[rel])
            check_cancel()
            script = install_script(bot_id, tmpdir)

            def on_line(line: str) -> None:
                check_cancel()
                if line.startswith("NX_STEP:"):
                    text = line[8:].strip()
                    steps.append(text)
                    step(text)

            step("Installation sur le VPS (Python, discord.py, service systemd)…")
            code, err, lines = remote.run_stream("sh -s", script, on_line, timeout=600)
            err_lines = [ln[7:].strip() for ln in lines if ln.startswith("NX_ERR:")]
            if code != 0 or "NX_INSTALL_OK" not in lines:
                detail = "\n".join(err_lines) or err.strip() or "\n".join(lines[-8:])
                raise VpsError("L'installation sur le VPS a échoué.", detail)
        finally:
            try:
                remote.run(f"rm -rf {_sq(tmpdir)}", timeout=20)
            except Exception:
                pass
        status = _status_with(remote, bot_id)
    return {
        "state": status.get("state") or "unknown",
        "message": status.get("message") or "",
        "enabled": status.get("enabled") or "",
        "discord": status.get("discord") or {},
        "config_hash": fingerprint,
        "code_hash": code_hash,
        "steps": steps,
    }


# ---------------------------------------------------------------------------
# Activité des bots hébergés sur le VPS : tickets, avertissements, sanctions
# ---------------------------------------------------------------------------
_ACTIVITY_BEGIN = "NX_ACTIVITY_BEGIN"
_ACTIVITY_END = "NX_ACTIVITY_END"
_ACTIVITY_LIMIT = 2000

# Script Python exécuté sur le VPS (entrée standard) : lit state.db en lecture seule et l'écrit en JSON.
_ACTIVITY_PY = r'''import json, os, sqlite3, sys
path = sys.argv[1]
out = {"tickets": [], "warnings": [], "sanctions": []}
if os.path.isfile(path):
    try:
        con = sqlite3.connect("file:" + path + "?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        for key in ("tickets", "warnings", "sanctions"):
            try:
                rows = con.execute("SELECT * FROM " + key + " ORDER BY id DESC LIMIT @LIMIT@").fetchall()
            except sqlite3.Error:
                rows = []
            out[key] = [dict(r) for r in rows]
        con.close()
    except sqlite3.Error as exc:
        sys.stderr.write(str(exc))
        sys.exit(1)
print(json.dumps(out, ensure_ascii=False))
'''.replace("@LIMIT@", str(_ACTIVITY_LIMIT))


def _activity_command(bot_id: int) -> str:
    path = posixpath.join(bot_dir(bot_id), "state.db")
    return (
        f"echo {_ACTIVITY_BEGIN}\n"
        f"PY={_sq(REMOTE_BASE + '/venv/bin/python')}\n"
        '[ -x "$PY" ] || PY=python3\n'
        f'"$PY" - {_sq(path)}\n'
        f"echo {_ACTIVITY_END}\n"
    )


def _extract_activity(out: str) -> dict[str, Any] | None:
    """Extrait le JSON d'activité (tickets, avertissements, sanctions) entre les marqueurs de sortie."""
    lines = (out or "").splitlines()
    begin: int | None = None
    end: int | None = None
    for idx, line in enumerate(lines):
        text = line.strip()
        if text == _ACTIVITY_BEGIN and begin is None:
            begin = idx
        elif text == _ACTIVITY_END and begin is not None:
            end = idx
            break
    if begin is None or end is None:
        return None
    raw = "\n".join(lines[begin + 1:end]).strip()
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    result: dict[str, Any] = {}
    for key in ("tickets", "warnings", "sanctions"):
        value = payload.get(key)
        result[key] = value if isinstance(value, list) else []
    return result


def _activity_with(remote: RemoteSession, bot_id: int) -> dict[str, Any]:
    res = remote.run(_activity_command(bot_id), stdin_bytes=_ACTIVITY_PY.encode("utf-8"), timeout=60)
    data = _extract_activity(res.out)
    if data is None:
        detail = (res.err or res.out).strip()
        raise VpsError(f"Lecture de l'activité du bot {bot_id} sur le VPS impossible.", detail[-400:])
    return data


def hosted_bot_ids(ctx: Any) -> list[int]:
    """Identifiants des bots installés sur le VPS (hébergement VPS et trace d'installation)."""
    ids: list[int] = []
    for bot in ctx.db.list_bots():
        meta = bot_meta(bot)
        if meta.get("host") != "vps":
            continue
        if meta.get("vps_installed_at") or meta.get("vps_config_hash") or meta.get("vps_code_hash"):
            ids.append(int(bot["id"]))
    return ids


def activity_origin_label(ctx: Any, row: dict[str, Any], bots: dict[int, Any] | None = None) -> str:
    """Origine affichée pour une ligne d'activité : « VPS · <nom du bot> » ou « Ce PC ».

    `bots` (bot_id → ligne bots) évite une requête SQL par cellule quand il est fourni.
    """
    try:
        bid = int(row.get("source_bot_id") or 0)
    except (TypeError, ValueError):
        bid = 0
    if bid <= 0:
        return "Ce PC"
    bot = bots.get(bid) if bots is not None else ctx.db.get_bot(bid)
    name = str((bot or {}).get("name") or "").strip()
    return f"VPS · {name}" if name else f"VPS · bot #{bid}"


def sync_activity(ctx: Any, cfg: VpsConfig, bot_ids: list[int] | None = None) -> dict[str, Any]:
    """Synchronise dans la base locale les tickets, avertissements et sanctions des bots hébergés sur le VPS.

    Une seule connexion SSH est ouverte pour tous les bots. Un bot illisible n'empêche pas les autres ;
    son erreur est placée dans `errors[bot_id]`. Retourne les compteurs d'ajouts et de mises à jour,
    ainsi que `new` (lignes nouvellement importées, utilisées pour les alertes Windows).
    """
    require_config(cfg)
    ids = [int(b) for b in (bot_ids if bot_ids is not None else hosted_bot_ids(ctx))]
    result: dict[str, Any] = {
        "bots": 0,
        "tickets": {"added": 0, "updated": 0},
        "warnings": {"added": 0, "updated": 0},
        "sanctions": {"added": 0, "updated": 0},
        "new": {"tickets": [], "warnings": [], "sanctions": []},
        "errors": {},
    }
    if not ids:
        return result
    with RemoteSession(cfg) as remote:
        for bid in ids:
            try:
                activity = _activity_with(remote, bid)
            except VpsError as exc:
                result["errors"][bid] = exc.details or exc.message
                continue
            new_items: list[dict[str, Any]] = []
            counts = ctx.db.apply_vps_activity(bid, activity, new_items)
            for key in ("tickets", "warnings", "sanctions"):
                result[key]["added"] += int(counts[key]["added"])
                result[key]["updated"] += int(counts[key]["updated"])
            for item in new_items:
                bucket = result["new"].get(item.get("kind"))
                if isinstance(bucket, list):
                    bucket.append(item)
            result["bots"] += 1
    added = sum(result[k]["added"] for k in ("tickets", "warnings", "sanctions"))
    updated = sum(result[k]["updated"] for k in ("tickets", "warnings", "sanctions"))
    result["added"] = added
    result["updated"] = updated
    result["changed"] = [k for k in ("tickets", "warnings", "sanctions") if result[k]["added"] or result[k]["updated"]]
    # Le journal n'est écrit que lorsqu'une donnée change (pas d'entrée répétée chaque minute en cas d'échec).
    if added or updated:
        ctx.log("bot", "Activité VPS synchronisée", f"{result['bots']} bot(s) interrogé(s)",
                "warning" if result["errors"] else "success",
                {"tickets": result["tickets"], "avertissements": result["warnings"], "sanctions": result["sanctions"],
                 "echecs": len(result["errors"])})
    return result
