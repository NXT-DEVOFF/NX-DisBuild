"""Petites fonctions utilitaires partagées (dates, texte, fichiers, presse-papiers)."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def now_iso() -> str:
    """Date et heure locales au format ISO 8601 (sans fuseau)."""
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace("T", " ").replace("Z", "")
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:26], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def human_datetime(value: str | None) -> str:
    """Formate une date ISO en français : « Aujourd'hui 14:32 », « Hier 09:10 », « 28/12/2026 14:32 »."""
    dt = parse_iso(value)
    if dt is None:
        return "—"
    now = datetime.now()
    delta = now - dt
    if dt.date() == now.date():
        return f"Aujourd'hui {dt:%H:%M}"
    if delta.days == 1 and dt.date().toordinal() == now.date().toordinal() - 1:
        return f"Hier {dt:%H:%M}"
    if dt.year == now.year:
        return dt.strftime("%d/%m %H:%M")
    return dt.strftime("%d/%m/%Y %H:%M")


def relative_time(value: str | None) -> str:
    dt = parse_iso(value)
    if dt is None:
        return "—"
    seconds = max(0, int((datetime.now() - dt).total_seconds()))
    if seconds < 60:
        return "à l'instant"
    if seconds < 3600:
        return f"il y a {seconds // 60} min"
    if seconds < 86400:
        return f"il y a {seconds // 3600} h"
    if seconds < 86400 * 30:
        return f"il y a {seconds // 86400} j"
    return dt.strftime("%d/%m/%Y")


def format_bytes(size: Any) -> str:
    try:
        n = float(size or 0)
    except (TypeError, ValueError):
        return "0 o"
    for unit in ("o", "Ko", "Mo", "Go"):
        if n < 1024 or unit == "Go":
            return f"{int(n)} {unit}" if unit == "o" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} Go"


def truncate(text: Any, length: int = 80) -> str:
    s = str(text or "").replace("\n", " ").strip()
    return s if len(s) <= length else s[: length - 1].rstrip() + "…"


def multi_line_truncate(text: Any, lines: int = 2, width: int = 110) -> str:
    raw = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    short = " ".join(raw)
    return truncate(short, width)


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def open_in_explorer(path: str | Path) -> None:
    """Ouvre un dossier ou un fichier avec l'application Windows par défaut."""
    p = Path(path)
    if sys.platform == "win32":
        try:
            os.startfile(str(p if p.exists() else p.parent))  # type: ignore[attr-defined]
            return
        except OSError:
            pass
    if p.is_dir():
        subprocess.Popen(["explorer", str(p)])


def open_url(url: str) -> None:
    if sys.platform == "win32":
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            return
        except OSError:
            pass
    import webbrowser
    webbrowser.open(url)


def email_like_valid_url(url: str) -> bool:
    return isinstance(url, str) and (url.startswith("http://") or url.startswith("https://"))


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
