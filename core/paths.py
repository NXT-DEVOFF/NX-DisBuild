"""Chemins de l'application : ressources (lecture) et données utilisateur (écriture)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "NX-DisBuild"
APP_VERSION = "1.0.0"
APP_PUBLISHER = "NX Studio"
APP_TAGLINE = "Création et configuration de serveurs Discord par IA"


def is_frozen() -> bool:
    """Vrai lorsque l'application s'exécute depuis l'exécutable PyInstaller."""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Dossier des ressources embarquées (assets, moteur Discord)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def data_root() -> Path:
    """Dossier des données utilisateur (%LOCALAPPDATA%\\NX-DisBuild)."""
    override = os.environ.get("NXDISBUILD_DATA_DIR")
    if override:
        base = Path(override)
    else:
        local = os.environ.get("LOCALAPPDATA")
        base = (Path(local) if local else Path.home() / "AppData" / "Local") / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def db_path() -> Path:
    return data_root() / "nxdisbuild.db"


def backups_dir() -> Path:
    return _sub("backups")


def images_dir() -> Path:
    return _sub("images")


def exports_dir() -> Path:
    return _sub("exports")


def logs_dir() -> Path:
    return _sub("logs")


def vault_dir() -> Path:
    return _sub("vault")


def cache_dir() -> Path:
    return _sub("cache")


def _sub(name: str) -> Path:
    path = data_root() / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def assets_dir() -> Path:
    return resource_root() / "assets"


def engine_package_dir() -> Path:
    """Dossier du paquet moteur Discord (dossier `discord/` du projet)."""
    if is_frozen():
        return resource_root() / "_nx_discord_pkg"
    return resource_root() / "discord"


def remote_src_root() -> Path:
    """Dossier des sources Python copiées vers le VPS (core/, generators/)."""
    if is_frozen():
        return resource_root() / "_nx_remote_src"
    return resource_root()


def ensure_dirs() -> None:
    for fn in (backups_dir, images_dir, exports_dir, logs_dir, vault_dir, cache_dir):
        fn()
