"""Bibliothèque des 10 modèles de serveurs NX-DisBuild (métadonnées + construction à la demande)."""
from __future__ import annotations

import copy
from typing import Any

from core.plan import normalize_plan, count_stats

TEMPLATES: list[dict[str, Any]] = [
    {"id": "military_rp", "name": "Military RP", "category": "RP", "icon": "shield", "accent": "#C9A227",
     "tagline": "Hiérarchie militaire, régiments, briefings et recrutement pour Garry's Mod.",
     "description": "Un serveur Military RP complet : 17 rôles hiérarchisés (de Recrue à Fondateur), quatre régiments, salons de briefings et d'opérations, recrutement par ticket, signalements, modération et espace staff privé.",
     "features": ["17 rôles", "8 catégories", "34 salons", "3 systèmes de tickets"]},
    {"id": "police_rp", "name": "Police RP", "category": "RP", "icon": "badge", "accent": "#2874A6",
     "tagline": "Commissariat, académie, unités SWAT, canine et scientifique.",
     "description": "Un serveur Police RP structuré : commissariat, chaîne de commandement, académie de police, unités spécialisées, plaintes, support et direction.",
     "features": ["14 rôles", "7 catégories", "28 salons", "3 systèmes de tickets"]},
    {"id": "gendarmerie_rp", "name": "Gendarmerie RP", "category": "RP", "icon": "badge", "accent": "#34495E",
     "tagline": "Brigade, école de gendarmerie, PSIG et brigade de recherches.",
     "description": "Un serveur Gendarmerie RP : brigade territoriale, école de gendarmerie, unités spécialisées (PSIG, mobile, recherches), main courante, procès-verbaux et commandement.",
     "features": ["13 rôles", "7 catégories", "27 salons", "3 systèmes de tickets"]},
    {"id": "scp_rp", "name": "SCP RP", "category": "RP", "icon": "hazard", "accent": "#C0392B",
     "tagline": "Fondation SCP : Classe-D, chercheurs, sécurité, MTF et Conseil O5.",
     "description": "Un serveur SCP RP immersive : Classe-D, département de la recherche, sécurité et confinement, équipes MTF, Conseil O5, niveaux d'alerte et rapports d'incident.",
     "features": ["14 rôles", "9 catégories", "31 salons", "3 systèmes de tickets"]},
    {"id": "starwars_rp", "name": "Star Wars RP", "category": "RP", "icon": "star", "accent": "#D4AF37",
     "tagline": "Ordre Jedi, Empire galactique et Bordure extérieure.",
     "description": "Un serveur Star Wars RP : Ordre Jedi, Empire galactique, cantina de la Bordure extérieure, candidatures par camp, événements et support.",
     "features": ["14 rôles", "6 catégories", "24 salons", "3 systèmes de tickets"]},
    {"id": "dark_rp", "name": "Dark RP", "category": "RP", "icon": "city", "accent": "#E14ECA",
     "tagline": "Ville urbaine : mairie, police, tribunal, hôpital, entreprises et gangs.",
     "description": "Un serveur Dark RP urbain : institutions (mairie, tribunal, police, hôpital), économie et entreprises, gangs, code pénal, démarches administratives et support.",
     "features": ["14 rôles", "7 catégories", "26 salons", "3 systèmes de tickets"]},
    {"id": "gaming", "name": "Communauté gaming", "category": "Communautaire", "icon": "gamepad", "accent": "#5865F2",
     "tagline": "Communauté multi-jeux : annonces, événements, LFG et vocaux.",
     "description": "Un serveur pour une communauté gaming : règles, annonces, événements, recherche de coéquipiers (LFG), clips, suggestions, rôles de jeux, support et staff.",
     "features": ["12 rôles", "6 catégories", "24 salons", "2 systèmes de tickets"]},
    {"id": "community", "name": "Serveur communautaire", "category": "Communautaire", "icon": "users", "accent": "#3FB950",
     "tagline": "Un serveur chaleureux pour une communauté générale.",
     "description": "Un serveur communautaire polyvalent : présentation, discussions, passions, entraide, événements, suggestions, modération douce et recrutement de bénévoles.",
     "features": ["10 rôles", "6 catégories", "21 salons", "2 systèmes de tickets"]},
    {"id": "professional", "name": "Serveur professionnel", "category": "Professionnel", "icon": "briefcase", "accent": "#39C5CF",
     "tagline": "Entreprise, agence ou association : accueil, projets, réunions.",
     "description": "Un serveur professionnel sobre et efficace : accueil, annonces, présentation de l'organisation, pôles de travail, réunions vocales, demandes internes et direction.",
     "features": ["10 rôles", "6 catégories", "22 salons", "2 systèmes de tickets"]},
    {"id": "support", "name": "Serveur support", "category": "Support", "icon": "lifebuoy", "accent": "#F0A020",
     "tagline": "Centre d'aide et de tickets pour un produit ou une communauté.",
     "description": "Un serveur de support : base de connaissances, FAQ, annonces de statut, ouverture de tickets par catégorie, suivi et espace équipe support.",
     "features": ["9 rôles", "5 catégories", "18 salons", "4 systèmes de tickets"]},
]

_TEMPLATE_BY_ID: dict[str, dict[str, Any]] = {t["id"]: t for t in TEMPLATES}
_CACHE: dict[str, dict[str, Any]] = {}


def list_templates() -> list[dict[str, Any]]:
    return TEMPLATES


def get_template(template_id: str) -> dict[str, Any] | None:
    return _TEMPLATE_BY_ID.get(template_id)


def build_template_plan(template_id: str) -> dict[str, Any]:
    """Construit (et met en cache) le plan du modèle demandé. Retourne une copie profonde."""
    if template_id in _CACHE:
        return copy.deepcopy(_CACHE[template_id])
    if template_id not in _TEMPLATE_BY_ID:
        raise KeyError(f"Modèle inconnu : {template_id}")
    from templates.defs import load_builder
    builder = load_builder(template_id)
    raw = builder()
    plan, _warnings = normalize_plan(raw)
    _CACHE[template_id] = plan
    return copy.deepcopy(plan)


def template_stats(template_id: str) -> dict[str, int]:
    return count_stats(build_template_plan(template_id))
