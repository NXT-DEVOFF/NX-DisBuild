"""Tâches en arrière-plan (QThread) : appels IA, Discord, images, tests de connexion.

Aucune requête réseau ne doit bloquer le thread de l'interface : chaque opération longue passe
par un worker qui émet des signaux Qt (thread-safe).
"""
from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from core import paths
from core.engine import engine_module
from security.redact import redact


class FnWorker(QThread):
    """Exécute une fonction Python dans un thread et émet son résultat ou son erreur."""

    done = Signal(object)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any, parent: Any = None, pass_progress: bool = False, **kwargs: Any):
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs
        self._pass_progress = pass_progress
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def emit_progress(self, *args: Any) -> None:
        if len(args) >= 2:
            text = f"{str(args[0]).upper():<5}  {args[1]}"
        else:
            text = str(args[0]) if args else ""
        self.progress.emit(text)

    def run(self) -> None:
        try:
            if self._pass_progress:
                kwargs = dict(self._kwargs)
                kwargs["progress"] = self.emit_progress
                try:
                    import inspect
                    if "is_cancelled" in inspect.signature(self._fn).parameters:
                        kwargs["is_cancelled"] = self.is_cancelled
                except (TypeError, ValueError):
                    pass
                result = self._fn(*self._args, **kwargs)
            else:
                result = self._fn(*self._args, **self._kwargs)
        except Exception as exc:  # remonté tel quel à l'interface
            self.failed.emit(redact(str(exc) or exc.__class__.__name__))
            return
        self.done.emit(result)


# ---------------------------------------------------------------------------
# NVIDIA : test de connexion, liste des modèles, génération de plan
# ---------------------------------------------------------------------------
def test_nvidia_connection(ctx, model: str | None = None) -> dict[str, Any]:
    client = ctx.nim_client()
    report = client.test_connection(model)
    ctx.log("ia", "Test de connexion NVIDIA réussi", report.get("model_tested") or "", "success",
            {"latence_ms": report.get("latency_ms"), "modeles": len(report.get("models", []))})
    return report


def fetch_nvidia_models(ctx) -> list[str]:
    client = ctx.nim_client()
    models = client.list_models()
    return models


