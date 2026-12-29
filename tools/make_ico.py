"""Génère assets/logo.ico (icône Windows multi-tailles) à partir de assets/logo.svg."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)
src = ROOT / "assets" / "logo.svg"
renderer = QSvgRenderer(str(src))
if not renderer.isValid():
    raise SystemExit("logo.svg invalide")

img = QImage(256, 256, QImage.Format.Format_ARGB32)
img.fill(Qt.GlobalColor.transparent)
p = QPainter(img)
p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
renderer.render(p, QRectF(0, 0, 256, 256))
p.end()
tmp_png = Path(os.environ.get("TEMP", ".")) / "nx_logo_256.png"
img.save(str(tmp_png))

from PIL import Image  # noqa: E402

im = Image.open(tmp_png).convert("RGBA")
out = ROOT / "assets" / "logo.ico"
im.save(out, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
print("ICO ->", out, out.stat().st_size, "octets")
