"""Notifications Windows de NX-DisBuild : zone de notification + journal facultatif pour les tests."""
from __future__ import annotations

import json
import os
import time
from typing import Any

from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from ui.icons import logo_icon

NOTIFY_LOG_ENV = "NXDISBUILD_NOTIFY_LOG"

_ICONS = {
    "info": QSystemTrayIcon.MessageIcon.Information,
    "success": QSystemTrayIcon.MessageIcon.Information,
    "warning": QSystemTrayIcon.MessageIcon.Warning,
    "error": QSystemTrayIcon.MessageIcon.Critical,
}


class WindowsNotifier:
    """Affiche les alertes dans les notifications Windows via l'icône de la zone de notification.

    L'icône NX-DisBuild reste dans la zone de notification tant que l'application est ouverte
    (clic droit : Ouvrir / Quitter). Quand la zone de notification n'est pas disponible, l'alerte
    est seulement journalisée, sans erreur. Si `NXDISBUILD_NOTIFY_LOG` est défini, chaque alerte
    est aussi écrite en JSON (une ligne par alerte) dans ce fichier.
    """

    def __init__(self, window: QWidget):
        self._window = window
        self._tray: QSystemTrayIcon | None = None
        self._menu: QMenu | None = None
        self.history: list[dict[str, Any]] = []
        self._setup()

    def _setup(self) -> None:
        try:
            app = QApplication.instance()
            if app is None or not QSystemTrayIcon.isSystemTrayAvailable():
                return
            tray = QSystemTrayIcon(logo_icon(), self._window)
            tray.setToolTip("NX-DisBuild")
            menu = QMenu(self._window)
            act_open = menu.addAction("Ouvrir NX-DisBuild")
            act_open.triggered.connect(self._show_window)
            menu.addSeparator()
            act_quit = menu.addAction("Quitter NX-DisBuild")
            act_quit.triggered.connect(self._quit)
            tray.setContextMenu(menu)
            tray.show()
            self._tray = tray
            self._menu = menu
        except Exception:
            self._tray = None
            self._menu = None

    @property
    def available(self) -> bool:
        try:
            return bool(self._tray is not None and self._tray.isVisible() and self._tray.supportsMessages())
        except Exception:
            return False

    def _show_window(self) -> None:
        try:
            self._window.showNormal()
            self._window.raise_()
            self._window.activateWindow()
        except Exception:
            pass

    def _quit(self) -> None:
        try:
            self._window.close()
        except Exception:
            pass

    def notify(self, title: str, message: str, kind: str = "info") -> bool:
        """Affiche une notification Windows. Retourne vrai si Windows l'a prise en charge."""
        title = " ".join(str(title or "NX-DisBuild").split())[:80]
        message = " ".join(str(message or "").split())[:400]
        delivered = False
        if self.available and self._tray is not None:
            try:
                self._tray.showMessage(title, message, _ICONS.get(kind, QSystemTrayIcon.MessageIcon.Information), 9000)
                delivered = True
            except Exception:
                delivered = False
        entry: dict[str, Any] = {
            "ts": round(time.time(), 3), "title": title, "message": message, "kind": kind, "delivered": delivered,
        }
        self.history.append(entry)
        del self.history[:-40]
        log_path = (os.environ.get(NOTIFY_LOG_ENV) or "").strip()
        if log_path:
            try:
                with open(log_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except OSError:
                pass
        return delivered

    def shutdown(self) -> None:
        try:
            if self._tray is not None:
                self._tray.hide()
                self._tray.setContextMenu(None)
                self._tray.deleteLater()
        except Exception:
            pass
        self._tray = None
        if self._menu is not None:
            try:
                self._menu.deleteLater()
            except Exception:
                pass
            self._menu = None
