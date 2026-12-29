"""Orchestration de la génération de plans de serveur avec NVIDIA NIM."""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

from ai.nim_client import NimClient, NimError
from ai.prompts import REPAIR_PROMPT, build_generation_messages
from core.plan import count_stats, normalize_plan

StageCallback = Callable[[str], None] | None


class PlannerError(Exception):
    """Erreur de génération de plan (message destiné à l'utilisateur)."""


_THINK_RE = re.compile(r"<(think|thinking|reasoning)>.*?</\1>", re.IGNORECASE | re.DOTALL)


def strip_reasoning(text: str) -> str:
    """Retire les blocs de raisonnement internes de certains modèles."""
    s = _THINK_RE.sub("", text or "")
    # Bloc  non fermé (réponse tronquée) : on garde ce qui suit la fermeture si présente
    if "<think>" in s.lower() and "</think>" in s.lower():
        s = s[s.lower().rfind("</think>") + len("</think>"):]
    return s.strip()


def _extract_balanced_object(text: str) -> str | None:
    """Extrait le premier objet JSON équilibré en tenant compte des chaînes."""
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
        start = text.find("{", start + 1)
    return None


def _repair_json(text: str) -> str:
    """Réparations légères : virgules finales, guillemets courbes, commentaires en début de ligne."""
    s = text.replace("\u201c", '"').replace("\u201d", '"').replace("\u00a0", " ")
    s = re.sub(r"^\s*//.*$", "", s, flags=re.MULTILINE)
    s = re.sub(r",\s*([}\]])", r"\1", s)
    return s


def extract_json(text: str) -> dict[str, Any]:
    """Extrait un objet JSON d'une réponse de modèle (gère fences, texte autour, small repairs)."""
    raw = strip_reasoning(text or "").strip()
    if not raw:
        raise ValueError("Réponse vide.")
    candidates: list[str] = []
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.DOTALL | re.IGNORECASE)
    if fence:
        candidates.append(fence.group(1).strip())
    candidates.append(raw)
    balanced = _extract_balanced_object(raw)
    if balanced:
        candidates.append(balanced)
    last_err: Exception | None = None
    for cand in candidates:
        for attempt in (cand, _repair_json(cand)):
            try:
                obj = json.loads(attempt)
                if isinstance(obj, dict):
                    return obj
            except (ValueError, TypeError) as exc:
                last_err = exc
    raise ValueError(f"JSON invalide : {last_err}")


def _plan_looks_usable(plan: dict[str, Any]) -> tuple[bool, str]:
    stats = count_stats(plan)
    if stats["categories"] < 1:
        return False, "aucune catégorie"
    if stats["channels"] < 1:
        return False, "aucun salon"
    if stats["roles"] < 1:
        return False, "aucun rôle personnalisé"
    return True, ""


