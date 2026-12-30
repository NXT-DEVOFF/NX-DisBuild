"""Paramètres persistants de l'application (table `settings` de SQLite)."""
from __future__ import annotations

from typing import Any

DEFAULT_NVIDIA_API_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_IMAGE_BASE_URL = "https://ai.api.nvidia.com/v1/genai"
DEFAULT_MODEL = "z-ai/glm-5.3-flash"
DEFAULT_IMAGE_MODEL = "black-forest-labs/flux.1-schnell"

# Modèles de secours si la liste en direct n'a pas encore été chargée (catalogue NVIDIA, décembre 2026).
FALLBACK_MODELS: list[str] = [
    "z-ai/glm-5.3-flash",
    "moonshotai/kimi-k3.1-pro",
    "minimaxai/minimax-m3.1-flash",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "qwen/qwen4-35b-a3b",
    "stepfun-ai/step-5-preview",
    "thinkingmachines/inkling-2-small",
    "google/gemma-3-12b-it",
    "meta/llama-3.3-70b-instruct",
]

DEFAULTS: dict[str, Any] = {
    "nvidia_api_url": DEFAULT_NVIDIA_API_URL,
    "nvidia_model": DEFAULT_MODEL,
    "nvidia_temperature": 0.4,
    "nvidia_top_p": 0.9,
    "nvidia_max_tokens": 8000,
    "nvidia_image_model": DEFAULT_IMAGE_MODEL,
    "nvidia_image_base_url": DEFAULT_IMAGE_BASE_URL,
    "nvidia_models_cache": [],
    "nvidia_models_fetched_at": None,
    "active_server_id": None,
    "confirm_sensitive": True,
    "windows_notifications": True,
    "check_updates": True,
    "animations": True,
    "invite_admin": True,
    "last_image_engine": "nim",
    "last_image_kind": "logo",
    "last_image_style": "militaire",
    "window_geometry": None,
    "onboarding_dismissed": False,
    "vps_host": "",
    "vps_port": 22,
    "vps_user": "root",
    "vps_auth": "password",
    "vps_key_path": "",
}

SECRET_SETTING_KEYS = {"nvidia_api_key", "token"}


class Settings:
    """Accès typé aux paramètres (cache mémoire synchronisé avec SQLite)."""

    def __init__(self, db):
        self._db = db
        self._cache: dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        stored = self._db.all_settings()
        self._cache = dict(DEFAULTS)
        for k, v in stored.items():
            if k not in SECRET_SETTING_KEYS:
                self._cache[k] = v

    def get(self, key: str, default: Any = None) -> Any:
        if key in self._cache:
            return self._cache[key]
        return DEFAULTS.get(key, default)

    def set(self, key: str, value: Any) -> None:
        if key in SECRET_SETTING_KEYS:
            raise ValueError("Les secrets ne doivent pas être stockés dans les paramètres.")
        self._cache[key] = value
        self._db.set_setting(key, value)

    def update(self, **values: Any) -> None:
        for k, v in values.items():
            self.set(k, v)

    def reset_ai(self) -> None:
        for k in ("nvidia_api_url", "nvidia_model", "nvidia_temperature", "nvidia_top_p", "nvidia_max_tokens",
                  "nvidia_image_model", "nvidia_image_base_url"):
            self.set(k, DEFAULTS[k])

    # Raccourcis typés
    @property
    def api_url(self) -> str:
        return str(self.get("nvidia_api_url") or DEFAULT_NVIDIA_API_URL).strip()

    @property
    def model(self) -> str:
        return str(self.get("nvidia_model") or DEFAULT_MODEL).strip()

    @property
    def image_model(self) -> str:
        return str(self.get("nvidia_image_model") or DEFAULT_IMAGE_MODEL).strip()

    @property
    def image_base_url(self) -> str:
        return str(self.get("nvidia_image_base_url") or DEFAULT_IMAGE_BASE_URL).strip().rstrip("/")

    @property
    def temperature(self) -> float:
        try:
            return float(self.get("nvidia_temperature", 0.4))
        except (TypeError, ValueError):
            return 0.4

    @property
    def top_p(self) -> float:
        try:
            return float(self.get("nvidia_top_p", 0.9))
        except (TypeError, ValueError):
            return 0.9

    @property
    def max_tokens(self) -> int:
        try:
            return int(self.get("nvidia_max_tokens", 8000))
        except (TypeError, ValueError):
            return 8000

    def available_models(self) -> list[str]:
        cached = self.get("nvidia_models_cache") or []
        models = [m for m in cached if isinstance(m, str) and m.strip()]
        cur = self.model
        if cur and cur not in models:
            models.insert(0, cur)
        if not models:
            models = list(FALLBACK_MODELS)
        return models
