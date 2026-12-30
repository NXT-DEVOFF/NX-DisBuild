"""Vérification des mises à jour de NX-DisBuild via GitHub Releases.

Chaque version est publiée dans GitHub Releases sous l'étiquette `vX.Y.Z` avec l'exécutable
Windows en pièce jointe (voir `.github/workflows/release.yml`). Ce module interroge l'API
GitHub publique, compare la version publiée avec celle de l'application et retourne les
informations affichées dans Paramètres & sécurité.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable

from core import paths
from core.utils import now_iso

GITHUB_REPO = "NXT-DEVOFF/NX-DisBuild"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
LATEST_RELEASE_PAGE_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"


class UpdateError(RuntimeError):
    """Vérification des mises à jour impossible (réseau, API ou réponse illisible)."""


_VERSION_RE = re.compile(r"^[vV]?(\d+(?:\.\d+)*)(?:-([0-9A-Za-z][0-9A-Za-z.-]*))?(?:\+[0-9A-Za-z.-]+)?$")


def parse_version(text: Any) -> tuple[tuple[int, ...], str] | None:
    """Décompose « v1.2.3 » ou « 1.2.3-beta.1 » en (nombres, suffixe de pré-version).

    Retourne None si le texte n'est pas une version lisible.
    """
    match = _VERSION_RE.match(str(text or "").strip())
    if not match:
        return None
    numbers = tuple(int(part) for part in match.group(1).split("."))
    return numbers, (match.group(2) or "")


def _prerelease_key(suffix: str) -> list[tuple[int, Any]]:
    """Clé de tri d'une pré-version : les identifiants numériques passent avant les lettres."""
    key: list[tuple[int, Any]] = []
    for part in suffix.split("."):
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part))
    return key


def compare_versions(a: Any, b: Any) -> int | None:
    """Compare deux versions : -1 si a < b, 0 si égales, 1 si a > b ; None si l'une est invalide."""
    parsed_a, parsed_b = parse_version(a), parse_version(b)
    if parsed_a is None or parsed_b is None:
        return None
    numbers_a, suffix_a = parsed_a
    numbers_b, suffix_b = parsed_b
    width = max(len(numbers_a), len(numbers_b))
    numbers_a = numbers_a + (0,) * (width - len(numbers_a))
    numbers_b = numbers_b + (0,) * (width - len(numbers_b))
    if numbers_a != numbers_b:
        return -1 if numbers_a < numbers_b else 1
    if suffix_a == suffix_b:
        return 0
    if not suffix_a:
        return 1  # version finale plus récente qu'une pré-version du même numéro
    if not suffix_b:
        return -1
    key_a, key_b = _prerelease_key(suffix_a), _prerelease_key(suffix_b)
    return -1 if key_a < key_b else 1


def is_newer(latest: Any, current: Any) -> bool:
    """Vrai si la version publiée `latest` est plus récente que la version installée `current`."""
    return compare_versions(latest, current) == 1


def _local_datetime(value: Any) -> str:
    """Convertit une date ISO de GitHub (UTC, suffixe Z) en date locale « AAAA-MM-JJ HH:MM:SS »."""
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone()
    return parsed.strftime("%Y-%m-%d %H:%M:%S")


def _http_error_message(status: int) -> str:
    if status == 404:
        return "Aucune version n'est encore publiée sur GitHub Releases."
    if status in (403, 429):
        return "GitHub limite les requêtes pour le moment. Réessayez plus tard."
    return f"GitHub a répondu avec une erreur HTTP {status}."


def release_from_payload(payload: Any) -> dict[str, Any]:
    """Transforme la réponse JSON de l'API GitHub (dernière version publiée) en fiche lisible."""
    if not isinstance(payload, dict):
        raise UpdateError("Réponse de GitHub illisible.")
    tag = str(payload.get("tag_name") or "").strip()
    if not tag or parse_version(tag) is None:
        raise UpdateError("La version publiée sur GitHub est illisible.")
    html_url = str(payload.get("html_url") or "").strip()
    if not html_url.startswith("https://"):
        html_url = f"https://github.com/{GITHUB_REPO}/releases/tag/{tag}"
    return {
        "tag": tag,
        "version": tag[1:] if tag[:1] in ("v", "V") else tag,
        "url": html_url,
        "published_at": _local_datetime(payload.get("published_at")),
        "notes": str(payload.get("body") or "").strip()[:4000],
    }


def fetch_latest_release(api_url: str = LATEST_RELEASE_API, timeout: float = 8.0, session: Any = None) -> dict[str, Any]:
    """Interroge l'API GitHub Releases et retourne la dernière version publiée.

    Lève UpdateError avec un message lisible en cas de problème réseau, d'API ou de réponse invalide.
    """
    import requests

    getter = session.get if session is not None else requests.get
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"{paths.APP_NAME}/{paths.APP_VERSION}"}
    try:
        response = getter(api_url, headers=headers, timeout=timeout)
    except Exception as exc:
        raise UpdateError("Connexion à GitHub impossible. Vérifiez votre connexion Internet.") from exc
    status = int(getattr(response, "status_code", 0) or 0)
    if status != 200:
        raise UpdateError(_http_error_message(status))
    try:
        payload = response.json()
    except Exception as exc:
        raise UpdateError("Réponse de GitHub illisible.") from exc
    return release_from_payload(payload)


def check_for_update(current: str | None = None, api_url: str = LATEST_RELEASE_API, timeout: float = 8.0,
                     fetch: Callable[..., dict[str, Any]] | None = None) -> dict[str, Any]:
    """Compare la version installée à la dernière version publiée sur GitHub Releases.

    Retourne un dictionnaire : version installée (`current`), dernière version (`version`, `latest`),
    `available` (vrai si une version plus récente est publiée), page de la version (`url`), date de
    publication, notes et date de la vérification. Lève UpdateError en cas d'échec.
    """
    installed = str(current or paths.APP_VERSION).strip()
    if parse_version(installed) is None:
        raise UpdateError(f"Version installée illisible : {installed}.")
    getter = fetch or fetch_latest_release
    release = getter(api_url=api_url, timeout=timeout)
    if not isinstance(release, dict):
        raise UpdateError("Réponse de GitHub illisible.")
    tag = str(release.get("tag") or "").strip()
    version = str(release.get("version") or "").strip() or (tag[1:] if tag[:1] in ("v", "V") else tag)
    available = is_newer(tag or version, installed)
    return {
        "current": installed,
        "latest": tag or version,
        "version": version,
        "available": bool(available),
        "url": str(release.get("url") or LATEST_RELEASE_PAGE_URL),
        "published_at": str(release.get("published_at") or ""),
        "notes": str(release.get("notes") or ""),
        "checked_at": now_iso(),
    }
