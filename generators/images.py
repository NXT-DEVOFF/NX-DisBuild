"""Générateur d'images local (sans IA) : logos, icônes, bannières et visuels de présentation.

Produit des visuels nets (texte lisible, emblème vectoriel, dégradés) avec Pillow.
Utilisé comme alternative au générateur d'images NVIDIA NIM.
"""
from __future__ import annotations

import hashlib
import io
import math
import os
import random
from functools import lru_cache
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from generators.image_specs import IMAGE_KINDS, LOCAL_EMBLEMS, LOCAL_PALETTES

_FONT_DIRS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"), "/usr/share/fonts/truetype/dejavu"]
_BOLD_FONTS = ["bahnschrift.ttf", "seguisb.ttf", "segoeuib.ttf", "impact.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"]
_REG_FONTS = ["segoeui.ttf", "bahnschrift.ttf", "arial.ttf", "DejaVuSans.ttf"]


@lru_cache(maxsize=64)
def _font(size: int, bold: bool = True):
    size = max(8, int(size))
    for name in (_BOLD_FONTS if bold else _REG_FONTS):
        for d in _FONT_DIRS:
            path = os.path.join(d, name)
            if os.path.exists(path):
                try:
                    return ImageFont.truetype(path, size)
                except Exception:
                    continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = (hex_color or "#FFFFFF").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except (ValueError, IndexError):
        return 255, 255, 255


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def _gradient(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    w, h = size
    strip = Image.new("RGB", (1, h))
    px = strip.load()
    for y in range(h):
        px[0, y] = _mix(top, bottom, y / max(1, h - 1))
    return strip.resize((w, h))


def _glow(base: Image.Image, center: tuple[int, int], radius: int, color: tuple[int, int, int], opacity: float) -> None:
    """Ajoute une lueur radiale colorée (approx. gaussienne via gradient radial Pillow)."""
    w, h = base.size
    grad = Image.radial_gradient("L").resize((radius * 2, radius * 2))  # noir au centre → blanc aux bords
    inv = grad.point(lambda v: int((255 - v) * opacity))
    layer = Image.new("RGB", (radius * 2, radius * 2), color)
    base.paste(layer, (center[0] - radius, center[1] - radius), inv)


def _vignette(base: Image.Image, strength: float = 0.55) -> Image.Image:
    w, h = base.size
    mask = Image.radial_gradient("L").resize((w, h))
    dark = Image.new("RGB", (w, h), (0, 0, 0))
    mask = mask.point(lambda v: int(max(0, (v - 90)) * strength * 1.3))
    return Image.composite(dark, base, mask)


def _star_points(cx: float, cy: float, outer: float, inner: float, points: int = 5, rotation: float = -90.0) -> list[tuple[float, float]]:
    pts = []
    for i in range(points * 2):
        r = outer if i % 2 == 0 else inner
        a = math.radians(rotation + i * 180.0 / points)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _poly_regular(cx: float, cy: float, r: float, sides: int, rotation: float = -90.0) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(math.radians(rotation + i * 360.0 / sides)), cy + r * math.sin(math.radians(rotation + i * 360.0 / sides))) for i in range(sides)]


