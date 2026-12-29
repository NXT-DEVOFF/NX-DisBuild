"""Génération d'images via l'API NVIDIA NIM (FLUX.1, Stable Diffusion XL)."""
from __future__ import annotations

import base64
import io
import math
import time
from typing import Any

import requests

from ai.nim_client import NimError, _extract_error_detail, map_http_error, request_error
from generators.image_specs import IMAGE_KINDS

DEFAULT_IMAGE_BASE_URL = "https://ai.api.nvidia.com/v1/genai"

# Tailles autorisées par les points de terminaison hébergés FLUX (multiples de 64, de 768 à 1344).
_FLUX_SIZES = [768, 832, 896, 960, 1024, 1088, 1152, 1216, 1280, 1344]

IMAGE_MODELS: list[dict[str, str]] = [
    {"id": "black-forest-labs/flux.1-schnell", "label": "FLUX.1 schnell (rapide, 4 étapes)", "engine": "flux_schnell"},
    {"id": "black-forest-labs/flux.1-dev", "label": "FLUX.1 dev (qualité, 50 étapes)", "engine": "flux_dev"},
    {"id": "stabilityai/stable-diffusion-xl", "label": "Stable Diffusion XL", "engine": "sdxl"},
]


class ImageError(NimError):
    """Erreur de génération d'image (message en français)."""


def image_model_engine(model_id: str) -> str:
    m = (model_id or "").lower()
    for info in IMAGE_MODELS:
        if info["id"] == model_id:
            return info["engine"]
    if "schnell" in m:
        return "flux_schnell"
    if "flux" in m:
        return "flux_dev"
    if "stable-diffusion" in m or "sdxl" in m or "sd3" in m:
        return "sdxl"
    return "flux_dev"


def image_model_label(model_id: str) -> str:
    for info in IMAGE_MODELS:
        if info["id"] == model_id:
            return info["label"]
    return model_id


def _closest_flux_size(width: int, height: int) -> tuple[int, int]:
    ratio = width / max(1, height)
    best = (1024, 1024)
    best_score = 1e9
    for w in _FLUX_SIZES:
        for h in _FLUX_SIZES:
            score = abs(math.log((w / h) / ratio))
            # pénalise les très grandes résolutions pour limiter le temps de calcul
            score += (w * h) / (1344 * 1344) * 0.05
            if score < best_score:
                best_score, best = score, (w, h)
    return best


def _center_crop_resize(img, size: tuple[int, int]):
    from PIL import Image
    tw, th = size
    w, h = img.size
    target_ratio = tw / th
    src_ratio = w / h
    if src_ratio > target_ratio:
        new_w = int(round(h * target_ratio))
        left = (w - new_w) // 2
        img = img.crop((left, 0, left + new_w, h))
    elif src_ratio < target_ratio:
        new_h = int(round(w / target_ratio))
        top = (h - new_h) // 2
        img = img.crop((0, top, w, top + new_h))
    resample = getattr(Image, "Resampling", Image).LANCZOS
    return img.resize((tw, th), resample)


def fit_to_size(image_bytes: bytes, size: tuple[int, int]) -> bytes:
    """Recadre au centre et redimensionne une image aux dimensions demandées (PNG)."""
    from PIL import Image
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    out = _center_crop_resize(img, size)
    buf = io.BytesIO()
    out.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


