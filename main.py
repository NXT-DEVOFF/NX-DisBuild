"""Point d'entrée de NX-DisBuild.

Usage :
    python main.py              Lance l'application.
    python main.py --self-test  Vérifie l'installation (base, coffre, moteur Discord, modèles, images) sans ouvrir de fenêtre.
    python main.py --version    Affiche la version.
"""
from __future__ import annotations

import os
import sys
import traceback

APP_TITLE = "NX-DisBuild — Studio de serveurs Discord par IA"


def run_self_test() -> int:
    """Vérification autonome de l'installation (utilisée aussi pour valider l'exécutable gelé)."""
    import shutil
    import tempfile

    tmp = tempfile.mkdtemp(prefix="nxdisbuild_selftest_")
    os.environ["NXDISBUILD_DATA_DIR"] = tmp
    results: list[tuple[str, bool, str]] = []
    out_path = os.environ.get("NXDISBUILD_SELFTEST_OUT")
    report: list[str] = []

    def emit(text: str = "") -> None:
        report.append(text)
        if sys.stdout is not None:
            try:
                print(text)
            except Exception:
                pass

    def _flush_report() -> None:
        if out_path:
            try:
                with open(out_path, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(report) + "\n")
            except OSError:
                pass

    def check(name: str, fn) -> None:
        try:
            fn()
            results.append((name, True, ""))
            emit(f"[OK]     {name}")
        except Exception as exc:  # noqa: BLE001
            results.append((name, False, f"{type(exc).__name__}: {exc}"))
            emit(f"[ECHEC]  {name} : {type(exc).__name__}: {exc}")
            if sys.stderr is not None:
                try:
                    traceback.print_exc(limit=3)
                except Exception:
                    pass

    from core import paths
    emit(f"NX-DisBuild {paths.APP_VERSION} — autotest ({'exécutable' if paths.is_frozen() else 'source'})")
    emit(f"Dossier de données temporaire : {tmp}")

    # 1. Interface Qt (imports + thème + icônes + SVG)
    def c_ui() -> None:
        from PySide6.QtCore import QByteArray
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer
        import PySide6
        from ui.theme import build_qss, COLORS
        qss = build_qss()
        assert "QPushButton[variant=\"primary\"]" in qss and "@accent@" not in qss, "QSS non résolu"
        from ui.icons import svg_markup
        renderer = QSvgRenderer(QByteArray(svg_markup("rocket", COLORS["accent"]).encode("utf-8")))
        img = QImage(64, 64, QImage.Format.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        renderer.render(p)
        p.end()
        assert renderer.isValid(), "SVG invalide"
        assert img.width() == 64
        emit(f"         PySide6 {PySide6.__version__}, thème QSS {len(qss)} caractères")

    check("Interface PySide6 (thème, icônes SVG)", c_ui)

    # 2. Moteur Discord : vraie bibliothèque discord.py + modules nx_discord
    def c_engine() -> None:
        from core.engine import engine_module
        dpy = engine_module("__init__") if False else None  # noqa: F841
        from core.engine import ensure_real_discord_py
        real = ensure_real_discord_py()
        assert "site-packages" in str(getattr(real, "__file__", "")).lower() or paths.is_frozen(), f"discord.py réel non chargé : {getattr(real, '__file__', None)}"
        rest = engine_module("rest")
        deployer = engine_module("deployer")
        runtime = engine_module("runtime")
        assert hasattr(deployer, "deploy_plan") and hasattr(deployer, "DeployOptions")
        assert hasattr(runtime, "BotHost") and hasattr(runtime, "RuntimeClient")
        url = rest.build_invite_url("123456789012345678", administrator=True)
        assert url.startswith("https://discord.com/oauth2/authorize?client_id=123456789012345678&permissions=8"), url
        assert rest.clean_token("Bot " + "x" * 40).startswith("xxxx")
        emit(f"         discord.py {real.__version__} — moteur nx_discord chargé")

    check("Moteur Discord (discord.py réel + nx_discord)", c_engine)

    # 3. Contexte, base SQLite, coffre Windows
    ctx = None
    try:
        from core.context import AppContext
        ctx = AppContext()
        ctx.db.stats()
        results.append(("Base de données SQLite & contexte", True, ""))
        emit("[OK]     Base de données SQLite & contexte")
    except Exception as exc:  # noqa: BLE001
        results.append(("Base de données SQLite & contexte", False, str(exc)))
        emit(f"[ECHEC]  Base de données SQLite & contexte : {exc}")

    if ctx is not None:
        def c_vault() -> None:
            label = ctx.vault.backend_label
            assert ctx.vault.available, f"coffre indisponible : {label}"
            probe = "selftest_probe"
            ctx.vault.set_secret(probe, "valeur-test")
            assert ctx.vault.get_secret(probe) == "valeur-test"
            ctx.vault.delete_secret(probe)
            assert not ctx.vault.has_secret(probe)
            emit(f"         coffre : {label} (écriture/lecture/suppression vérifiées)")
        check("Coffre de secrets Windows", c_vault)

        # 4. Modèles
        def c_templates() -> None:
            from core.plan import validate_plan
            from templates.library import TEMPLATES, build_template_plan
            assert len(TEMPLATES) == 10, f"{len(TEMPLATES)} modèles"
            for t in TEMPLATES:
                plan = build_template_plan(t["id"])
                errors, _warnings = validate_plan(plan)
                assert not errors, f"{t['id']} : {errors[:2]}"
            emit("         10 modèles construits et validés sans erreur")
        check("Bibliothèque de modèles", c_templates)

        # 5. Serveur, sauvegarde, restauration, suppression
        def c_backup_flow() -> None:
            from backups.manager import create_backup, delete_backup, export_backup_file, import_backup_file, restore_backup
            from templates.library import build_template_plan
            sid = ctx.create_server(build_template_plan("support"), template="support", source="template")
            srv = ctx.get_server(sid)
            assert srv and srv["stats"]["channels"] > 10
            row = create_backup(ctx, sid, name="Autotest — sauvegarde", notes="autotest")
            export_backup_file(row, os.path.join(tmp, "export_test.json"))
            imp = import_backup_file(ctx, os.path.join(tmp, "export_test.json"))
            new_id = restore_backup(ctx, imp["id"], mode="new")
            restored = ctx.get_server(new_id)
            assert restored and restored["stats"]["channels"] == srv["stats"]["channels"]
            delete_backup(ctx, imp["id"])
            ctx.delete_server(sid)
            ctx.delete_server(new_id)
            emit("         création, sauvegarde, export, import, restauration : OK")
        check("Flux sauvegarde / restauration", c_backup_flow)

        # 6. Générateur d'images local
        def c_images() -> None:
            from generators.images import generate_local_image
            res = generate_local_image(kind="icon", title="NX Test", subtitle="Autotest", style="minimaliste", emblem="hex")
            assert res["png_bytes"][:8] == b"\x89PNG\r\n\x1a\n" and len(res["png_bytes"]) > 2000, "PNG invalide"
            assert res["width"] == 1024 and res["height"] == 1024
            emit(f"         image locale {res['width']}×{res['height']} ({len(res['png_bytes']) // 1024} Ko)")
        check("Générateur d'images local (Pillow)", c_images)

        def c_perm() -> None:
            from core.permissions import detect_conflicts, apply_conflict_fix, effective_permissions
            from core.plan import new_plan, new_role
            plan = new_plan("Test conflits")
            role = new_role(plan, "Risque")
            role["permissions"] = {"administrator": True}
            plan["roles"].append(role)
            conflicts = detect_conflicts(plan)
            assert any(c["code"] == "role_admin" for c in conflicts), "conflit admin non détecté"
            c0 = next(c for c in conflicts if c.get("fix"))
            assert apply_conflict_fix(plan, c0) is True
            emit("         détection et correction de conflit : OK")
        check("Gestionnaire de permissions (conflits)", c_perm)

        def c_exporters() -> None:
            from generators.content import content_to_messages
            msgs = content_to_messages({"kind": "rules", "title": "Règlement", "body": "1. Respectez les autres.\n2. Pas de spam.", "embed": True, "color": "#5865F2"}, "Serveur Test")
            assert msgs and msgs[0]["embeds"] and msgs[0]["embeds"][0]["title"] == "Règlement"
        check("Générateurs de contenu (embeds)", c_exporters)

        # 9 bis. Hébergement VPS : module SSH, bundle du bot autonome, script systemd (sans connexion réelle)
        def c_vps() -> None:
            import importlib.util
            import json as _json
            from core import vps
            assert vps.paramiko is not None, "module SSH paramiko absent"
            bot_id = ctx.db.add_bot("Autotest VPS")
            act_sid: int | None = None
            try:
                ctx.db.update_bot(bot_id, application_id="123456789012345678", username="autotest")
                vps.update_bot_meta(ctx.db, bot_id, host="vps")
                bot = ctx.db.get_bot(bot_id)
                assert vps.bot_host_mode(bot) == "vps"
                cfg = vps.VpsConfig(host="192.0.2.10", user="root", auth="password", password="test")
                assert vps.is_configured(cfg) and not vps.is_configured(vps.VpsConfig())
                bundle = vps.build_bundle(ctx, bot, token="x" * 59)
                for name in ("run_bot.py", "config.json", "nx_discord/runtime.py", "nx_discord/rest.py", "core/plan.py",
                             "core/permissions.py", "core/utils.py", "generators/content.py"):
                    assert bundle.get(name), f"fichier absent du bundle VPS : {name}"
                rc = _json.loads(bundle["config.json"].decode("utf-8"))
                assert rc["token"] == "x" * 59 and rc["bot_id"] == bot_id
                script = vps.install_script(bot_id, "/tmp/nx-test")
                assert f"BOT_ID={bot_id}" in script and 'SVC="nxdisbuild-bot-${BOT_ID}.service"' in script
                assert "systemctl restart" in script and "chmod 600" in script
                app_dir = os.path.join(tmp, "vps_bot")
                for rel, data in bundle.items():
                    dst = os.path.join(app_dir, *rel.split("/"))
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with open(dst, "wb") as fh:
                        fh.write(data)
                spec = importlib.util.spec_from_file_location("nx_remote_runner_selftest", os.path.join(app_dir, "run_bot.py"))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                store = mod.RemoteStore(rc, state_path=os.path.join(app_dir, "state.db"))
                tid = store.add_ticket(1, "999", "555", "support", "support", "Support", "42", "Test")
                assert store.find_open_ticket_by_channel("555")["id"] == tid
                store.update_ticket(tid, status="closed", closed_at="2026-01-01 00:00:00")
                assert store.find_open_ticket_by_channel("555") is None
                store.close()
                assert callable(getattr(mod, "write_status", None)) and callable(getattr(mod, "status_payload", None))
                st_discord = vps._parse_status(
                    "NX_STATE=active\nNX_NOW=1000\nNX_STATUS_BEGIN\n"
                    "{\"state\": \"running\", \"connection\": \"connected\", \"connected\": true, "
                    "\"user\": \"Bot#1\", \"updated_at\": 998}\nNX_STATUS_END\n"
                )
                assert st_discord["state"] == "running"
                assert st_discord["discord"]["state"] == "connected" and st_discord["discord"]["user"] == "Bot#1"
                code_fp = vps.code_fingerprint()
                assert len(code_fp) == 64, "empreinte du code du bot invalide"
                legacy_meta = {"config_json": _json.dumps({"host": "vps", "vps_installed_at": "2026-01-01"})}
                assert vps.code_update_available(legacy_meta), "mise à jour du code du bot non détectée"
                legacy_meta["config_json"] = _json.dumps({"host": "vps", "vps_installed_at": "2026-01-01", "vps_code_hash": code_fp})
                assert not vps.code_update_available(legacy_meta), "mise à jour du code du bot détectée à tort"
                # Activité VPS : tickets, avertissements et sanctions importés avec leur origine (SSH simulé)
                from templates.library import build_template_plan
                act_sid = ctx.create_server(build_template_plan("support"), template="support", source="test")
                ctx.db.save_guild_config("999", act_sid, {"channels": {}, "roles": {}}, {})
                vps.update_bot_meta(ctx.db, bot_id, host="vps", vps_installed_at="2026-01-01T00:00:00")
                assert vps.hosted_bot_ids(ctx) == [bot_id], "bot hébergé non détecté"
                payload_act = {
                    "tickets": [
                        {"id": 1, "server_id": act_sid, "guild_id": "999", "channel_id": "555", "panel_key": "support",
                         "type": "support", "subject": "Support", "opener_id": "42", "opener_name": "Test",
                         "status": "open", "claimed_by": None, "closed_at": None, "closed_by": None, "notes": None,
                         "created_at": "2026-12-29 10:00:00"},
                        {"id": 2, "server_id": None, "guild_id": "999", "channel_id": "556", "panel_key": "support",
                         "type": "support", "subject": "Via guilde", "opener_id": "43", "opener_name": "Membre",
                         "status": "closed", "claimed_by": "Staff", "closed_at": "2026-12-29 11:00:00",
                         "closed_by": "Staff", "notes": "", "created_at": "2026-12-29 10:30:00"},
                    ],
                    "warnings": [
                        {"id": 7, "server_id": act_sid, "guild_id": "999", "member_id": "42", "member_name": "Test",
                         "moderator": "Auto-modération", "reason": "Mot interdit : test", "source": "automod",
                         "active": 1, "created_at": "2026-12-29 10:05:00", "revoked_at": None},
                    ],
                    "sanctions": [
                        {"id": 9, "server_id": None, "guild_id": "999", "member_id": "42", "member_name": "Test",
                         "type": "mute", "reason": "Mot interdit : test", "duration_minutes": 10,
                         "moderator": "Auto-modération", "source": "automod", "status": "Appliquée",
                         "created_at": "2026-12-29 10:05:00"},
                    ],
                }
                holder = {"out": ""}

                def _activity_out() -> str:
                    return "NX_ACTIVITY_BEGIN\n" + _json.dumps(payload_act, ensure_ascii=False) + "\nNX_ACTIVITY_END\n"

                class _FakeRemote:
                    def __init__(self, _cfg):
                        pass

                    def __enter__(self):
                        return self

                    def __exit__(self, *_exc):
                        return False

                    def run(self, command, *, stdin_bytes=None, timeout=120.0):
                        assert "state.db" in command and b"sqlite3" in (stdin_bytes or b""), "commande d'activité invalide"
                        return vps.ExecResult(0, holder["out"], "")

                holder["out"] = _activity_out()
                orig_remote = vps.RemoteSession
                vps.RemoteSession = _FakeRemote
                try:
                    res_act = vps.sync_activity(ctx, cfg)
                    assert res_act["bots"] == 1 and not res_act["errors"], res_act
                    assert res_act["tickets"]["added"] == 2 and res_act["warnings"]["added"] == 1, res_act
                    assert res_act["sanctions"]["added"] == 1, res_act
                    res_act2 = vps.sync_activity(ctx, cfg, [bot_id])
                    assert res_act2["tickets"] == {"added": 0, "updated": 0}, res_act2
                    tickets_act = {t["remote_id"]: t for t in ctx.db.list_tickets() if t.get("source_bot_id") == bot_id}
                    assert tickets_act[1]["server_id"] == act_sid and tickets_act[2]["server_id"] == act_sid, tickets_act
                    warn_act = next(w for w in ctx.db.list_warnings() if w.get("source_bot_id") == bot_id)
                    assert warn_act["server_id"] == act_sid and warn_act["active"] == 1, warn_act
                    sanc_act = next(s for s in ctx.db.list_sanctions() if s.get("source_bot_id") == bot_id)
                    assert sanc_act["server_id"] == act_sid and sanc_act["duration_minutes"] == 10, sanc_act
                    assert vps.activity_origin_label(ctx, tickets_act[1]) == "VPS · Autotest VPS"
                    assert vps.activity_origin_label(ctx, {"source_bot_id": None}) == "Ce PC"
                    ctx.db.revoke_warning(warn_act["id"])
                    payload_act["tickets"][0]["status"] = "closed"
                    payload_act["tickets"][0]["closed_by"] = "Staff"
                    holder["out"] = _activity_out()
                    res_act3 = vps.sync_activity(ctx, cfg, [bot_id])
                    assert res_act3["tickets"] == {"added": 0, "updated": 1}, res_act3
                    assert ctx.db.get_ticket(tickets_act[1]["id"])["status"] == "closed"
                    warn_after = next(w for w in ctx.db.list_warnings() if w["id"] == warn_act["id"])
                    assert not warn_after["active"], "révocation locale perdue après synchronisation"
                    holder["out"] = "NX_ACTIVITY_BEGIN\n{invalide\nNX_ACTIVITY_END\n"
                    res_act4 = vps.sync_activity(ctx, cfg, [bot_id])
                    assert res_act4["bots"] == 0 and bot_id in res_act4["errors"], res_act4
                finally:
                    vps.RemoteSession = orig_remote
                emit(f"         paramiko {vps.paramiko.__version__}, bundle {len(bundle)} fichiers, bot autonome chargé hors ligne")
                emit("         état Discord du bot VPS : connected (Bot#1) lu depuis status.json")
                emit("         empreinte du code du bot et détection des mises à jour : OK")
                emit("         activité VPS : tickets, avertissements et sanctions importés avec origine (VPS · bot / Ce PC)")
                live_host = (os.environ.get("NXDISBUILD_SELFTEST_VPS_HOST") or "").strip()
                if live_host:
                    # Vérification réelle facultative : l'exécutable interroge un VPS par SSH et importe son activité.
                    live_cfg = vps.VpsConfig(
                        host=live_host, port=int(os.environ.get("NXDISBUILD_SELFTEST_VPS_PORT") or 22),
                        user=(os.environ.get("NXDISBUILD_SELFTEST_VPS_USER") or "root").strip(),
                        auth="password", password=os.environ.get("NXDISBUILD_SELFTEST_VPS_PASSWORD") or "")
                    live_ids = [int(x) for x in (os.environ.get("NXDISBUILD_SELFTEST_VPS_BOTS") or "").replace(" ", ",").split(",")
                                if x.strip()]
                    assert live_ids, "NXDISBUILD_SELFTEST_VPS_BOTS manquant"
                    live = vps.sync_activity(ctx, live_cfg, live_ids)
                    assert live["bots"] == len(live_ids) and not live["errors"], live
                    emit(f"         VPS réel {live_host} : {live['bots']} bot(s), tickets {live['tickets']}, "
                         f"avertissements {live['warnings']}, sanctions {live['sanctions']}")
                    # État réel de connexion Discord (service systemd + status.json du bot), lu par l'exécutable.
                    live_status = vps.status_many(live_cfg, live_ids)
                    expect = (os.environ.get("NXDISBUILD_SELFTEST_VPS_EXPECT_DISCORD") or "").strip().lower()
                    for lid in live_ids:
                        st_live = live_status.get(lid) or {}
                        assert st_live.get("state") in ("running", "starting", "stopped", "error"), st_live
                        disc_live = st_live.get("discord") if isinstance(st_live.get("discord"), dict) else {}
                        assert disc_live.get("state") in vps._DISCORD_CONNECTIONS, disc_live
                        if expect:
                            assert disc_live.get("state") == expect, disc_live
                        emit(f"         VPS réel {live_host}, bot {lid} : service {st_live.get('state')}, "
                             f"Discord {disc_live.get('state')} — {disc_live.get('message')}")
            finally:
                try:
                    ctx.db.delete_bot(bot_id)
                except Exception:
                    pass
                try:
                    if act_sid is not None:
                        ctx.delete_server(act_sid)
                except Exception:
                    pass
        check("Hébergement VPS (SSH, bundle du bot autonome, service systemd)", c_vps)

        # 10. Fenêtre principale et 12 pages (imports dynamiques : pages et modèles)
        def c_pages() -> None:
            from PySide6.QtWidgets import QApplication
            from ui.main_window import MainWindow, PAGE_MODULES
            from ui.theme import apply_theme
            app = QApplication.instance() or QApplication([])
            apply_theme(app)
            win = MainWindow(ctx)
            try:
                for pid in PAGE_MODULES:
                    win.navigate(pid)
                    app.processEvents()
                    assert pid in win.pages, f"page non chargée : {pid}"
                # Bouton « Corriger » de la page Permissions : clic réel sur un conflit (rôle administrateur).
                from PySide6.QtWidgets import QPushButton
                from core.permissions import detect_conflicts
                from core.plan import new_plan, new_role
                plan = new_plan("Test corriger")
                role = new_role(plan, "Chef")
                role["permissions"] = {"administrator": True}
                plan["roles"].append(role)
                sid = ctx.create_server(plan, template=None, source="test")
                ctx.set_active_server(sid)
                win.navigate("permissions")
                app.processEvents()
                pp = win.pages["permissions"]
                fix_btn = next((b for b in pp.findChildren(QPushButton) if b.text().strip() == "Corriger"), None)
                assert fix_btn is not None, "bouton Corriger absent"
                fix_btn.click()
                app.processEvents()
                chef = next(r for r in pp.plan["roles"] if r["key"] == role["key"])
                assert not (chef.get("permissions") or {}).get("administrator"), "conflit non corrigé par le bouton Corriger"
                assert not any(c["code"] == "role_admin" for c in detect_conflicts(pp.plan)), "conflit role_admin restant"
                ctx.delete_server(sid)
                app.processEvents()
            finally:
                win.close()
                win.deleteLater()
                app.processEvents()
            emit(f"         {len(PAGE_MODULES)} pages chargées dans la fenêtre principale")
        check("Pages de l'interface (fenêtre principale)", c_pages)

        try:
            ctx.close()
        except Exception:
            pass

    failed = [r for r in results if not r[1]]
    emit("")
    if failed:
        emit(f"AUTOTEST EN ÉCHEC : {len(failed)}/{len(results)} vérification(s) en échec.")
    else:
        emit(f"AUTOTEST RÉUSSI : {len(results)}/{len(results)} vérifications.")
    _flush_report()
    shutil.rmtree(tmp, ignore_errors=True)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if "--self-test" in argv:
        return run_self_test()
    if "--version" in argv:
        from core import paths
        print(f"{paths.APP_NAME} {paths.APP_VERSION}")
        return 0

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NXStudio.NXDisBuild.1")  # type: ignore[attr-defined]
        except Exception:
            pass

    from core import paths
    from core.context import AppContext

    ctx = AppContext()

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName(paths.APP_NAME)
    app.setOrganizationName(paths.APP_PUBLISHER)
    app.setApplicationVersion(paths.APP_VERSION)

    from ui.icons import logo_icon
    from ui.theme import apply_theme
    app.setWindowIcon(logo_icon())
    apply_theme(app)

    from ui.main_window import MainWindow
    window = MainWindow(ctx)
    window.show()

    shown = {"crash": False}

    def _excepthook(exc_type, exc_value, exc_tb):  # type: ignore[no-untyped-def]
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            ctx.logger.error("Erreur non gérée :\n%s", text[-3000:])
        except Exception:
            pass
        if not shown["crash"]:
            shown["crash"] = True
            try:
                box = QMessageBox(window)
                box.setIcon(QMessageBox.Icon.Critical)
                box.setWindowTitle("NX-DisBuild — erreur inattendue")
                box.setText("Une erreur inattendue s'est produite.")
                box.setInformativeText(f"{exc_type.__name__} : {exc_value}\n\nLe détail technique a été enregistré dans le dossier logs. L'application peut continuer.")
                box.exec()
            except Exception:
                pass
            shown["crash"] = False

    sys.excepthook = _excepthook
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
