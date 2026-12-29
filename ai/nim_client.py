"""Client de l'API NVIDIA NIM (compatible OpenAI) : modèles, complétions de chat, test de connexion."""
from __future__ import annotations

import time
from typing import Any

import requests

from core.settings import DEFAULT_NVIDIA_API_URL
from security.redact import redact

MODELS_URL = "https://integrate.api.nvidia.com/v1/models"

_NON_CHAT_HINTS = (
    "embed", "rerank", "nvclip", "clip", "gliner", "pii", "guard", "safety", "nemoguard", "topic-control",
    "video-detector", "riva", "translate", "whisper", "parakeet", "tts", "asr", "ocr", "deformable", "bev",
    "segformer", "cosmos", "nemoretriever", "calibration", "arctic-embed", "decision", "systemone", "diffusion",
    "flux", "stable-diffusion", "sdxl", "sam", "nv-embed", "embedqa", "embed-qa", "reranking",
)


class NimError(Exception):
    """Erreur NVIDIA NIM avec un message clair en français."""

    def __init__(self, code: str, message: str, detail: str = "", status: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail
        self.status = status


def normalize_base_url(url: str | None) -> str:
    """Normalise l'URL de base de l'API (supprime un suffixe /chat/completions ou /models collé par erreur)."""
    u = (url or DEFAULT_NVIDIA_API_URL).strip() or DEFAULT_NVIDIA_API_URL
    for suffix in ("/chat/completions", "/completions", "/models", "/images/generations"):
        if u.rstrip("/").lower().endswith(suffix):
            u = u.rstrip("/")[: -len(suffix)]
    return u.rstrip("/")


def _extract_error_detail(resp: requests.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return redact((resp.text or "")[:300]).strip()
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            return redact(str(err.get("message") or err.get("detail") or err))[:400]
        if isinstance(err, str):
            return redact(err)[:400]
        if data.get("detail"):
            detail = data["detail"]
            if isinstance(detail, list):
                parts = []
                for item in detail[:3]:
                    if isinstance(item, dict):
                        loc = ".".join(str(x) for x in item.get("loc", []) if x != "body")
                        parts.append(f"{loc}: {item.get('msg', '')}".strip(": "))
                    else:
                        parts.append(str(item))
                return redact("; ".join(parts))[:400]
            return redact(str(detail))[:400]
        if data.get("message"):
            return redact(str(data["message"]))[:400]
        if data.get("title"):
            return redact(str(data["title"]))[:400]
    return redact(str(data))[:300]


def map_http_error(status: int, detail: str, model: str | None = None, *, service: str = "NVIDIA") -> NimError:
    """Traduit un code HTTP en erreur utilisateur explicite."""
    detail = (detail or "").strip()
    suffix = f" Détail : {detail}" if detail else ""
    if status == 400:
        return NimError("bad_request", f"Requête refusée par l'API {service} (400).{suffix}", detail, status)
    if status == 401:
        return NimError("unauthorized", f"Clé API {service} refusée (401). Vérifiez votre clé dans Paramètres → Intelligence artificielle.{suffix}", detail, status)
    if status == 403:
        extra = f" Le modèle « {model} » n'est peut-être pas accessible avec votre clé." if model else ""
        return NimError("forbidden", f"Accès refusé par {service} (403).{extra}{suffix}", detail, status)
    if status == 404:
        extra = f" Le modèle « {model} » est introuvable." if model else ""
        return NimError("not_found", f"Ressource introuvable (404).{extra} Vérifiez le nom du modèle et l'URL API.{suffix}", detail, status)
    if status == 422:
        return NimError("unprocessable", f"Paramètres refusés par l'API {service} (422).{suffix}", detail, status)
    if status == 429:
        return NimError("rate_limited", f"Limite de requêtes {service} atteinte (429). Patientez quelques instants avant de réessayer.{suffix}", detail, status)
    if status in (500, 502, 503, 504):
        return NimError("server_error", f"Le service {service} est temporairement indisponible ({status}). Réessayez dans quelques minutes.{suffix}", detail, status)
    return NimError("http_error", f"Erreur de l'API {service} ({status}).{suffix}", detail, status)


def request_error(exc: Exception) -> NimError:
    """Traduit une exception réseau requests en NimError."""
    if isinstance(exc, requests.Timeout):
        return NimError("timeout", "Délai dépassé : l'API NVIDIA n'a pas répondu à temps. Réessayez ou réduisez la taille de la demande.")
    if isinstance(exc, requests.SSLError):
        return NimError("ssl_error", "Erreur de certificat SSL lors de la connexion à l'API NVIDIA. Vérifiez votre connexion.")
    if isinstance(exc, requests.ConnectionError):
        return NimError("connection_error", "Connexion impossible à l'API NVIDIA. Vérifiez votre connexion Internet et l'URL de l'API.")
    if isinstance(exc, requests.RequestException):
        return NimError("request_error", f"Erreur réseau lors de l'appel à l'API NVIDIA : {redact(str(exc))}")
    return NimError("unknown", f"Erreur inattendue : {redact(str(exc))}")


def is_chat_model(model: dict[str, Any]) -> bool:
    mid = str(model.get("id") or "")
    low = mid.lower()
    if not mid:
        return False
    endpoints = model.get("supported_endpoints")
    if isinstance(endpoints, list) and endpoints and "/v1/chat/completions" not in endpoints:
        return False
    return not any(h in low for h in _NON_CHAT_HINTS)


class ChatResult:
    def __init__(self, content: str, model: str, usage: dict[str, int], finish_reason: str | None, raw: dict[str, Any]):
        self.content = content
        self.model = model
        self.usage = usage
        self.total_tokens = int(usage.get("total_tokens") or 0)
        self.finish_reason = finish_reason
        self.raw = raw


class NimClient:
    """Client HTTP minimal pour l'API NVIDIA NIM compatible OpenAI."""

    def __init__(self, api_key: str, base_url: str = DEFAULT_NVIDIA_API_URL, timeout: int = 180):
        self.api_key = (api_key or "").strip()
        self.base_url = normalize_base_url(base_url)
        self.timeout = timeout

    # ------------------------------------------------------------------ interne
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "NX-DisBuild/1.0",
        }

    def _check_config(self) -> None:
        if not self.api_key:
            raise NimError("missing_key", "Aucune clé API NVIDIA n'est enregistrée. Ajoutez-la dans Paramètres → Intelligence artificielle.")
        if not (self.base_url.startswith("http://") or self.base_url.startswith("https://")):
            raise NimError("bad_url", "L'URL de l'API NVIDIA est invalide. Elle doit commencer par https:// (exemple : https://integrate.api.nvidia.com/v1).")

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: int | None = None) -> requests.Response:
        self._check_config()
        url = f"{self.base_url}{path}" if path.startswith("/") else f"{self.base_url}/{path}"
        try:
            resp = requests.request(method, url, headers=self._headers(), json=body, timeout=timeout or self.timeout)
        except Exception as exc:  # requests.RequestException et erreurs diverses
            raise request_error(exc) from exc
        if resp.status_code >= 400:
            detail = _extract_error_detail(resp)
            model = body.get("model") if isinstance(body, dict) else None
            raise map_http_error(resp.status_code, detail, model)
        return resp

    # --------------------------------------------------------------------- API
    def list_models(self, timeout: int | None = 30) -> list[str]:
        """Liste les modèles de chat disponibles sur l'API."""
        resp = self._request("GET", "/models", timeout=timeout)
        try:
            data = resp.json()
        except ValueError as exc:
            raise NimError("bad_response", "Réponse illisible de l'API NVIDIA (liste des modèles).") from exc
        items = data.get("data") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return []
        chat: list[str] = []
        other: list[str] = []
        for m in items:
            if isinstance(m, dict) and m.get("id"):
                (chat if is_chat_model(m) else other).append(str(m["id"]))
            elif isinstance(m, str):
                chat.append(m)
        return sorted(set(chat)) if chat else sorted(set(other))

    def chat(self, model: str, messages: list[dict[str, str]], *, temperature: float = 0.4, top_p: float = 0.9,
             max_tokens: int = 8000, timeout: int | None = None) -> ChatResult:
        """Envoie une conversation au modèle et retourne la réponse."""
        if not model or not str(model).strip():
            raise NimError("missing_model", "Aucun modèle NVIDIA n'est sélectionné. Choisissez un modèle dans Paramètres → Intelligence artificielle.")
        payload: dict[str, Any] = {
            "model": model.strip(),
            "messages": messages,
            "temperature": max(0.0, min(2.0, float(temperature))),
            "top_p": max(0.01, min(1.0, float(top_p))),
            "max_tokens": int(max_tokens),
            "stream": False,
        }
        try:
            resp = self._do_chat(payload, timeout)
        except NimError as err:
            detail_low = (err.detail or "").lower()
            # Certains modèles de raisonnement refusent temperature/top_p ou une valeur de max_tokens trop élevée.
            if err.status == 400 and ("temperature" in detail_low or "top_p" in detail_low):
                payload.pop("temperature", None)
                payload.pop("top_p", None)
                resp = self._do_chat(payload, timeout)
            elif err.status == 400 and "max_tokens" in detail_low:
                payload["max_tokens"] = min(int(max_tokens), 4096)
                resp = self._do_chat(payload, timeout)
            elif err.status == 422 and isinstance(err.detail, str) and "max_tokens" in err.detail.lower():
                payload["max_tokens"] = min(int(max_tokens), 4096)
                resp = self._do_chat(payload, timeout)
            else:
                raise
        try:
            data = resp.json()
        except ValueError as exc:
            raise NimError("bad_response", "Réponse illisible de l'API NVIDIA (le contenu n'est pas du JSON).") from exc
        choices = data.get("choices") if isinstance(data, dict) else None
        if not isinstance(choices, list) or not choices:
            raise NimError("bad_response", "L'API NVIDIA n'a renvoyé aucune réponse exploitable.", str(data)[:300])
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))
        content = content or ""
        if not content.strip() and message.get("reasoning_content"):
            content = str(message.get("reasoning_content"))
        usage_raw = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        usage = {
            "prompt_tokens": int(usage_raw.get("prompt_tokens") or 0),
            "completion_tokens": int(usage_raw.get("completion_tokens") or 0),
            "total_tokens": int(usage_raw.get("total_tokens") or 0),
        }
        finish = choices[0].get("finish_reason")
        if not content.strip():
            raise NimError("empty_response", "Le modèle NVIDIA a renvoyé une réponse vide. Réessayez ou changez de modèle.")
        return ChatResult(content=content, model=str(data.get("model") or model), usage=usage, finish_reason=finish, raw=data)

    def _do_chat(self, payload: dict[str, Any], timeout: int | None) -> requests.Response:
        return self._request("POST", "/chat/completions", payload, timeout=timeout)

    def test_connection(self, model: str | None = None) -> dict[str, Any]:
        """Teste la clé et l'URL : liste des modèles puis mini complétion. Retourne un rapport détaillé."""
        report: dict[str, Any] = {"ok": False, "models": [], "model_tested": None, "latency_ms": 0, "reply": "", "error": None}
        t0 = time.perf_counter()
        report["models"] = self.list_models()
        if model:
            test_model = model
        elif report["models"]:
            test_model = report["models"][0]
        else:
            test_model = None
        if not test_model:
            raise NimError("no_models", "L'API a répondu mais aucun modèle n'est disponible pour cette clé.")
        result = self.chat(test_model, [{"role": "user", "content": "Réponds uniquement par le mot : OK"}],
                           temperature=0.0, top_p=1.0, max_tokens=16, timeout=60)
        report["ok"] = True
        report["model_tested"] = result.model
        report["reply"] = result.content.strip()[:80]
        report["latency_ms"] = int((time.perf_counter() - t0) * 1000)
        return report
