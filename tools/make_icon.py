"""Regenerates assets/dupetree.ico from the QPainter drawing in dupetree/ui/appicon.py."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402

from dupetree.ui.appicon import draw  # noqa: E402

app = QGuiApplication([])
os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)
png = os.path.join(ROOT, "assets", "dupetree-256.png")
img = QImage(256, 256, QImage.Format_ARGB32)
img.fill(Qt.transparent)
p = QPainter(img)
draw(p, 256)
p.end()
img.save(png)
from PIL import Image  # noqa: E402
Image.open(png).save(os.path.join(ROOT, "assets", "dupetree.ico"),
                     sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("wrote assets/dupetree.ico")