def generate_plan_task(ctx, request: str, *, model: str | None = None, existing_plan: dict[str, Any] | None = None,
                       temperature: float | None = None, top_p: float | None = None, max_tokens: int | None = None,
                       progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    from ai.planner import generate_plan
    result = generate_plan(ctx, request, model=model, existing_plan=existing_plan, temperature=temperature,
                           top_p=top_p, max_tokens=max_tokens, on_stage=progress)
    return result


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------
def generate_image_task(ctx, *, engine: str, kind: str, title: str, subtitle: str, style: str, prompt: str,
                        emblem: str | None = None, model_id: str | None = None, server_id: int | None = None) -> dict[str, Any]:
    """Génère une image (NVIDIA NIM ou générateur local), l'enregistre et crée la ligne en base."""
    from core.utils import now_iso
    if engine == "local":
        from generators.images import generate_local_image
        res = generate_local_image(kind=kind, title=title or prompt[:40], subtitle=subtitle, style=style, emblem=emblem)
        label_model = f"local ({res.get('emblem', '')})"
        params_used = {"style": style, "emblem": emblem}
    else:
        from generators.image_specs import IMAGE_KINDS, IMAGE_STYLES
        client = ctx.image_client()
        mid = model_id or ctx.settings.image_model
        kind_info = IMAGE_KINDS.get(kind, IMAGE_KINDS["logo"])
        style_info = IMAGE_STYLES.get(style, {})
        user_prompt = (prompt or "").strip()
        parts = [p for p in [user_prompt, kind_info["prompt"], style_info.get("en", style), "masterpiece, high detail, sharp focus, professional"] if p]
        full_prompt = ", ".join(parts)
        negative = "text, watermark, blurry, low quality, deformed, extra limbs, logo letters"
        res = client.generate(mid, full_prompt, kind=kind, negative_prompt=negative, seed=0)
        label_model = mid
        params_used = {"style": style, "full_prompt": full_prompt}
    filename = f"img_{now_iso().replace('-', '').replace(':', '').replace(' ', '_')}.png"
    path = paths.images_dir() / filename
    path.write_bytes(res["png_bytes"])
    image_id = ctx.db.add_image(kind=kind, prompt=prompt or title, file_path=str(path), model=label_model,
                                engine=engine, width=res["width"], height=res["height"], server_id=server_id)
    ctx.db.add_generation(kind="image", prompt=(prompt or title)[:500], model=label_model, parameters=params_used,
                          status="success", duration_ms=res.get("elapsed_ms", 0), server_id=server_id, result_ref=str(path))
    ctx.log("ia", "Image générée", filename, "success", {"type": kind, "moteur": engine, "modele": label_model})
    ctx.notify("generations")
    ctx.notify("images")
    return {"image_id": image_id, "file_path": str(path), "width": res["width"], "height": res["height"],
            "model": label_model, "engine": engine, "elapsed_ms": res.get("elapsed_ms", 0), "kind": kind}


# ---------------------------------------------------------------------------
# Discord : jeton de bot, serveurs, pré-vérification, déploiement, panneaux
# ---------------------------------------------------------------------------
def validate_bot_token_task(token: str) -> dict[str, Any]:
    rest = engine_module("rest")
    return rest.fetch_bot_info(token)


def fetch_guilds_task(token: str) -> list[dict[str, Any]]:
    rest = engine_module("rest")
    return rest.fetch_guilds(token)


def preflight_task(token: str, guild_id: str) -> dict[str, Any]:
    rest = engine_module("rest")
    return rest.preflight(token, guild_id)


def fetch_text_channels_task(token: str, guild_id: str) -> list[dict[str, Any]]:
    rest = engine_module("rest")
    return rest.fetch_guild_text_channels(token, guild_id)


def post_ticket_panel_task(token: str, channel_id: str, system: dict[str, Any], server_name: str, old_message_id: str | None = None) -> dict[str, Any]:
    rest = engine_module("rest")
    return rest.post_ticket_panel(token, channel_id, system, server_name, old_message_id)


def deploy_task(ctx, server_id: int, token: str, guild_id: str, *, options: dict[str, Any], progress: Callable[[str, str], None],
                is_cancelled: Callable[[], bool]) -> dict[str, Any]:
    """Déploie le plan d'un serveur sur Discord puis enregistre le rapport dans la base."""
    deployer = engine_module("deployer")
    srv = ctx.get_server(server_id)
    if not srv or not srv.get("plan"):
        raise RuntimeError("Plan introuvable.")
    plan = srv["plan"]
    opts = deployer.DeployOptions(
        rename_server=bool(options.get("rename_server")), update_icon=bool(options.get("update_icon")),
        post_messages=bool(options.get("post_messages", True)), update_existing=bool(options.get("update_existing", True)),
        dry_run=bool(options.get("dry_run")),
    )
    existing = ctx.db.get_deploy_messages(server_id, str(guild_id))
    icon_path = None
    if plan.get("server", {}).get("icon_file"):
        icon_path = paths.images_dir() / plan["server"]["icon_file"]
    report = deployer.deploy_plan(token, str(guild_id), plan, opts, progress=progress, is_cancelled=is_cancelled,
                                  existing_messages=existing, icon_path=icon_path)
    if not report.get("dry_run") and not report.get("cancelled"):
        ctx.apply_deploy_report(server_id, report)
    summary = _deploy_summary(report)
    if report.get("dry_run"):
        ctx.log("discord", f"Simulation de déploiement — {srv['name']}", report.get("guild_name", ""), "info", summary)
    elif report.get("cancelled"):
        ctx.log("discord", f"Déploiement annulé — {srv['name']}", report.get("guild_name", ""), "warning", summary)
    else:
        status = "success" if not report.get("errors") else "warning"
        ctx.log("discord", f"Déploiement terminé — {srv['name']}", report.get("guild_name", ""), status, summary)
    ctx.notify("servers")
    ctx.notify("tickets")
    return report


def _deploy_summary(report: dict[str, Any]) -> dict[str, Any]:
    r, c = report.get("roles", {}), report.get("channels", {})
    msgs = report.get("messages", [])
    return {
        "serveur_discord": report.get("guild_name"),
        "simulation": bool(report.get("dry_run")),
        "annule": bool(report.get("cancelled")),
        "roles_crees": len(r.get("created", [])), "roles_mis_a_jour": len(r.get("updated", [])),
        "categories_creees": len(report.get("categories", {}).get("created", [])),
        "categories_mises_a_jour": len(report.get("categories", {}).get("updated", [])),
        "salons_crees": len(c.get("created", [])), "salons_mis_a_jour": len(c.get("updated", [])),
        "messages_publies": len([m for m in msgs if m.get("action") == "created"]),
        "messages_mis_a_jour": len([m for m in msgs if m.get("action") == "updated"]),
        "avertissements": len(report.get("warnings", [])), "erreurs": len(report.get("errors", [])),
    }


def format_deploy_report(report: dict[str, Any]) -> str:
    r, c = report.get("roles", {}), report.get("channels", {})
    cats = report.get("categories", {})
    msgs = report.get("messages", [])
    prefix = "Simulation" if report.get("dry_run") else ("Déploiement annulé" if report.get("cancelled") else "Déploiement terminé")
    lines = [
        f"{prefix} sur « {report.get('guild_name', '?')} »",
        "",
        f"Rôles : {len(r.get('created', []))} créé(s), {len(r.get('updated', []))} mis à jour, {len(r.get('unchanged', []))} inchangé(s)",
        f"Catégories : {len(cats.get('created', []))} créée(s), {len(cats.get('updated', []))} mise(s) à jour, {len(cats.get('unchanged', []))} inchangée(s)",
        f"Salons : {len(c.get('created', []))} créé(s), {len(c.get('updated', []))} mis à jour, {len(c.get('unchanged', []))} inchangé(s)",
        f"Messages : {len([m for m in msgs if m.get('action') == 'created'])} publié(s), {len([m for m in msgs if m.get('action') == 'updated'])} mis à jour, {len([m for m in msgs if m.get('action') == 'unchanged'])} inchangé(s)",
    ]
    if report.get("guild_renamed"):
        lines.append("Serveur renommé.")
    if report.get("icon_updated"):
        lines.append("Icône du serveur mise à jour.")
    if report.get("warnings"):
        lines.append("")
        lines.append(f"Avertissements ({len(report['warnings'])}) :")
        lines.extend(f"• {w}" for w in report["warnings"][:12])
    if report.get("errors"):
        lines.append("")
        lines.append(f"Erreurs ({len(report['errors'])}) :")
        lines.extend(f"• {e}" for e in report["errors"][:12])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# VPS : test de connexion, statut, installation, actions, journal
# ---------------------------------------------------------------------------
def vps_test_task(cfg: Any) -> dict[str, Any]:
    """Teste la connexion SSH et le diagnostic du VPS (système, Python, systemd, droits)."""
    from core import vps
    return vps.test_connection(cfg)


def vps_status_task(cfg: Any, bot_ids: list[int]) -> dict[int, dict[str, Any]]:
    """État des services et de la connexion Discord des bots sur le VPS (une seule connexion SSH)."""
    from core import vps
    return vps.status_many(cfg, list(bot_ids))


def vps_install_task(ctx: Any, bot_id: int, cfg: Any, progress: Callable[[str], None] | None = None,
                     is_cancelled: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Envoie le bot et sa configuration sur le VPS, puis installe et démarre le service systemd."""
    from core import vps
    return vps.install_bot(ctx, bot_id, cfg, progress=progress, is_cancelled=is_cancelled)


def vps_update_all_task(ctx: Any, bot_ids: list[int], cfg: Any, progress: Callable[[str], None] | None = None,
                        is_cancelled: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Met à jour sur le VPS plusieurs bots (code + configuration), l'un après l'autre.

    Retourne {"results": {bot_id: résultat d'installation}, "errors": {bot_id: message d'erreur}}.
    """
    from core import vps
    total = len(bot_ids)
    results: dict[int, dict[str, Any]] = {}
    errors: dict[int, str] = {}
    for index, raw_id in enumerate(bot_ids, 1):
        bid = int(raw_id)
        if is_cancelled is not None and is_cancelled():
            errors[bid] = "Mise à jour annulée."
            continue
        bot = ctx.db.get_bot(bid)
        name = str(bot["name"]) if bot else f"Bot {bid}"
        if progress is not None:
            try:
                progress(f"Mise à jour {index}/{total} : {name}…")
            except Exception:
                pass

        def _bot_progress(message: str, _name: str = name, _index: int = index) -> None:
            if progress is not None:
                try:
                    progress(f"{_name} ({_index}/{total}) : {message}")
                except Exception:
                    pass

        try:
            results[bid] = vps.install_bot(ctx, bid, cfg, progress=_bot_progress, is_cancelled=is_cancelled)
        except Exception as exc:  # un bot en échec ne bloque pas les autres
            errors[bid] = str(exc) or exc.__class__.__name__
    return {"results": results, "errors": errors}


def vps_action_task(cfg: Any, bot_id: int, action: str) -> dict[str, Any]:
    """Démarre, arrête ou désinstalle le service du bot sur le VPS."""
    from core import vps
    return vps.bot_action(cfg, bot_id, action)


def vps_logs_task(cfg: Any, bot_id: int, lines: int = 120) -> str:
    """Dernières lignes du journal systemd du bot sur le VPS."""
    from core import vps
    return vps.fetch_logs(cfg, bot_id, lines)


def vps_sync_task(ctx: Any, cfg: Any) -> dict[str, Any]:
    """Synchronise les tickets, avertissements et sanctions des bots hébergés sur le VPS."""
    from core import vps
    return vps.sync_activity(ctx, cfg)


def safe_trace(exc: BaseException) -> str:
    return redact("".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-1200:])
