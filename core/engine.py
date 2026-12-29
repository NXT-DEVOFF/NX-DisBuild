"""Chargement du moteur Discord local (dossier `discord/`) sous l'alias de paquet `nx_discord`.

Le dossier `discord/` du projet porte le même nom que la bibliothèque `discord.py`.
Pour éviter tout conflit, la bibliothèque réelle est importée en premier (sous le nom `discord`),
puis notre paquet moteur est chargé depuis son dossier sous le nom `nx_discord`.
"""
from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from typing import Any

from core import paths


def ensure_real_discord_py() -> Any:
    """Importe la véritable bibliothèque discord.py et retourne le module."""
    if "discord" in sys.modules:
        mod = sys.modules["discord"]
        f = getattr(mod, "__file__", "") or ""
        if not paths.is_frozen() and f:
            try:
                local_dir = str(paths.engine_package_dir().resolve())
                if os.path.abspath(f).startswith(local_dir):
                    del sys.modules["discord"]
                else:
                    return mod
            except Exception:
                return mod
        else:
            return mod
    if paths.is_frozen():
        import discord as real  # type: ignore
        return real
    root = str(paths.resource_root().resolve())
    saved = sys.path[:]
    try:
        sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != root]
        import discord as real  # type: ignore
        return real
    finally:
        sys.path[:] = saved


def engine() -> Any:
    """Charge (une seule fois) le paquet `nx_discord` depuis le dossier `discord/`."""
    ensure_real_discord_py()
    if "nx_discord" in sys.modules:
        return sys.modules["nx_discord"]
    pkg_dir = paths.engine_package_dir()
    init = pkg_dir / "__init__.py"
    if not init.exists():
        raise RuntimeError(f"Moteur Discord introuvable : {init}")
    spec = importlib.util.spec_from_file_location("nx_discord", str(init), submodule_search_locations=[str(pkg_dir)])
    if spec is None or spec.loader is None:
        raise RuntimeError("Impossible de charger le moteur Discord.")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["nx_discord"] = mod
    spec.loader.exec_module(mod)
    return mod


def engine_module(name: str) -> Any:
    """Retourne un sous-module du moteur : `engine_module("rest")`, `engine_module("deployer")`, `engine_module("runtime")`."""
    engine()
    return importlib.import_module(f"nx_discord.{name}")
