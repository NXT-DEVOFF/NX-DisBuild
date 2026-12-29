"""Coffre de secrets : Gestionnaire d'identification Windows (keyring), repli DPAPI.

Les clés API NVIDIA et les jetons de bots ne sont jamais stockés en clair, ni dans la base
SQLite, ni dans les fichiers de configuration, ni dans les journaux.
"""
from __future__ import annotations

import ctypes
import hashlib
import sys
import threading
from pathlib import Path

SERVICE = "NX-DisBuild"


class VaultError(Exception):
    """Erreur du coffre de secrets (message destiné à l'utilisateur)."""


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi_protect(data: bytes) -> bytes:
    if sys.platform != "win32":
        raise VaultError("Le chiffrement DPAPI est disponible uniquement sous Windows.")
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    buf = ctypes.create_string_buffer(data, len(data))
    in_blob = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DataBlob()
    ok = crypt32.CryptProtectData(ctypes.byref(in_blob), "NX-DisBuild", None, None, None, 0x01, ctypes.byref(out_blob))
    if not ok:
        raise VaultError("Le chiffrement Windows (DPAPI) a échoué.")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(data: bytes) -> bytes:
    if sys.platform != "win32":
        raise VaultError("Le déchiffrement DPAPI est disponible uniquement sous Windows.")
    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    buf = ctypes.create_string_buffer(data, len(data))
    in_blob = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DataBlob()
    ok = crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0x01, ctypes.byref(out_blob))
    if not ok:
        raise VaultError("Impossible de déchiffrer le secret (données Windows invalides ou autre utilisateur).")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


class Vault:
    """Stockage sécurisé des secrets de l'application."""

    def __init__(self, fallback_dir: str | Path):
        self._dir = Path(fallback_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._backend: str | None = None
        self._keyring = None
        self._probe()

    # ------------------------------------------------------------------ interne
    def _probe(self) -> None:
        try:
            import keyring  # type: ignore

            probe_name = "__nxdisbuild_probe__"
            keyring.set_password(SERVICE, probe_name, "ok")
            val = keyring.get_password(SERVICE, probe_name)
            try:
                keyring.delete_password(SERVICE, probe_name)
            except Exception:
                pass
            if val == "ok":
                self._backend = "keyring"
                self._keyring = keyring
                return
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                blob = _dpapi_protect(b"probe")
                if _dpapi_unprotect(blob) == b"probe":
                    self._backend = "dpapi"
                    return
            except Exception:
                pass
        self._backend = None

    def _fallback_path(self, name: str) -> Path:
        digest = hashlib.sha256(f"{SERVICE}:{name}".encode("utf-8")).hexdigest()
        return self._dir / f"{digest}.bin"

    def _ensure_backend(self) -> None:
        if self._backend is None:
            raise VaultError("Aucun coffre sécurisé n'est disponible sur ce système (Gestionnaire d'identification Windows indisponible).")

    # ------------------------------------------------------------------- API
    @property
    def backend_label(self) -> str:
        if self._backend == "keyring":
            return "Gestionnaire d'identification Windows"
        if self._backend == "dpapi":
            return "Chiffrement Windows DPAPI"
        return "Indisponible"

    @property
    def available(self) -> bool:
        return self._backend is not None

    def set_secret(self, name: str, value: str) -> None:
        if not value or not str(value).strip():
            raise VaultError("Le secret est vide.")
        value = str(value).strip()
        with self._lock:
            self._ensure_backend()
            try:
                if self._backend == "keyring":
                    self._keyring.set_password(SERVICE, name, value)
                else:
                    blob = _dpapi_protect(value.encode("utf-8"))
                    self._fallback_path(name).write_bytes(blob)
            except VaultError:
                raise
            except Exception as exc:
                raise VaultError(f"Impossible d'enregistrer le secret dans le coffre Windows : {exc}") from exc

    def get_secret(self, name: str) -> str | None:
        with self._lock:
            if self._backend is None:
                return None
            try:
                if self._backend == "keyring":
                    val = self._keyring.get_password(SERVICE, name)
                    if val is not None:
                        return val
                    # Un secret a pu être enregistré via le repli DPAPI
                    fb = self._fallback_path(name)
                    if fb.exists():
                        return _dpapi_unprotect(fb.read_bytes()).decode("utf-8")
                    return None
                fb = self._fallback_path(name)
                if not fb.exists():
                    return None
                return _dpapi_unprotect(fb.read_bytes()).decode("utf-8")
            except VaultError:
                raise
            except Exception as exc:
                raise VaultError(f"Impossible de lire le secret depuis le coffre Windows : {exc}") from exc

    def delete_secret(self, name: str) -> None:
        with self._lock:
            if self._backend is None:
                return
            errors: list[str] = []
            if self._backend == "keyring":
                try:
                    self._keyring.delete_password(SERVICE, name)
                except Exception as exc:  # mot de passe absent : ignoré
                    if exc.__class__.__name__ != "PasswordDeleteError":
                        errors.append(str(exc))
            fb = self._fallback_path(name)
            if fb.exists():
                try:
                    fb.unlink()
                except OSError as exc:
                    errors.append(str(exc))
            if errors and self._backend != "keyring":
                raise VaultError(f"Impossible de supprimer le secret : {errors[0]}")

    def has_secret(self, name: str) -> bool:
        try:
            return bool(self.get_secret(name))
        except VaultError:
            return False
