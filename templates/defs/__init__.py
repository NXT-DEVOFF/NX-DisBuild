"""Définitions des modèles de serveurs (un module par modèle, fonction `build()`)."""
from __future__ import annotations

import importlib


def load_builder(template_id: str):
    """Importe dynamiquement le module `templates.defs.<template_id>` et retourne sa fonction build."""
    module = importlib.import_module(f"templates.defs.{template_id}")
    return module.build
