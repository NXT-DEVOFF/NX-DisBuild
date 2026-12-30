"""Tests hors ligne de l'hébergement VPS (sans vrai VPS ni coffre Windows réel).

Couvre : configuration/bundle du bot autonome, script d'installation, bot autonome hors ligne
(magasin SQLite + configuration lisible par le moteur runtime), et le transport SSH complet
(paramiko) contre un faux serveur SSH local qui simule un VPS Linux (systemd).
"""
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="nx_vps_test_")
os.environ["NXDISBUILD_DATA_DIR"] = TMP


class FakeVault:
    """Coffre en mémoire : les tests ne touchent jamais au Gestionnaire d'identification Windows."""

    def __init__(self):
        self.data: dict[str, str] = {}
        self.available = True
        self.backend_label = "Coffre de test"

    def set_secret(self, name, value):
        self.data[name] = str(value).strip()

    def get_secret(self, name):
        return self.data.get(name)

    def delete_secret(self, name):
        self.data.pop(name, None)

    def has_secret(self, name):
        return name in self.data


class MockVps:
    """Faux serveur SSH paramiko simulant un VPS Linux (root, systemd, journal)."""

    def __init__(self):
        import paramiko
        self.paramiko = paramiko
        self.host_key = paramiko.RSAKey.generate(2048)
        self.password = "secret-vps"
        self.commands: list[str] = []
        self.files: dict[str, str] = {}
        self.scripts: list[str] = []
        self.state = "not_installed"
        self.tmp_removed = False
        self.install_ok = True
        self.privileged = True
        self.has_systemd = True
        self.has_python = True
        self.os_name = "Mock Linux 1.0"
        self.log_lines = ["ligne de journal 1", "ligne de journal 2"]
        # Contenu simulé de status.json écrit par le bot sur le VPS (None = absent).
        self.status_payload: dict | None = None
        self.status_age = 2
        # Bases state.db locales simulant celles des bots sur le VPS : bot_id → chemin du fichier SQLite.
        self.activity_dbs: dict[int, str] = {}
        self.activity_broken = False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def close(self):
        self._stop.set()
        try:
            self.sock.close()
        except Exception:
            pass
        self._thread.join(timeout=3)

    # ------------------------------------------------------------------ serveur
    def _serve(self):
        pk = self.paramiko
        while not self._stop.is_set():
            try:
                conn, _addr = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._handle_conn(conn)
            except Exception:
                pass
            finally:
                try:
                    conn.close()
                except Exception:
                    pass

    def _handle_conn(self, conn):
        pk = self.paramiko
        server = self

        class Iface(pk.ServerInterface):
            def __init__(self):
                self.pending: dict[int, str] = {}

            def get_allowed_auths(self, username):
                return "password"

            def check_auth_password(self, username, password):
                if username == "root" and password == server.password:
                    return pk.AUTH_SUCCESSFUL
                return pk.AUTH_FAILED

            def check_channel_request(self, kind, chanid):
                if kind == "session":
                    return pk.OPEN_SUCCEEDED
                return pk.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

            def check_channel_exec_request(self, channel, command):
                self.pending[channel.get_id()] = command.decode("utf-8", "replace")
                return True

        iface = Iface()
        transport = pk.Transport(conn)
        transport.add_server_key(self.host_key)
        try:
            transport.start_server(server=iface)
        except Exception:
            return
        while not self._stop.is_set() and transport.is_active():
            chan = transport.accept(0.2)
            if chan is None:
                continue
            # La demande exec peut arriver juste après l'ouverture du canal : on l'attend.
            deadline = time.time() + 5.0
            cmd = iface.pending.get(chan.get_id())
            while cmd is None and time.time() < deadline:
                time.sleep(0.01)
                cmd = iface.pending.get(chan.get_id())
            if cmd is None:
                try:
                    chan.close()
                except Exception:
                    pass
                continue
            try:
                self._exec(chan, cmd)
            except Exception:
                pass
            finally:
                iface.pending.pop(chan.get_id(), None)
                try:
                    chan.close()
                except Exception:
                    pass
        try:
            transport.close()
        except Exception:
            pass

    def _read_all(self, chan):
        data = b""
        try:
            chan.settimeout(5.0)
        except Exception:
            pass
        while True:
            try:
                chunk = chan.recv(65536)
            except Exception:
                break
            if not chunk:
                break
            data += chunk
        return data

    def _exec(self, chan, cmd):
        stdin = self._read_all(chan)
        code, out = self._dispatch(cmd, stdin)
        self.commands.append(cmd)
        if out:
            chan.sendall(out.encode("utf-8"))
        chan.send_exit_status(code)
        time.sleep(0.05)

    def _dispatch(self, cmd, stdin):
        text = stdin.decode("utf-8", "replace")
        if "NX_ACTIVITY_BEGIN" in cmd:
            if self.activity_broken:
                return 0, "NX_ACTIVITY_BEGIN\n{invalide\nNX_ACTIVITY_END\n"
            import re
            found = re.search(r"/bots/(\d+)/state\.db", cmd)
            bid = int(found.group(1)) if found else 0
            db_path = self.activity_dbs.get(bid) or os.path.join(TMP, f"absent_{bid}.db")
            # Exécute réellement le script Python envoyé par le client sur la base SQLite simulée du VPS.
            proc = subprocess.run([sys.executable, "-", db_path], input=stdin, capture_output=True)
            if proc.returncode != 0:
                return 1, "NX_ACTIVITY_BEGIN\nNX_ACTIVITY_END\n"
            return 0, ("NX_ACTIVITY_BEGIN\n" + proc.stdout.decode("utf-8", "replace").strip()
                       + "\nNX_ACTIVITY_END\n")
        if cmd.startswith("mktemp -d"):
            return 0, "/tmp/nxdisbuild.Mock1\n"
        if "&& cat > " in cmd:
            path = cmd.rsplit("&& cat > ", 1)[1].strip()
            if path.startswith("'") and path.endswith("'"):
                path = path[1:-1].replace("'\"'\"'", "'")
            self.files[path] = text
            return 0, ""
        if cmd == "sh -s":
            self.scripts.append(text)
            if not self.install_ok:
                return 1, ("NX_STEP:Installation de la bibliothèque discord.py…\n"
                           "NX_ERR:ERROR: Could not find a version that satisfies the requirement discord.py (test)\n"
                           "NX_ERR:Installation de la bibliothèque discord.py impossible (test).\n")
            self.state = "active"
            return 0, ("NX_STEP:Python 3.12 détecté.\n"
                       "NX_STEP:Installation des fichiers du bot…\n"
                       "NX_STEP:Configuration du service systemd…\n"
                       "NX_STATE=active\nNX_INSTALL_OK\n")
        if cmd.startswith("rm -rf ") and "nxdisbuild" in cmd:
            self.tmp_removed = True
            return 0, ""
        if "NX_PING=" in cmd:
            lines = ["NX_PING=root", f"NX_OS={self.os_name}", "NX_UID=0" if self.privileged else "NX_UID=1000",
                     "NX_PRIV=yes" if self.privileged else "NX_PRIV=no",
                     "NX_PY=Python 3.12.3" if self.has_python else "NX_PY=none",
                     "NX_SYSTEMD=yes" if self.has_systemd else "NX_SYSTEMD=no",
                     "NX_DISK=41943040", "NX_MEM=2097152", "NX_DONE=1"]
            return 0, "\n".join(lines) + "\n"
        if "systemctl disable --now" in cmd:
            self.state = "not_installed"
            return 0, "NX_UNINSTALL_OK\nNX_STATE=not_installed\n"
        if 'systemctl start "$SVC"' in cmd:
            if self.state == "not_installed":
                return 2, "NX_ERR:Le bot n'est pas installé sur ce VPS. Cliquez d'abord sur « Installer sur le VPS »."
            self.state = "active"
            return 0, self._status_text("active")
        if 'systemctl stop "$SVC"' in cmd:
            if self.state == "not_installed":
                return 2, "NX_ERR:Le bot n'est pas installé sur ce VPS. Cliquez d'abord sur « Installer sur le VPS »."
            self.state = "inactive"
            return 0, self._status_text("inactive")
        if "journalctl -u \"$SVC\"" in cmd and "NX_ENABLED=" not in cmd:
            if self.state == "not_installed":
                return 2, "NX_ERR:Le bot n'est pas installé sur ce VPS.\n"
            return 0, "\n".join(self.log_lines) + "\n"
        if "NX_ENABLED=" in cmd:
            if self.state == "not_installed" or "nxdisbuild-bot-1.service" not in cmd:
                return 0, "NX_STATE=not_installed\n"
            return 0, self._status_text(self.state)
        return 0, ""

    def _status_text(self, state):
        out = f"NX_STATE={state}\n"
        if state == "not_installed":
            return out
        out += "NX_ENABLED=enabled\nNX_SINCE=Mon 2026-12-29 10:00:00 UTC\n"
        if self.status_payload is not None:
            payload = dict(self.status_payload)
            payload["updated_at"] = time.time() - float(self.status_age)
            out += (f"NX_NOW={int(time.time())}\nNX_STATUS_BEGIN\n"
                    f"{json.dumps(payload, ensure_ascii=False)}\nNX_STATUS_END\n")
        return out


