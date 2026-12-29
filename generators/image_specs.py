"""Spécifications des visuels générés (types, dimensions cibles, styles)."""
from __future__ import annotations

IMAGE_KINDS: dict[str, dict] = {
    "logo": {"label": "Logo de serveur", "size": (1024, 1024), "prompt": "circular emblem logo for a Discord server, centered composition, clean vector-like shapes, no text"},
    "icon": {"label": "Icône Discord", "size": (1024, 1024), "prompt": "Discord server icon, bold symbol centered in a circle, high contrast, simple and readable at small size, no text"},
    "banner": {"label": "Bannière", "size": (1200, 480), "prompt": "wide panoramic banner, cinematic composition, strong focal point slightly off-center, atmospheric background, no text"},
    "presentation": {"label": "Image de présentation", "size": (1280, 720), "prompt": "wide presentation cover image, epic scene with room for a title, professional key art, no text"},
    "rp_illustration": {"label": "Illustration RP", "size": (1024, 1024), "prompt": "detailed roleplay illustration, characters in uniform, dramatic lighting, painterly digital art"},
    "recruitment": {"label": "Image de recrutement", "size": (1080, 1080), "prompt": "recruitment poster background, heroic composition with a central figure, space for a headline, bold dramatic lighting, no text"},
}

IMAGE_STYLES: dict[str, dict] = {
    "militaire": {"label": "Militaire / tactique", "en": "military tactical style, olive green, black and gold accents, insignia, camouflage textures, realistic"},
    "policier": {"label": "Policier / gendarmerie", "en": "police and gendarmerie style, navy blue, white and gold accents, badge and shield motifs, authoritative"},
    "scp": {"label": "SCP / confiné", "en": "SCP Foundation style, black and white, hazard stripes, three-arrow emblem motif, classified facility atmosphere, clinical and ominous"},
    "starwars": {"label": "Science-fiction spatiale", "en": "epic space opera science fiction style, starships, neon sabers, galactic empire aesthetics, cinematic lighting"},
    "darkrp": {"label": "Dark RP / urbain", "en": "gritty urban night city, neon lights, crime noir atmosphere, cinematic"},
    "fantasy": {"label": "Fantasy / médiéval", "en": "dark fantasy medieval style, heraldic crest, aged metal, embers, dramatic light"},
    "cyberpunk": {"label": "Cyberpunk", "en": "cyberpunk style, neon magenta and cyan, futuristic city, glitch details"},
    "minimaliste": {"label": "Minimaliste premium", "en": "minimalist premium design, flat shapes, strong negative space, monochrome with one accent color, elegant"},
}

# Palettes du générateur local (fond, accent, texte)
LOCAL_PALETTES: dict[str, dict] = {
    "militaire": {"bg": ("#101408", "#1E2912"), "accent": "#C9A227", "accent2": "#5B6E2F", "text": "#F2EFE3", "emblem": "star"},
    "policier": {"bg": ("#0B1626", "#15294A"), "accent": "#3D7BD9", "accent2": "#C9A227", "text": "#F2F5FA", "emblem": "shield"},
    "scp": {"bg": ("#0C0C0C", "#1C1C1C"), "accent": "#E8E8E8", "accent2": "#B8B8B8", "text": "#FFFFFF", "emblem": "scp"},
    "starwars": {"bg": ("#080614", "#1B1440"), "accent": "#FFD166", "accent2": "#6C7BFF", "text": "#F5F3FF", "emblem": "saber"},
    "darkrp": {"bg": ("#0D0A12", "#251433"), "accent": "#E14ECA", "accent2": "#33D6E8", "text": "#F5F0FA", "emblem": "crown"},
    "fantasy": {"bg": ("#120C08", "#2A1A0E"), "accent": "#D9A441", "accent2": "#8C2F2F", "text": "#F8F0E3", "emblem": "sword"},
    "cyberpunk": {"bg": ("#070A14", "#131A33"), "accent": "#FF2E88", "accent2": "#22D3EE", "text": "#EAFBFF", "emblem": "bolt"},
    "minimaliste": {"bg": ("#0B0D10", "#181C22"), "accent": "#6D7CFF", "accent2": "#A9B1BF", "text": "#F2F4F7", "emblem": "hex"},
}

LOCAL_EMBLEMS = {
    "star": "Étoile", "shield": "Bouclier", "scp": "Emblème SCP", "saber": "Sabre & anneau",
    "crown": "Couronne", "sword": "Épée", "bolt": "Éclair", "hex": "Hexagone",
}
