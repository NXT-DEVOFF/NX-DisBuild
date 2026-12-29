"""Construit l'exécutable Windows NX-DisBuild (PyInstaller, fichier unique sans console).

Usage :
    .venv/Scripts/python.exe build_exe.py            Construit dist/NX-DisBuild.exe
    .venv/Scripts/python.exe build_exe.py --check    Vérifie l'exécutable (autotest intégré)

Principe : le projet est copié dans `build/_stage` SANS le dossier local `discord/` (qui porte le
même nom que la bibliothèque discord.py). Le moteur local est ajouté comme ressource sous
`_nx_discord_pkg` (voir core/engine.py). PyInstaller analyse ainsi la vraie bibliothèque discord.py.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAGE = ROOT / "build" / "_stage"
WORK = ROOT / "build" / "_pyi"
DIST = ROOT / "dist"
EXE = DIST / "NX-DisBuild.exe"
COPY_DIRS = ["core", "ui", "ai", "generators", "templates", "backups", "database", "security", "assets"]
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store")
REMOTE_SRC = ROOT / "build" / "_remote_src"
# Sources Python envoyées au bot autonome hébergé sur un VPS (voir core/vps.py).
REMOTE_FILES = [
    "core/__init__.py", "core/plan.py", "core/permissions.py", "core/utils.py",
    "generators/__init__.py", "generators/content.py",
]


def _rm(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)


def dynamic_hidden_imports() -> list[str]:
    """Modules chargés dynamiquement (importlib) : pages de l'interface et définitions de modèles.

    PyInstaller ne voit pas ces imports ; on les déclare explicitement.
    """
    mods: list[str] = []
    for py in sorted((ROOT / "templates" / "defs").glob("*.py")):
        if py.stem != "__init__":
            mods.append(f"templates.defs.{py.stem}")
    for py in sorted((ROOT / "ui" / "pages").glob("*.py")):
        if py.stem != "__init__":
            mods.append(f"ui.pages.{py.stem}")
    return mods


def stage_project() -> None:
    _rm(STAGE)
    STAGE.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "main.py", STAGE / "main.py")
    for d in COPY_DIRS:
        src = ROOT / d
        if not src.exists():
            raise SystemExit(f"Dossier manquant : {src}")
        shutil.copytree(src, STAGE / d, ignore=IGNORE)
    # Le dossier local `discord/` n'est JAMAIS copié dans la zone d'analyse.
    assert not (STAGE / "discord").exists()
    print(f"[stage] {STAGE} prêt ({sum(1 for _ in STAGE.rglob('*.py'))} fichiers Python)")


def stage_remote_src() -> None:
    """Prépare les sources copiées sur le VPS (ressource `_nx_remote_src` de l'exécutable)."""
    _rm(REMOTE_SRC)
    for rel in REMOTE_FILES:
        src = ROOT / rel
        dst = REMOTE_SRC / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    print(f"[stage] {REMOTE_SRC} prêt ({len(REMOTE_FILES)} fichiers pour le VPS)")


def build() -> int:
    stage_project()
    stage_remote_src()
    _rm(WORK)
    WORK.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(parents=True, exist_ok=True)
    icon = ROOT / "assets" / "logo.ico"
    pyinstaller = Path(sys.executable).with_name("pyinstaller.exe")
    cmd: list[str] = [
        str(pyinstaller if pyinstaller.exists() else "pyinstaller"),
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "NX-DisBuild",
        "--distpath", str(DIST),
        "--workpath", str(WORK),
        "--specpath", str(WORK),
        "--paths", str(STAGE),
        "--add-data", f"{ROOT / 'discord'};{'_nx_discord_pkg'}",
        "--add-data", f"{REMOTE_SRC};{'_nx_remote_src'}",
        "--add-data", f"{ROOT / 'assets'};assets",
        "--collect-all", "keyring",
        "--copy-metadata", "keyring",
        "--collect-submodules", "discord",
        "--hidden-import", "win32ctypes.core",
        "--hidden-import", "win32ctypes.pywin32",
    ]
    for mod in dynamic_hidden_imports():
        cmd += ["--hidden-import", mod]
    if icon.exists():
        cmd += ["--icon", str(icon)]
    cmd.append(str(STAGE / "main.py"))
    print("[pyinstaller] " + " ".join(f'"{c}"' if " " in c else c for c in cmd[:10]) + " …")
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env)
    print(f"[pyinstaller] terminé en {time.time() - t0:.0f} s (code {proc.returncode})")
    if proc.returncode != 0:
        return proc.returncode
    if not EXE.exists():
        print("[erreur] exécutable introuvable :", EXE)
        return 1
    size_mb = EXE.stat().st_size / (1024 * 1024)
    print(f"[ok] {EXE} ({size_mb:.1f} Mo)")
    return 0


def check() -> int:
    if not EXE.exists():
        print("[erreur] exécutable introuvable, lancez d'abord la construction.")
        return 1
    report = Path(os.environ.get("TEMP", ".")) / "nxdisbuild_selftest_exe.txt"
    if report.exists():
        report.unlink()
    env = dict(os.environ)
    env["NXDISBUILD_SELFTEST_OUT"] = str(report)
    t0 = time.time()
    proc = subprocess.run([str(EXE), "--self-test"], env=env, timeout=600)
    print(f"[exe] --self-test terminé en {time.time() - t0:.1f} s (code {proc.returncode})")
    if report.exists():
        print(report.read_text(encoding="utf-8", errors="replace"))
    else:
        print("[avertissement] rapport d'autotest introuvable :", report)
    return proc.returncode


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    sys.exit(build())