def _check(cond, msg=""):
    if not cond:
        raise AssertionError(msg or "échec")


def main() -> int:
    from core.context import AppContext
    from core import vps

    ctx = AppContext(TMP)
    ctx.vault = FakeVault()
    try:
        from templates.library import build_template_plan
        sid = ctx.create_server(build_template_plan("support"), template="support", source="test")
        ts_rows = ctx.db.list_ticket_systems(sid)
        _check(ts_rows, "aucun système de tickets dans le modèle support")
        tkey = ts_rows[0]["key"]
        ctx.apply_deploy_report(sid, {
            "guild_id": "111", "guild_name": "Serveur test",
            "channels_map": {"regles": "222", "tickets": "333"}, "roles_map": {"staff": "444"},
            "messages": [{"channel_id": "333", "channel_key": "tickets", "message_id": "900001", "content_hash": "h", "ticket_key": tkey}],
        })
        bot_id = ctx.db.add_bot("Bot VPS test", None)
        token_ref = f"bot_token_{bot_id}"
        ctx.vault.set_secret(token_ref, "x" * 59)
        ctx.db.update_bot(bot_id, token_ref=token_ref, application_id="123456789012345678", username="botvps")
        bot = ctx.db.get_bot(bot_id)
        _check(vps.bot_host_mode(bot) == "local")
        print("[1] mode d'hébergement : OK")

        # --- Configuration (paramètres non secrets + coffre simulé)
        cfg0 = vps.VpsConfig(host="127.0.0.1", port=2222, user="root", auth="password", password="secret-vps")
        vps.save_config(ctx, cfg0)
        loaded = vps.load_config(ctx)
        _check(loaded.host == "127.0.0.1" and loaded.port == 2222 and loaded.password == "secret-vps" and vps.is_configured(loaded))
        _check(ctx.db.all_settings().get("vps_password") is None, "mot de passe écrit dans les paramètres !")
        _check("secret-vps" not in json.dumps(ctx.db.all_settings()), "secret présent dans les paramètres !")
        _check(vps.VpsConfig().problems(), "configuration vide acceptée")
        # clé SSH
        key_file = os.path.join(TMP, "id_test")
        with open(key_file, "w") as fh:
            fh.write("fake")
        cfgk = vps.VpsConfig(host="vps.exemple.com", port=22, user="ubuntu", auth="key", key_path=key_file, passphrase="phrase")
        vps.save_config(ctx, cfgk)
        loaded = vps.load_config(ctx)
        _check(loaded.auth == "key" and loaded.key_path == key_file and loaded.passphrase == "phrase" and not loaded.password)
        _check(not ctx.vault.has_secret("vps_password"), "ancien mot de passe conservé en mode clé")
        # retour au mot de passe
        vps.save_config(ctx, cfg0)
        loaded = vps.load_config(ctx)
        _check(loaded.auth == "password" and loaded.password == "secret-vps" and not ctx.vault.has_secret(vps.VPS_PASSPHRASE_SECRET))
        print("[2] configuration VPS (coffre + paramètres) : OK")

        # --- Choix d'hébergement par bot
        vps.update_bot_meta(ctx.db, bot_id, host="vps")
        bot = ctx.db.get_bot(bot_id)
        _check(vps.bot_host_mode(bot) == "vps")
        print("[3] hébergement par bot : OK")

        # --- Bundle + configuration distante
        rc = vps.build_remote_config(ctx, bot)
        _check("111" in rc["guilds"] and rc["guilds"]["111"]["channels"]["channels"]["regles"] == "222", "config de guilde absente du bundle")
        _check(rc["guilds"]["111"]["channels"]["roles"]["staff"] == "444")
        _check(any(t.get("panel_message_id") == "900001" for t in rc["ticket_systems"]), "panneau de tickets absent")
        fp1 = vps.config_fingerprint(rc, token="x" * 59)
        bundle = vps.build_bundle(ctx, bot)
        _check(json.loads(bundle["config.json"])["token"] == "x" * 59)
        for name in ("run_bot.py", "config.json", "nx_discord/__init__.py", "nx_discord/rest.py", "nx_discord/runtime.py",
                     "core/__init__.py", "core/plan.py", "core/permissions.py", "core/utils.py",
                     "generators/__init__.py", "generators/content.py"):
            _check(name in bundle and bundle[name], f"fichier absent du bundle : {name}")
        script = vps.install_script(bot_id, "/tmp/nxdisbuild.Test1")
        _check(f"BOT_ID={bot_id}" in script and 'SVC="nxdisbuild-bot-${BOT_ID}.service"' in script
               and "systemctl restart" in script and "chmod 600" in script, "script d'installation incomplet")
        sh = shutil.which("sh") or shutil.which("bash")
        if sh:
            for label, text in (("installation", script),
                                ("statut", vps._status_script(bot_id)),
                                ("démarrage", vps._simple_action_script(bot_id, "start")),
                                ("arrêt", vps._simple_action_script(bot_id, "stop"))):
                p = subprocess.run([sh, "-n"], input=text.encode("utf-8"), capture_output=True)
                _check(p.returncode == 0, f"syntaxe du script ({label}) invalide : " + p.stderr.decode("utf-8", "replace"))
        # Empreinte du code du bot envoyé sur le VPS (détection des mises à jour du moteur)
        code_fp = vps.code_fingerprint()
        _check(isinstance(code_fp, str) and len(code_fp) == 64, code_fp)
        _check(vps.code_fingerprint() == code_fp, "empreinte du code instable")
        _check(not vps.code_update_available(None))
        _check(not vps.code_update_available({"config_json": "{}"}), "mise à jour proposée pour un bot jamais installé")
        legacy = {"config_json": json.dumps({"host": "vps", "vps_installed_at": "2026-12-29T10:00:00"})}
        _check(vps.code_update_available(legacy), "bot installé sans empreinte du code non signalé")
        same = {"config_json": json.dumps({"host": "vps", "vps_installed_at": "2026-12-29T10:00:00", "vps_code_hash": code_fp})}
        _check(not vps.code_update_available(same), "mise à jour proposée alors que le code est à jour")
        older = {"config_json": json.dumps({"host": "vps", "vps_installed_at": "2026-12-29T10:00:00", "vps_code_hash": "0" * 64})}
        _check(vps.code_update_available(older), "code plus ancien non signalé")
        from pathlib import Path
        orig_source_files = vps.source_files
        copies: dict[str, Path] = {}
        for name, src_path in orig_source_files().items():
            dst = Path(TMP) / "code_fp" / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src_path, dst)
            copies[name] = dst
        try:
            vps.source_files = lambda: dict(copies)
            _check(vps.code_fingerprint() == code_fp, "l'empreinte du code dépend du chemin des fichiers")
            with open(copies["run_bot.py"], "ab") as fh:
                fh.write(b"\n# modification de test\n")
            _check(vps.code_fingerprint() != code_fp, "l'empreinte du code ne change pas quand un fichier change")
        finally:
            vps.source_files = orig_source_files
        print(f"[4] bundle ({len(bundle)} fichiers), script d'installation et empreinte du code : OK")

        # --- Bot autonome hors ligne : magasin local + configuration lue par le moteur runtime
        app_dir = os.path.join(TMP, "bot_app")
        for rel, data in bundle.items():
            dst = os.path.join(app_dir, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as fh:
                fh.write(data)
        spec = importlib.util.spec_from_file_location("nx_remote_runner_test", os.path.join(app_dir, "run_bot.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        store = mod.RemoteStore(json.loads(bundle["config.json"]), state_path=os.path.join(app_dir, "state.db"))
        from core.engine import engine_module
        rt = engine_module("runtime")
        client = rt.RuntimeClient.__new__(rt.RuntimeClient)
        client.db = store
        client._cfg_cache = {}
        gcfg = client._guild_config("111")
        _check(gcfg and gcfg["_channels"]["regles"] == "222" and gcfg["_roles"]["staff"] == "444", "config de guilde illisible par le moteur")
        _check(gcfg.get("welcome") is not None and gcfg.get("moderation") is not None)
        row = store.find_ticket_system_by_panel("900001")
        _check(row and row["key"] and json.loads(row["config_json"]), "système de tickets introuvable par panneau")
        _check(store.find_ticket_system_by_panel("nope") is None)
        _check(len(store.list_ticket_systems_by_guild("111")) >= 1)
        _check(len(store.list_ticket_systems(sid)) >= 1)
        tid = store.add_ticket(sid, "111", "555", row["key"], "support", "Support", "42", "Membre")
        _check(store.find_open_ticket_for_user("111", "42")["id"] == tid)
        store.update_ticket(tid, claimed_by="Staff#1")
        _check(store.find_open_ticket_by_channel("555")["claimed_by"] == "Staff#1")
        store.update_ticket(tid, status="closed", closed_at="2026-12-29 10:00:00")
        _check(store.find_open_ticket_by_channel("555") is None)
        _check(store.add_warning(sid, "111", "42", "Membre", "Auto-modération", "Mot interdit : test", source="automod") > 0)
        _check(store.add_sanction(sid, "111", "42", "Membre", "warn", "Mot interdit : test", 0, "Auto-modération", source="automod") > 0)
        _check(store.add_operation("bot", "Test", "cible", "success", {"a": 1}) > 0)
        store.close()
        # État écrit par le bot sur le VPS : status.json (sans jeton)
        class _FakeHost:
            state = "running"
            state_message = "Connecté en tant que botvps#1234"
            connection = "connected"
            connected = True
            discord_user = "botvps#1234"
        payload = mod.status_payload(_FakeHost(), bot_id, "Bot VPS test")
        _check(payload["connection"] == "connected" and payload["connected"] is True
               and payload["user"] == "botvps#1234" and payload["updated_at"] > 0, payload)
        _check("x" * 59 not in json.dumps(payload), "jeton présent dans status.json")
        status_file = os.path.join(app_dir, "status.json")
        mod.write_status(payload, status_file)
        with open(status_file, encoding="utf-8") as fh:
            written = json.load(fh)
        _check(written["state"] == "running" and written["user"] == "botvps#1234", written)
        # Transitions de connexion Discord du moteur (on_ready / on_disconnect / on_resumed)
        import asyncio
        import types
        fake = types.SimpleNamespace(host=rt.BotHost(999, "Bot test", "x", None), _ready_logged=True,
                                     user="Bot#1234", latency=0.04)
        _check(fake.host.connection == "disconnected" and not fake.host.connected, fake.host.__dict__)
        asyncio.run(rt.RuntimeClient.on_ready(fake))
        _check(fake.host.connection == "connected" and fake.host.connected and fake.host.discord_user == "Bot#1234"
               and fake.host.state == "running", fake.host.__dict__)
        asyncio.run(rt.RuntimeClient.on_disconnect(fake))
        _check(fake.host.connection == "reconnecting" and not fake.host.connected and fake.host.state == "reconnecting"
               and fake.host.discord_user == "Bot#1234", fake.host.__dict__)
        asyncio.run(rt.RuntimeClient.on_resumed(fake))
        _check(fake.host.connection == "connected" and fake.host.state == "running", fake.host.__dict__)
        fake.host._closing = True
        asyncio.run(rt.RuntimeClient.on_disconnect(fake))
        _check(fake.host.connection == "connected", "déconnexion pendant l'arrêt ignorée")
        fake.host._closing = False
        fake.host._set_connection("error")
        _check(fake.host.connection == "error" and not fake.host.connected and fake.host.discord_user == "",
               fake.host.__dict__)
        fake.host._set_connection("reconnecting")
        fake.host._set_connection("disconnected")
        _check(fake.host.discord_user == "", fake.host.__dict__)
        _check(vps.current_fingerprint(ctx, bot) == fp1)
        ctx.vault.set_secret(token_ref, "y" * 59)
        _check(vps.current_fingerprint(ctx, bot) != fp1, "l'empreinte ne change pas avec le jeton")
        ctx.vault.set_secret(token_ref, "x" * 59)
        _check(vps.current_fingerprint(ctx, bot) == fp1)
        gc = ctx.db.get_guild_config("111")
        ctx.db.save_guild_config("111", sid, {"channels": {"regles": "2222"}, "roles": {"staff": "444"}}, json.loads(gc["config_json"]))
        _check(vps.current_fingerprint(ctx, bot) != fp1, "l'empreinte ne change pas avec la configuration")
        print("[5] bot autonome hors ligne (magasin + moteur) : OK")

        # --- Analyse des états (service systemd + état réel de connexion Discord)
        _check(vps._parse_status("NX_STATE=active\nNX_ENABLED=enabled\n")["state"] == "running")
        _check(vps._parse_status("NX_STATE=failed\n")["state"] == "error")
        _check(vps._parse_status("NX_STATE=activating\n")["state"] == "starting")
        _check(vps._parse_status("NX_STATE=inactive\n")["state"] == "stopped")
        _check(vps._parse_status("NX_STATE=not_installed\n")["state"] == "not_installed")
        _check(vps._parse_status("NX_PRIV=no\n")["state"] == "unknown")

        def _status_out(state, payload=None, now=1000):
            out = f"NX_STATE={state}\nNX_ENABLED=enabled\n"
            if payload is not None:
                out += f"NX_NOW={now}\nNX_STATUS_BEGIN\n{json.dumps(payload)}\nNX_STATUS_END\n"
            return out

        connected_payload = {"state": "running", "message": "Connecté en tant que bot#1", "connection": "connected",
                             "connected": True, "user": "bot#1", "updated_at": 995}
        st = vps._parse_status(_status_out("active"))
        _check(st["state"] == "running" and st["discord"]["state"] == "unknown"
               and "mettez à jour" in st["discord"]["message"], st)
        st = vps._parse_status(_status_out("active", connected_payload))
        _check(st["discord"]["state"] == "connected" and st["discord"]["connected"] is True
               and st["discord"]["user"] == "bot#1" and "bot#1" in st["discord"]["message"], st)
        st = vps._parse_status(_status_out("active", {**connected_payload, "connection": "reconnecting", "connected": False}))
        _check(st["discord"]["state"] == "reconnecting" and st["discord"]["connected"] is False, st)
        st = vps._parse_status(_status_out("active", {**connected_payload, "connection": "connecting", "connected": False}))
        _check(st["discord"]["state"] == "connecting" and st["discord"]["connected"] is False, st)
        st = vps._parse_status(_status_out("active", connected_payload, now=2000))
        _check(st["state"] == "running" and st["discord"]["state"] == "unknown" and st["discord"]["stale"] is True, st)
        st = vps._parse_status(_status_out("active", {**connected_payload, "connection": "error", "connected": False,
                                                     "message": "Jeton de bot invalide."}))
        _check(st["discord"]["state"] == "error" and "invalide" in st["discord"]["message"], st)
        st = vps._parse_status(_status_out("inactive", {**connected_payload, "connection": "error", "connected": False,
                                                        "message": "Jeton de bot invalide."}))
        _check(st["state"] == "stopped" and st["discord"]["state"] == "error"
               and "invalide" in st["discord"]["message"], st)
        st = vps._parse_status(_status_out("inactive", connected_payload))
        _check(st["state"] == "stopped" and st["discord"]["state"] == "disconnected", st)
        st = vps._parse_status(_status_out("failed", connected_payload))
        _check(st["state"] == "error" and st["discord"]["state"] == "error", st)
        st = vps._parse_status(_status_out("activating", connected_payload))
        _check(st["state"] == "starting" and st["discord"]["state"] == "connecting", st)
        # Ancien status.json d'arrêt ou d'erreur encore frais alors que le service vient de redémarrer → connexion en cours
        old_stop = {"state": "stopped", "connection": "disconnected", "connected": False, "updated_at": 995}
        st = vps._parse_status(_status_out("active", old_stop))
        _check(st["state"] == "running" and st["discord"]["state"] == "connecting", st)
        old_error = {"state": "error", "connection": "error", "connected": False,
                     "message": "Jeton de bot invalide.", "updated_at": 995}
        st = vps._parse_status(_status_out("active", old_error))
        _check(st["discord"]["state"] == "connecting", st)
        st = vps._parse_status("NX_STATE=active\nNX_NOW=1000\nNX_STATUS_BEGIN\n{invalide\nNX_STATUS_END\n")
        _check(st["discord"]["state"] == "unknown" and "illisible" in st["discord"]["message"], st)
        st = vps._parse_status("NX_STATE=active\nNX_NOW=1000\nNX_STATUS_BEGIN\n\nNX_STATUS_END\n")
        _check(st["discord"]["state"] == "unknown" and "illisible" in st["discord"]["message"], st)

        # --- Transport SSH complet contre le faux VPS
        server = MockVps()
        try:
            bad = vps.VpsConfig(host="127.0.0.1", port=server.port, user="root", auth="password", password="mauvais")
            try:
                vps.test_connection(bad)
                raise AssertionError("mot de passe invalide accepté")
            except vps.VpsError as exc:
                _check("Authentification refusée" in str(exc), str(exc))
            cfg = vps.VpsConfig(host="127.0.0.1", port=server.port, user="root", auth="password", password="secret-vps")
            info = vps.test_connection(cfg)
            _check(info["systemd"] and info["privileged"] and info["warnings"] == [], info)
            _check("Connexion réussie" in info["summary"] and "Mock Linux 1.0" in info["summary"], info["summary"])
            # VPS sans systemd / sans droits → avertissements
            server.has_systemd = False
            server.privileged = False
            info2 = vps.test_connection(cfg)
            _check(len(info2["warnings"]) >= 2 and any("systemd" in w for w in info2["warnings"])
                   and any("root" in w for w in info2["warnings"]), info2["warnings"])
            _check(info2["ok"] is False)
            server.has_systemd = True
            server.privileged = True
            _check(vps.bot_status(cfg, bot_id)["state"] == "not_installed")
            # Installation complète
            prog: list[str] = []
            res = vps.install_bot(ctx, bot_id, cfg, progress=prog.append)
            _check(res["state"] == "running" and res["config_hash"] == vps.current_fingerprint(ctx, bot)
                   and res["code_hash"] == code_fp, res)
            _check(prog and any("Python" in m for m in prog), prog)
            _check(server.scripts and "systemctl restart" in server.scripts[0])
            uploaded = server.files.get("/tmp/nxdisbuild.Mock1/config.json")
            _check(uploaded and json.loads(uploaded)["token"] == "x" * 59, "config.json non envoyé ou jeton absent")
            _check(any(k.endswith("/nx_discord/runtime.py") for k in server.files), "runtime.py non envoyé")
            _check(server.tmp_removed, "dossier temporaire non supprimé")
            print(f"[6] installation SSH simulée ({len(server.files)} fichiers envoyés, {len(prog)} étapes) : OK")

            # Mise à jour groupée sur le VPS (worker) : un bot en échec ne bloque pas les autres
            from ui.workers import vps_update_all_task
            prog2: list[str] = []
            upd = vps_update_all_task(ctx, [999, bot_id], cfg, progress=prog2.append)
            _check(bot_id in upd["results"] and upd["results"][bot_id]["state"] == "running"
                   and upd["results"][bot_id]["code_hash"] == code_fp, upd)
            _check(999 in upd["errors"] and "introuvable" in upd["errors"][999], upd)
            _check(any("Mise à jour 2/2" in m for m in prog2), prog2)
            cancelled = vps_update_all_task(ctx, [bot_id], cfg, is_cancelled=lambda: True)
            _check(not cancelled["results"] and "annulée" in cancelled["errors"].get(bot_id, ""), cancelled)
            print("[6 bis] mise à jour groupée des bots sur le VPS (worker) : OK")

            # --- Synchronisation de l'activité (tickets, avertissements, sanctions) lue dans le state.db du VPS
            local_state = os.path.join(app_dir, "state.db")
            server.activity_dbs[bot_id] = local_state
            _check(vps.hosted_bot_ids(ctx) == [], "bot jamais installé inclus dans la synchronisation")
            # Métadonnées écrites par la page Bots Discord après une installation réussie
            vps.update_bot_meta(ctx.db, bot_id, vps_installed_at="2026-12-29T10:00:00", vps_code_hash=code_fp)
            _check(vps.hosted_bot_ids(ctx) == [bot_id], "bot hébergé non détecté")
            res_sync = vps.sync_activity(ctx, cfg)
            _check(res_sync["bots"] == 1 and not res_sync["errors"], res_sync)
            _check(res_sync["tickets"] == {"added": 1, "updated": 0}, res_sync)
            _check(res_sync["warnings"] == {"added": 1, "updated": 0}
                   and res_sync["sanctions"] == {"added": 1, "updated": 0}, res_sync)
            # Alertes Windows : règles de décision et lignes nouvellement importées (sans Qt)
            from core import alerts as alert_rules
            _check(alert_rules.vps_bot_problem("running", {"state": "connected"}) == "", "bot connecté signalé en problème")
            _check(alert_rules.vps_bot_problem("running", {"state": "disconnected"}) == "discord:disconnected", "déconnexion non détectée")
            _check(alert_rules.vps_bot_problem("running", {"state": "error"}) == "discord:error", "erreur Discord non détectée")
            _check(alert_rules.vps_bot_problem("error", {"state": "error"}) == "service:error", "service en erreur non détecté")
            _check(alert_rules.vps_bot_problem("stopped", {"state": "disconnected"}) == "", "arrêt normal signalé comme panne")
            _check(alert_rules.vps_bot_problem("stopped", {"state": "error"}) == "discord:error", "erreur Discord d'un service arrêté non détectée")
            _check(alert_rules.vps_bot_problem("running", {"state": "unknown"}) == "", "état inconnu signalé comme panne")
            _check(alert_rules.vps_bot_problem("unknown", {}) is None, "VPS injoignable traité comme une panne")
            _check(len(res_sync["new"]["tickets"]) == 1 and res_sync["new"]["tickets"][0]["subject"] == "Support"
                   and res_sync["new"]["tickets"][0]["opener_name"] == "Membre", res_sync["new"])
            _check(len(res_sync["new"]["warnings"]) == 1 and len(res_sync["new"]["sanctions"]) == 1, res_sync["new"])
            sync_alerts = alert_rules.activity_alerts(res_sync, {bot_id: "Bot VPS test"})
            _check([a["title"] for a in sync_alerts] == ["Nouveau ticket", "Nouvel avertissement", "Nouvelle sanction"], sync_alerts)
            _check("« Support » par Membre" in sync_alerts[0]["body"] and "VPS · Bot VPS test" in sync_alerts[0]["body"], sync_alerts[0])
            _check("Membre — Mot interdit : test" in sync_alerts[1]["body"], sync_alerts[1])
            _check("Avertissement : Membre — Mot interdit : test" in sync_alerts[2]["body"], sync_alerts[2])
            _check(alert_rules.vps_bot_alert("Bot VPS test", "running", "", {"state": "disconnected", "message": "Déconnecté de Discord."},
                                             "discord:disconnected")["title"] == "Bot VPS déconnecté")
            _check(alert_rules.vps_bot_alert("Bot VPS test", "error", "Service en erreur", {"state": "error"},
                                             "service:error")["title"] == "Bot VPS en erreur")
            _check(alert_rules.vps_bot_alert("Bot VPS test", "stopped", "", {"state": "disconnected"},
                                             "stopped:unexpected")["title"] == "Bot VPS arrêté")
            tickets = {t["remote_id"]: t for t in ctx.db.list_tickets() if t.get("source_bot_id") == bot_id}
            _check(tickets.get(tid) and tickets[tid]["status"] == "closed"
                   and tickets[tid]["claimed_by"] == "Staff#1", tickets)
            _check(tickets[tid]["server_id"] == sid and tickets[tid]["guild_id"] == "111", tickets[tid])
            warnings = [w for w in ctx.db.list_warnings() if w.get("source_bot_id") == bot_id]
            sanctions = [s for s in ctx.db.list_sanctions() if s.get("source_bot_id") == bot_id]
            _check(len(warnings) == 1 and warnings[0]["active"] == 1 and warnings[0]["server_id"] == sid, warnings)
            _check(len(sanctions) == 1 and sanctions[0]["server_id"] == sid and sanctions[0]["type"] == "warn", sanctions)
            _check(vps.activity_origin_label(ctx, tickets[tid]) == "VPS · Bot VPS test",
                   vps.activity_origin_label(ctx, tickets[tid]))
            local_warn_id = ctx.db.add_warning(sid, "111", "50", "Local", "Moi", "Test local")
            local_warn = next(w for w in ctx.db.list_warnings() if w["id"] == local_warn_id)
            _check(vps.activity_origin_label(ctx, local_warn) == "Ce PC", vps.activity_origin_label(ctx, local_warn))
            # Deuxième passage : aucun doublon
            res_sync2 = vps.sync_activity(ctx, cfg, [bot_id])
            _check(res_sync2["tickets"] == {"added": 0, "updated": 0}
                   and res_sync2["warnings"] == {"added": 0, "updated": 0}
                   and res_sync2["sanctions"] == {"added": 0, "updated": 0}, res_sync2)
            _check(not any(res_sync2["new"].values()) and alert_rules.activity_alerts(res_sync2) == [], "éléments déjà connus signalés comme nouveaux")
            # Nouvelles lignes et mise à jour côté VPS
            store2 = mod.RemoteStore(rc, state_path=local_state)
            t2 = store2.add_ticket(None, "111", "556", "support", "support", "Via guilde", "43", "Membre 2")
            store2.update_ticket(tid, claimed_by="Staff#2")
            w2 = store2.add_warning(None, "111", "43", "Membre 2", "Auto-modération", "Spam", source="automod")
            s2 = store2.add_sanction(None, "111", "43", "Membre 2", "ban", "Spam", 0, "Auto-modération", source="automod")
            store2.close()
            res_sync3 = vps.sync_activity(ctx, cfg, [bot_id])
            _check(res_sync3["tickets"] == {"added": 1, "updated": 1}, res_sync3)
            _check(res_sync3["warnings"]["added"] == 1 and res_sync3["sanctions"]["added"] == 1, res_sync3)
            _check(len(res_sync3["new"]["tickets"]) == 1 and res_sync3["new"]["tickets"][0]["subject"] == "Via guilde", res_sync3["new"])
            _check(len(res_sync3["new"]["sanctions"]) == 1 and res_sync3["new"]["sanctions"][0]["type"] == "ban", res_sync3["new"])
            alerts3 = alert_rules.activity_alerts(res_sync3, {bot_id: "Bot VPS test"})
            _check([a["title"] for a in alerts3] == ["Nouveau ticket", "Nouvel avertissement", "Nouvelle sanction"], alerts3)
            _check("Bannissement : Membre 2 — Spam" in alerts3[2]["body"], alerts3[2])
            _check(ctx.db.get_ticket(tickets[tid]["id"])["claimed_by"] == "Staff#2", "ticket non mis à jour")
            by_remote = {t["remote_id"]: t for t in ctx.db.list_tickets() if t.get("source_bot_id") == bot_id}
            _check(by_remote[t2]["server_id"] == sid, "serveur non résolu par la guilde")
            synced_w2 = next(w for w in ctx.db.list_warnings() if w.get("source_bot_id") == bot_id and w.get("remote_id") == w2)
            synced_s2 = next(s for s in ctx.db.list_sanctions() if s.get("source_bot_id") == bot_id and s.get("remote_id") == s2)
            _check(synced_w2["server_id"] == sid and synced_s2["server_id"] == sid, (synced_w2, synced_s2))
            # Révocation locale conservée après synchronisation
            ctx.db.revoke_warning(warnings[0]["id"])
            res_sync4 = vps.sync_activity(ctx, cfg, [bot_id])
            revoked = next(w for w in ctx.db.list_warnings() if w["id"] == warnings[0]["id"])
            _check(not revoked["active"] and revoked["revoked_at"], revoked)
            _check(res_sync4["warnings"]["updated"] == 0, res_sync4)
            # Bot illisible : erreur isolée, les autres données restent intactes
            server.activity_broken = True
            res_sync5 = vps.sync_activity(ctx, cfg, [bot_id])
            server.activity_broken = False
            _check(res_sync5["bots"] == 0 and bot_id in res_sync5["errors"], res_sync5)
            # Migration d'une ancienne base locale (sans source_bot_id/remote_id) puis import
            import sqlite3
            from database.db import Database
            old_db = os.path.join(TMP, "old_schema.db")
            old_con = sqlite3.connect(old_db)
            old_con.executescript(
                "CREATE TABLE tickets (id INTEGER PRIMARY KEY AUTOINCREMENT, server_id INTEGER, guild_id TEXT, "
                "channel_id TEXT, panel_key TEXT, type TEXT, subject TEXT, opener_id TEXT, opener_name TEXT, status TEXT, "
                "claimed_by TEXT, created_at TEXT NOT NULL, closed_at TEXT, closed_by TEXT, notes TEXT);"
                "CREATE TABLE warnings (id INTEGER PRIMARY KEY AUTOINCREMENT, server_id INTEGER, guild_id TEXT, "
                "member_id TEXT, member_name TEXT, moderator TEXT, reason TEXT, source TEXT, active INTEGER, "
                "created_at TEXT NOT NULL, revoked_at TEXT);"
                "CREATE TABLE sanctions (id INTEGER PRIMARY KEY AUTOINCREMENT, server_id INTEGER, guild_id TEXT, "
                "member_id TEXT, member_name TEXT, type TEXT, reason TEXT, duration_minutes INTEGER, moderator TEXT, "
                "source TEXT, status TEXT, created_at TEXT NOT NULL);"
            )
            old_con.commit()
            old_con.close()
            mig = Database(old_db)
            try:
                sid_old = mig.create_server("Ancien serveur", "{}", guild_id="111")
                cols = {r["name"] for r in mig.query("PRAGMA table_info(tickets)")}
                _check({"source_bot_id", "remote_id"} <= cols, cols)
                res_mig = mig.apply_vps_activity(1, {"tickets": [
                    {"id": 5, "server_id": None, "guild_id": "111", "type": "support", "subject": "Ancienne base",
                     "status": "open", "claimed_by": None, "closed_at": None, "closed_by": None, "notes": None,
                     "created_at": "2026-12-29 10:00:00"}], "warnings": [], "sanctions": []})
                _check(res_mig["tickets"] == {"added": 1, "updated": 0}, res_mig)
                row_mig = mig.list_tickets()[0]
                _check(row_mig["remote_id"] == 5 and row_mig["source_bot_id"] == 1
                       and row_mig["server_id"] == sid_old, row_mig)
            finally:
                mig.close()
            # Worker et VPS injoignable
            from ui.workers import vps_sync_task
            res_worker = vps_sync_task(ctx, cfg)
            _check(res_worker["bots"] == 1 and not res_worker["errors"], res_worker)
            closed2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            closed2.bind(("127.0.0.1", 0))
            dead_port2 = closed2.getsockname()[1]
            closed2.close()
            dead_cfg = vps.VpsConfig(host="127.0.0.1", port=dead_port2, user="root", auth="password", password="x")
            try:
                vps.sync_activity(ctx, dead_cfg, [bot_id])
                raise AssertionError("VPS injoignable accepté")
            except vps.VpsError:
                pass
            print("[8] synchronisation de l'activité VPS (tickets, avertissements, sanctions, origine) : OK")

            sts = vps.status_many(cfg, [bot_id, 99])
            _check(sts[bot_id]["state"] == "running" and sts[99]["state"] == "not_installed", sts)
            _check(sts[bot_id]["discord"]["state"] == "unknown", sts[bot_id])
            # État réel de connexion Discord lu depuis status.json
            server.status_payload = {"state": "running", "connection": "connected", "connected": True,
                                     "user": "botvps#1234", "message": "Connecté en tant que botvps#1234"}
            server.status_age = 2
            st = vps.bot_status(cfg, bot_id)
            _check(st["state"] == "running" and st["discord"]["state"] == "connected"
                   and st["discord"]["connected"] is True and st["discord"]["user"] == "botvps#1234", st)
            sts = vps.status_many(cfg, [bot_id])
            _check(sts[bot_id]["discord"]["state"] == "connected", sts)
            server.status_age = 120
            st = vps.bot_status(cfg, bot_id)
            _check(st["state"] == "running" and st["discord"]["state"] == "unknown"
                   and st["discord"]["stale"] is True, st)
            server.status_age = 2
            server.status_payload = {"state": "reconnecting", "connection": "reconnecting", "connected": False,
                                     "user": "botvps#1234",
                                     "message": "Déconnexion de la passerelle Discord, tentative de reconnexion…"}
            st = vps.bot_status(cfg, bot_id)
            _check(st["state"] == "running" and st["discord"]["state"] == "reconnecting", st)
            res = vps.bot_action(cfg, bot_id, "stop")
            _check(res["state"] == "stopped" and res["discord"]["state"] == "disconnected", res)
            server.status_payload = {"state": "running", "connection": "connected", "connected": True,
                                     "user": "botvps#1234", "message": "Connecté en tant que botvps#1234"}
            res = vps.bot_action(cfg, bot_id, "start")
            _check(res["state"] == "running" and res["discord"]["state"] == "connected", res)
            logs = vps.fetch_logs(cfg, bot_id)
            _check("ligne de journal 1" in logs and "ligne de journal 2" in logs, logs)
            # Annulation pendant l'installation
            try:
                vps.install_bot(ctx, bot_id, cfg, is_cancelled=lambda: True)
                raise AssertionError("annulation ignorée")
            except vps.VpsError as exc:
                _check("annulée" in str(exc), str(exc))
            # Échec d'installation (discord.py)
            server.install_ok = False
            try:
                vps.install_bot(ctx, bot_id, cfg)
                raise AssertionError("échec d'installation non signalé")
            except vps.VpsError as exc:
                _check("discord.py" in str(exc), str(exc))
            server.install_ok = True
            # Désinstallation puis journal/action sur bot non installé
            res = vps.bot_action(cfg, bot_id, "uninstall")
            _check(res["state"] == "not_installed", res)
            _check(vps.bot_status(cfg, bot_id)["state"] == "not_installed")
            try:
                vps.fetch_logs(cfg, bot_id)
                raise AssertionError("journal d'un bot non installé accepté")
            except vps.VpsError as exc:
                _check("pas installé" in str(exc), str(exc))
            try:
                vps.bot_action(cfg, bot_id, "start")
                raise AssertionError("démarrage d'un bot non installé accepté")
            except vps.VpsError as exc:
                _check("pas installé" in str(exc) or "échoué" in str(exc), str(exc))
            server.state = "failed"
            st_failed = vps.bot_status(cfg, bot_id)
            _check(st_failed["state"] == "error" and st_failed["discord"]["state"] == "error", st_failed)
            server.state = "inactive"
            st_inactive = vps.bot_status(cfg, bot_id)
            _check(st_inactive["state"] == "stopped" and st_inactive["discord"]["state"] == "disconnected", st_inactive)
            # Hôte injoignable / port fermé
            closed = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            closed.bind(("127.0.0.1", 0))
            dead_port = closed.getsockname()[1]
            closed.close()
            dead = vps.VpsConfig(host="127.0.0.1", port=dead_port, user="root", auth="password", password="x")
            try:
                vps.test_connection(dead)
                raise AssertionError("port fermé accepté")
            except vps.VpsError as exc:
                _check("refusée" in str(exc).lower() or "joindre" in str(exc).lower() or "répond" in str(exc), str(exc))
            print("[7] statut (service + connexion Discord), start/stop, journal, échecs et désinstallation : OK")
        finally:
            server.close()
        _check(ctx.vault.get_secret("vps_password") == "secret-vps")
        ctx.db.delete_bot(bot_id)
        print("VPS TEST OK")
        return 0
    finally:
        try:
            ctx.close()
        except Exception:
            pass
        shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print("VPS TEST ÉCHEC :", exc)
        sys.exit(1)
