"""Caviardage : empêche l'écriture de clés API ou de jetons de bot dans les journaux."""
from __future__ import annotations

import re
from typing import Any

_PATTERNS = [
    re.compile(r"nvapi-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{8,}", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z0-9_\-])[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{4,}\.[A-Za-z0-9_\-]{20,}(?![A-Za-z0-9_\-])"),
    re.compile(r"Bot\s+[A-Za-z0-9_\-\.]{20,}"),
    re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[=:]\s*[\"']?([^\s\"',}]+)"),
]


def redact(text: Any) -> str:
    """Remplace tout secret reconnaissable par un masque."""
    s = str(text if text is not None else "")
    s = _PATTERNS[0].sub("nvapi-••••••••", s)
    s = _PATTERNS[1].sub("Bearer ••••••••", s)
    s = _PATTERNS[2].sub("••••••••.••••••••.••••••••", s)
    s = _PATTERNS[3].sub("Bot ••••••••", s)
    s = _PATTERNS[4].sub(lambda m: f"{m.group(1)}=••••••••", s)
    return s


def redact_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if re.search(r"(?i)token|secret|api_?key|password", str(k)) and isinstance(v, str):
                out[k] = "••••••••"
            else:
                out[k] = redact_obj(v)
        return out
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v) for v in obj]
    return obj