class ImageClient:
    """Client de génération d'images NVIDIA NIM."""

    def __init__(self, api_key: str, base_url: str = DEFAULT_IMAGE_BASE_URL, timeout: int = 180):
        self.api_key = (api_key or "").strip()
        self.base_url = (base_url or DEFAULT_IMAGE_BASE_URL).strip().rstrip("/") or DEFAULT_IMAGE_BASE_URL
        self.timeout = timeout

    def endpoint_for(self, model_id: str) -> str:
        if "{model}" in self.base_url:
            return self.base_url.format(model=model_id)
        return f"{self.base_url}/{model_id}"

    def build_payload(self, model_id: str, prompt: str, width: int, height: int, *, negative_prompt: str | None = None,
                      seed: int = 0, steps: int | None = None, cfg_scale: float | None = None) -> dict[str, Any]:
        engine = image_model_engine(model_id)
        if engine == "sdxl":
            prompts: list[dict[str, Any]] = [{"text": prompt, "weight": 1}]
            if negative_prompt:
                prompts.append({"text": negative_prompt, "weight": -1})
            return {
                "text_prompts": prompts,
                "cfg_scale": float(cfg_scale if cfg_scale is not None else 7.0),
                "sampler": "K_EULER",
                "seed": int(seed),
                "steps": int(steps or 30),
            }
        gw, gh = _closest_flux_size(width, height)
        if engine == "flux_schnell":
            return {"prompt": prompt, "width": gw, "height": gh, "cfg_scale": 0, "mode": "base", "samples": 1, "steps": 4}
        return {
            "prompt": prompt, "width": gw, "height": gh, "mode": "base", "samples": 1,
            "steps": int(steps or 50), "cfg_scale": float(cfg_scale if cfg_scale is not None else 3.5),
        }

    def generate(self, model_id: str, prompt: str, *, kind: str = "logo", target_size: tuple[int, int] | None = None,
                 negative_prompt: str | None = None, seed: int = 0, steps: int | None = None,
                 cfg_scale: float | None = None) -> dict[str, Any]:
        """Génère une image et retourne {png_bytes, width, height, model, generation_size, elapsed_ms}."""
        if not self.api_key:
            raise ImageError("missing_key", "Aucune clé API NVIDIA n'est enregistrée. Ajoutez-la dans Paramètres → Intelligence artificielle.")
        if not prompt.strip():
            raise ImageError("empty_prompt", "Décrivez l'image à générer.")
        size = target_size or tuple(IMAGE_KINDS.get(kind, IMAGE_KINDS["logo"])["size"])
        payload = self.build_payload(model_id, prompt.strip(), size[0], size[1], negative_prompt=negative_prompt, seed=seed, steps=steps, cfg_scale=cfg_scale)
        url = self.endpoint_for(model_id)
        if not (url.startswith("http://") or url.startswith("https://")):
            raise ImageError("bad_url", "L'URL de base de l'API d'images NVIDIA est invalide.")
        t0 = time.perf_counter()
        try:
            resp = requests.post(url, headers={
                "Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                "Accept": "application/json", "User-Agent": "NX-DisBuild/1.0",
            }, json=payload, timeout=self.timeout)
        except Exception as exc:
            err = request_error(exc)
            raise ImageError(err.code, err.message, err.detail, err.status) from exc
        if resp.status_code >= 400:
            detail = _extract_error_detail(resp)
            err = map_http_error(resp.status_code, detail, model_id, service="NVIDIA (images)")
            raise ImageError(err.code, err.message, err.detail, err.status)
        try:
            data = resp.json()
        except ValueError as exc:
            raise ImageError("bad_response", "Réponse illisible de l'API d'images NVIDIA.") from exc
        raw_b64, finish = self._extract_image_b64(data)
        if finish and finish.upper() == "CONTENT_FILTERED":
            raise ImageError("content_filtered", "L'image a été bloquée par le filtre de contenu NVIDIA. Reformulez votre description.")
        if finish and finish.upper() == "ERROR":
            raise ImageError("generation_failed", "NVIDIA n'a pas pu générer l'image (échec du moteur de génération).")
        if not raw_b64:
            raise ImageError("no_image", "L'API NVIDIA n'a renvoyé aucune image. Vérifiez le modèle d'image choisi.")
        try:
            raw_bytes = base64.b64decode(raw_b64)
            png = fit_to_size(raw_bytes, size)
        except Exception as exc:
            raise ImageError("decode_error", f"Image reçue illisible : {exc}") from exc
        return {
            "png_bytes": png, "width": size[0], "height": size[1], "model": model_id,
            "generation_size": (payload.get("width"), payload.get("height")),
            "elapsed_ms": int((time.perf_counter() - t0) * 1000), "engine": image_model_engine(model_id),
        }

    @staticmethod
    def _extract_image_b64(data: Any) -> tuple[str | None, str | None]:
        if not isinstance(data, dict):
            return None, None
        artifacts = data.get("artifacts")
        if isinstance(artifacts, list) and artifacts:
            art = artifacts[0]
            if isinstance(art, dict):
                return art.get("base64"), art.get("finishReason") or art.get("finish_reason")
        items = data.get("data")
        if isinstance(items, list) and items and isinstance(items[0], dict):
            return items[0].get("b64_json"), items[0].get("finish_reason")
        images = data.get("images")
        if isinstance(images, list) and images:
            first = images[0]
            if isinstance(first, str):
                return first, None
            if isinstance(first, dict):
                return first.get("base64") or first.get("b64_json"), first.get("finishReason")
        if isinstance(data.get("image"), str):
            return data["image"], data.get("finishReason")
        return None, None