def generate_plan(ctx, request: str, *, model: str | None = None, temperature: float | None = None,
                  top_p: float | None = None, max_tokens: int | None = None,
                  existing_plan: dict[str, Any] | None = None, on_stage: StageCallback = None,
                  source: str = "ia") -> dict[str, Any]:
    """Génère (ou modifie) un plan avec NVIDIA NIM, le normalise et journalise la génération.

    Retourne {plan, warnings, model, tokens, duration_ms, generation_id, stage}.
    Lève PlannerError avec un message clair en cas d'échec.
    """
    request = (request or "").strip()
    if len(request) < 8:
        raise PlannerError("Décrivez votre demande en quelques mots (au moins 8 caractères).")
    settings = ctx.settings
    used_model = (model or settings.model).strip()
    temp = settings.temperature if temperature is None else float(temperature)
    topp = settings.top_p if top_p is None else float(top_p)
    mtok = settings.max_tokens if max_tokens is None else int(max_tokens)

    def stage(msg: str) -> None:
        if on_stage:
            try:
                on_stage(msg)
            except Exception:
                pass

    try:
        client: NimClient = ctx.nim_client()
    except NimError as err:
        _log_failed(ctx, request, used_model, {"temperature": temp, "top_p": topp, "max_tokens": mtok}, err.message, 0, 0)
        raise PlannerError(err.message) from err

    messages = build_generation_messages(request, existing_plan)
    t0 = time.perf_counter()
    stage(f"Connexion au modèle « {used_model} »…")
    tokens = 0
    try:
        result = client.chat(used_model, messages, temperature=temp, top_p=topp, max_tokens=mtok)
        tokens += result.total_tokens
        stage("Analyse de la réponse du modèle…")
        try:
            raw_plan = extract_json(result.content)
            plan, warnings = normalize_plan(raw_plan)
            usable, reason = _plan_looks_usable(plan)
            if not usable:
                raise ValueError(f"plan incomplet ({reason})")
            if result.finish_reason == "length":
                warnings.insert(0, "La réponse du modèle a atteint la limite de jetons : le plan peut être incomplet.")
        except Exception as first_err:
            # Deuxième tentative : demander une réparation au modèle
            stage("Réponse incomplète : demande de correction au modèle…")
            repair_messages = messages + [
                {"role": "assistant", "content": result.content[:6000]},
                {"role": "user", "content": REPAIR_PROMPT},
            ]
            result = client.chat(used_model, repair_messages, temperature=0.15, top_p=1.0, max_tokens=mtok)
            tokens += result.total_tokens
            try:
                raw_plan = extract_json(result.content)
                plan, warnings = normalize_plan(raw_plan)
                usable, reason = _plan_looks_usable(plan)
                if not usable:
                    raise ValueError(f"plan incomplet ({reason})")
            except Exception as second_err:
                raise PlannerError(
                    "Le modèle n'a pas produit de plan exploitable (réponse non conforme au format JSON). "
                    "Réessayez, reformulez la demande ou choisissez un autre modèle dans les paramètres. "
                    f"Erreur : {second_err}"
                ) from second_err
    except PlannerError as err:
        dur = int((time.perf_counter() - t0) * 1000)
        _log_failed(ctx, request, used_model, {"temperature": temp, "top_p": topp, "max_tokens": mtok}, str(err), dur, tokens)
        raise
    except NimError as err:
        dur = int((time.perf_counter() - t0) * 1000)
        _log_failed(ctx, request, used_model, {"temperature": temp, "top_p": topp, "max_tokens": mtok}, err.message, dur, tokens)
        raise PlannerError(err.message) from err
    except Exception as exc:
        dur = int((time.perf_counter() - t0) * 1000)
        _log_failed(ctx, request, used_model, {"temperature": temp, "top_p": topp, "max_tokens": mtok}, str(exc), dur, tokens)
        raise PlannerError(f"Erreur pendant la génération : {exc}") from exc

    dur = int((time.perf_counter() - t0) * 1000)
    plan.setdefault("meta", {})
    plan["meta"]["generator"] = "ia"
    plan["meta"]["prompt"] = request[:2000]
    plan["meta"]["model"] = used_model
    stage("Plan validé.")
    gen_id = ctx.db.add_generation(
        kind="plan", prompt=request, model=used_model,
        parameters={"temperature": temp, "top_p": topp, "max_tokens": mtok, "mode": "modification" if existing_plan else "creation"},
        status="success", duration_ms=dur, tokens=tokens, result_ref=plan["server"]["name"], server_id=None,
    )
    ctx.notify("generations")
    ctx.logger.info("Plan généré avec %s (%s jetons, %s ms)", used_model, tokens, dur)
    return {"plan": plan, "warnings": warnings, "model": used_model, "tokens": tokens, "duration_ms": dur, "generation_id": gen_id}


def _log_failed(ctx, request: str, model: str, params: dict[str, Any], error: str, duration_ms: int, tokens: int) -> None:
    try:
        ctx.db.add_generation(kind="plan", prompt=request[:2000], model=model, parameters=params, status="error",
                              error=error[:600], duration_ms=duration_ms, tokens=tokens)
        ctx.notify("generations")
    except Exception:
        pass
    ctx.logger.warning("Échec de génération IA : %s", error)