def _render_emblem(emblem: str, accent: str, accent2: str, dark: str, px: int) -> Image.Image:
    """Dessine un emblème vectoriel centré sur un calque transparent (rendu 2× puis réduit)."""
    scale = 2
    s = px * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = s / 2.0
    R = s * 0.40
    A = _rgb(accent) + (255,)
    A2 = _rgb(accent2) + (255,)
    D = _rgb(dark) + (255,)
    lw = max(3, int(s * 0.022))

    # Anneau extérieur commun
    d.ellipse((c - R * 1.16, c - R * 1.16, c + R * 1.16, c + R * 1.16), outline=_rgb(accent2) + (170,), width=max(2, lw // 2))
    if emblem == "shield":
        outer = [(c, c - R), (c + R * 0.82, c - R * 0.62), (c + R * 0.82, c + R * 0.12), (c, c + R * 1.02), (c - R * 0.82, c + R * 0.12), (c - R * 0.82, c - R * 0.62)]
        d.polygon(outer, fill=A2)
        inner = [(c, c - R * 0.78), (c + R * 0.62, c - R * 0.48), (c + R * 0.62, c + R * 0.06), (c, c + R * 0.78), (c - R * 0.62, c + R * 0.06), (c - R * 0.62, c - R * 0.48)]
        d.polygon(inner, fill=D)
        d.polygon(_star_points(c, c - R * 0.08, R * 0.42, R * 0.17), fill=A)
    elif emblem == "scp":
        d.ellipse((c - R, c - R, c + R, c + R), outline=A, width=lw * 2)
        d.ellipse((c - R * 0.3, c - R * 0.3, c + R * 0.3, c + R * 0.3), outline=A2, width=lw)
        for k in range(3):
            ang = math.radians(-90 + k * 120)
            tip = (c + R * 0.3 * math.cos(ang), c + R * 0.3 * math.sin(ang))
            base_c = (c + R * 0.86 * math.cos(ang), c + R * 0.86 * math.sin(ang))
            perp = (-math.sin(ang), math.cos(ang))
            half = R * 0.2
            p1 = (base_c[0] + perp[0] * half, base_c[1] + perp[1] * half)
            p2 = (base_c[0] - perp[0] * half, base_c[1] - perp[1] * half)
            d.polygon([tip, p1, p2], fill=A)
    elif emblem == "saber":
        d.line((c - R * 0.66, c + R * 0.66, c + R * 0.42, c - R * 0.42), fill=A, width=int(R * 0.2))
        d.line((c - R * 0.66, c + R * 0.66, c - R * 0.36, c + R * 0.36), fill=A2, width=int(R * 0.24))
        d.ellipse((c - R * 0.98, c - R * 0.98, c + R * 0.98, c + R * 0.98), outline=A2 + (200,), width=max(2, lw))
        d.ellipse((c + R * 0.22, c - R * 0.66, c + R * 0.38, c - R * 0.5), fill=A2)
    elif emblem == "crown":
        pts = [(c - R * 0.85, c + R * 0.5), (c - R * 1.0, c - R * 0.38), (c - R * 0.46, c + R * 0.02), (c, c - R * 0.66), (c + R * 0.46, c + R * 0.02), (c + R * 1.0, c - R * 0.38), (c + R * 0.85, c + R * 0.5)]
        d.polygon(pts, fill=A)
        d.rectangle((c - R * 0.85, c + R * 0.5, c + R * 0.85, c + R * 0.72), fill=A2)
        for dx, dy in ((-1.0, -0.38), (0, -0.66), (1.0, -0.38)):
            d.ellipse((c + R * dx - R * 0.1, c + R * dy - R * 0.1, c + R * dx + R * 0.1, c + R * dy + R * 0.1), fill=A2)
    elif emblem == "sword":
        d.polygon([(c, c - R * 1.02), (c + R * 0.15, c - R * 0.7), (c + R * 0.15, c + R * 0.36), (c - R * 0.15, c + R * 0.36), (c - R * 0.15, c - R * 0.7)], fill=A2)
        d.line((c, c - R * 0.9, c, c + R * 0.3), fill=A, width=max(2, lw // 2))
        d.rounded_rectangle((c - R * 0.48, c + R * 0.34, c + R * 0.48, c + R * 0.5), radius=R * 0.06, fill=A)
        d.rectangle((c - R * 0.08, c + R * 0.5, c + R * 0.08, c + R * 0.86), fill=A2)
        d.ellipse((c - R * 0.13, c + R * 0.82, c + R * 0.13, c + R * 1.08), fill=A)
    elif emblem == "bolt":
        d.polygon([(c + R * 0.18, c - R * 1.0), (c - R * 0.5, c + R * 0.1), (c - R * 0.04, c + R * 0.1), (c - R * 0.22, c + R * 1.0), (c + R * 0.5, c - R * 0.14), (c + R * 0.04, c - R * 0.14)], fill=A)
    elif emblem == "hex":
        d.polygon(_poly_regular(c, c, R * 0.98, 6), outline=A, width=lw * 2)
        d.polygon(_poly_regular(c, c, R * 0.58, 6), fill=A2)
        d.ellipse((c - R * 0.2, c - R * 0.2, c + R * 0.2, c + R * 0.2), fill=A)
    else:  # star
        d.polygon(_star_points(c, c, R * 1.0, R * 0.42), fill=A)
        d.polygon(_star_points(c, c, R * 0.55, R * 0.24), fill=D)
        d.polygon(_star_points(c, c, R * 0.38, R * 0.16), fill=A2)
    # Réduction pour lisser
    return img.resize((px, px), Image.Resampling.LANCZOS)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=font) <= max_width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:3]


def _fit_lines(draw, text: str, max_width: int, max_lines: int, start: int, minimum: int, bold: bool = True):
    """Réduit la police jusqu'à tenir dans max_lines lignes de max_width."""
    size = start
    while size > minimum:
        font = _font(size, bold)
        lines = _wrap(draw, text, font, max_width)
        if len(lines) <= max_lines and all(draw.textlength(ln, font=font) <= max_width for ln in lines):
            return font, lines
        size -= max(2, size // 16)
    font = _font(minimum, bold)
    return font, _wrap(draw, text, font, max_width)[:max_lines]


def _draw_text_block(base: Image.Image, draw, lines, font, x: int, y: int, fill, line_gap: float = 1.12, align: str = "left", box_w: int = 0, shadow: bool = True) -> int:
    ascent, descent = font.getmetrics()
    lh = int((ascent + descent) * line_gap)
    cy = y
    for ln in lines:
        w = draw.textlength(ln, font=font)
        tx = x if align == "left" else (x + (box_w - w) / 2 if align == "center" else x + box_w - w)
        if shadow:
            draw.text((tx + max(2, lh // 22), cy + max(2, lh // 20)), ln, font=font, fill=(0, 0, 0, 180))
        draw.text((tx, cy), ln, font=font, fill=fill)
        cy += lh
    return cy


def generate_local_image(kind: str = "logo", title: str = "", subtitle: str = "", style: str = "militaire",
                         emblem: str | None = None, size: tuple[int, int] | None = None, seed_text: str = "") -> dict[str, Any]:
    """Génère un visuel local et retourne {png_bytes, width, height, model, engine, elapsed_ms}."""
    import time
    t0 = time.perf_counter()
    spec = IMAGE_KINDS.get(kind, IMAGE_KINDS["logo"])
    w, h = size or tuple(spec["size"])
    pal = LOCAL_PALETTES.get(style, LOCAL_PALETTES["militaire"])
    emblem = emblem or pal.get("emblem", "star")
    title = (title or "NX-DISBUILD").strip().upper()
    subtitle = (subtitle or "").strip()
    rng = random.Random(int(hashlib.sha256(f"{title}|{subtitle}|{style}|{kind}|{seed_text}".encode()).hexdigest()[:8], 16))

    bg_top, bg_bottom = _rgb(pal["bg"][0]), _rgb(pal["bg"][1])
    accent, accent2, text_col = _rgb(pal["accent"]), _rgb(pal["accent2"]), _rgb(pal["text"])
    img = _gradient((w, h), bg_top, bg_bottom)

    # Bandes diagonales discrètes
    stripes = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stripes)
    step = max(46, w // 16)
    for x in range(-h, w + step, step):
        sd.line((x, h, x + h, 0), fill=accent2 + (rng.randint(8, 20),), width=max(6, step // 4))
    img.paste(Image.alpha_composite(img.convert("RGBA"), stripes).convert("RGB"))

    square = w <= h * 1.15
    if square:
        cx, cy = w // 2, int(h * 0.36)
        er = int(min(w, h) * 0.30)
        _glow(img, (cx, cy), int(er * 1.55), _mix(bg_top, accent, 0.35), 0.55)
    else:
        cx, cy = int(w * 0.21), h // 2
        er = int(h * 0.58)
        _glow(img, (cx, cy), int(er * 1.3), _mix(bg_top, accent, 0.35), 0.55)
        _glow(img, (int(w * 0.78), int(h * 0.2)), int(h * 0.6), _mix(bg_top, accent2, 0.3), 0.35)
    img = _vignette(img, 0.6)
    draw = ImageDraw.Draw(img, "RGBA")

    # Emblème
    emb = _render_emblem(emblem, pal["accent"], pal["accent2"], pal["bg"][0], er * 2)
    img.paste(emb, (cx - er, cy - er), emb)
    draw = ImageDraw.Draw(img, "RGBA")

    # Cadre décoratif
    m = max(10, int(min(w, h) * 0.035))
    frame_col = accent + (150,)
    draw.rectangle((m, m, w - m, h - m), outline=frame_col, width=max(2, m // 7))
    cl = max(18, int(min(w, h) * 0.07))
    lw = max(4, m // 3)
    for (x0, y0, dx, dy) in ((m, m, 1, 1), (w - m, m, -1, 1), (m, h - m, 1, -1), (w - m, h - m, -1, -1)):
        draw.line((x0, y0, x0 + dx * cl, y0), fill=accent + (255,), width=lw)
        draw.line((x0, y0, x0, y0 + dy * cl), fill=accent + (255,), width=lw)

    if square:
        box_x, box_w = int(w * 0.09), int(w * 0.82)
        title_font, title_lines = _fit_lines(draw, title, box_w, 2, int(h * 0.105), max(18, int(h * 0.05)))
        y = int(h * 0.62)
        y = _draw_text_block(img, draw, title_lines, title_font, box_x, y, text_col + (255,), 1.06, "center", box_w)
        draw = ImageDraw.Draw(img, "RGBA")
        # Ligne d'accent
        ly = y + int(h * 0.015)
        bar_w = int(box_w * 0.22)
        draw.rounded_rectangle((w // 2 - bar_w // 2, ly, w // 2 + bar_w // 2, ly + max(4, h // 128)), radius=4, fill=accent + (255,))
        if subtitle:
            sub_font, sub_lines = _fit_lines(draw, subtitle, box_w, 2, int(h * 0.045), max(12, int(h * 0.024)), bold=False)
            _draw_text_block(img, draw, sub_lines, sub_font, box_x, ly + int(h * 0.035), _mix(text_col, accent, 0.25) + (235,), 1.15, "center", box_w)
    else:
        tx = int(w * 0.40)
        box_w = int(w * 0.54)
        title_font, title_lines = _fit_lines(draw, title, box_w, 2, int(h * 0.19), max(20, int(h * 0.085)))
        ascent, descent = title_font.getmetrics()
        line_h = int((ascent + descent) * 1.06)
        total_h = line_h * len(title_lines) + (int(h * 0.075) if subtitle else 0)
        y = max(int(h * 0.16), (h - total_h) // 2)
        y = _draw_text_block(img, draw, title_lines, title_font, tx, y, text_col + (255,), 1.06, "left", box_w)
        draw = ImageDraw.Draw(img, "RGBA")
        draw.rounded_rectangle((tx, y + int(h * 0.015), tx + int(box_w * 0.2), y + int(h * 0.015) + max(4, h // 120)), radius=4, fill=accent + (255,))
        if subtitle:
            sub_font, sub_lines = _fit_lines(draw, subtitle, box_w, 2, int(h * 0.075), max(12, int(h * 0.036)), bold=False)
            _draw_text_block(img, draw, sub_lines, sub_font, tx, y + int(h * 0.05), _mix(text_col, accent, 0.25) + (235,), 1.15, "left", box_w)

    out = Image.new("RGB", (w, h), bg_top)
    out.paste(img.convert("RGB"), (0, 0))
    buf = io.BytesIO()
    out.save(buf, format="PNG", optimize=True)
    return {
        "png_bytes": buf.getvalue(), "width": w, "height": h, "model": f"local:{emblem}",
        "engine": "local", "elapsed_ms": int((time.perf_counter() - t0) * 1000), "emblem": emblem,
    }


def suggest_emblem(style: str) -> str:
    return LOCAL_PALETTES.get(style, LOCAL_PALETTES["militaire"]).get("emblem", "star")


def emblem_label(emblem: str) -> str:
    return LOCAL_EMBLEMS.get(emblem, emblem)
