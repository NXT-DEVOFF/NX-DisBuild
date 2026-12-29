"""Test de fumée des fondations (hors interface graphique)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

tmp = tempfile.mkdtemp(prefix="nxdisbuild_test_")
os.environ["NXDISBUILD_DATA_DIR"] = tmp

from core import paths
from core.context import AppContext
from core.plan import normalize_plan, validate_plan, count_stats, new_plan
from core.permissions import detect_conflicts, effective_permissions
from core.engine import engine_module
from templates.library import TEMPLATES, build_template_plan

print("== MODÈLES ==")
for t in TEMPLATES:
    plan = build_template_plan(t["id"])
    errs, warns = validate_plan(plan)
    conflicts = detect_conflicts(plan)
    sev = {}
    for c in conflicts:
        sev[c["severity"]] = sev.get(c["severity"], 0) + 1
    print(f"{t['id']:14s} stats={count_stats(plan)} errs={len(errs)} warns={len(warns)} conflicts={sev}")
    if errs:
        print("   ERREURS:", errs[:5])
    for c in conflicts:
        if c["severity"] == "danger":
            print("   DANGER:", c["title"])

print("== CONTEXTE ==")
ctx = AppContext(tmp)
print("vault backend:", ctx.vault.backend_label)
for t in TEMPLATES[:2]:
    sid = ctx.create_server(build_template_plan(t["id"]), template=t["id"], source="test")
    srv = ctx.get_server(sid)
    print("serveur créé:", sid, srv["name"], srv["stats"]["channels"])

print("== SAUVEGARDES ==")
from backups import manager as bm
b = bm.create_backup(ctx, 1, "Test backup", "note")
print("backup:", b["id"], b["name"], os.path.basename(b["file_path"]), os.path.getsize(b["file_path"]))
nid = bm.restore_backup(ctx, b["id"], "new")
print("restauré:", nid, ctx.get_server(nid)["name"])
# import externe
ext = os.path.join(tmp, "ext.json")
import shutil
shutil.copy(b["file_path"], ext)
row = bm.import_backup_file(ctx, ext)
print("importé:", row["id"], row["name"])

print("== MOTEUR DISCORD ==")
rest = engine_module("rest")
dep = engine_module("deployer")
rt = engine_module("runtime")
print("url invite:", rest.build_invite_url("123456789", True)[:80])
print("perms value:", rest.permissions_value(administrator=True), rest.permissions_value(administrator=False))

print("== CONTENUS ==")
from generators.content import content_to_messages, ticket_panel_message, welcome_message
plan = ctx.get_server(1)["plan"]
msgs = 0
for cat in plan["categories"]:
    for ch in cat["channels"]:
        if ch["type"] == "text":
            c = ch["content"]
            if c["kind"] == "ticket_panel":
                ts = next(t for t in plan["ticket_systems"] if t["key"] == c["ticket_key"])
                p = ticket_panel_message(ts, plan["server"]["name"])
                assert p["embeds"] and p["button_label"]
                msgs += 1
            else:
                pls = content_to_messages(c, plan["server"]["name"])
                if pls:
                    assert all("embeds" in p for p in pls)
                    msgs += 1
print("messages générés:", msgs)

print("== IMAGES LOCALES ==")
from generators.images import generate_local_image
for kind in ("logo", "banner", "recruitment"):
    r = generate_local_image(kind, "Forces Armées", "Military RP • Garry's Mod", "militaire")
    print(kind, r["width"], r["height"], len(r["png_bytes"]), "octets", r["elapsed_ms"], "ms")

print("== COFFRE ==")
try:
    ctx.vault.set_secret("nvidia_api_key", "nvapi-test-secret-1234567890")
    v = ctx.vault.get_secret("nvidia_api_key")
    print("secret relu identique:", v == "nvapi-test-secret-1234567890", "| has:", ctx.has_nvidia_key())
    ctx.vault.delete_secret("nvidia_api_key")
    print("secret supprimé:", not ctx.vault.has_secret("nvidia_api_key"))
except Exception as exc:
    print("ERREUR COFFRE:", exc)

print("== REDACTION ==")
from security.redact import redact
print(redact("Authorization: Bearer nvapi-abcdefghijklmnopqrstuvwxyz123456"))

ctx.close()
shutil.rmtree(tmp, ignore_errors=True)
print("SMOKE OK")
