"""Pages de l'application NX-DisBuild.

Contrat commun : chaque page est un QWidget construit avec `Page(main_window)`.
Attributs : `self.main` (MainWindow) et `self.ctx` (AppContext).
Layout racine : marges (22, 16, 22, 16).
Hooks optionnels appelés par la fenêtre principale :
  - `on_show(**kwargs)` : la page devient visible (rafraîchir si besoin).
  - `on_topic(topic: str)` : notification du contexte (ex. "servers", "active_server", "server:<id>").
  - `on_close()` : fermeture de l'application.
"""
