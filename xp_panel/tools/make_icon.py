"""Reproduce the Windows icon from the same vector asset the application uses."""

import json
from io import BytesIO
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

root = Path(__file__).resolve().parents[1] / "assets"
shape = json.loads((root / "icons.json").read_text(encoding="utf-8"))["crosshair"]
svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 34 34">
<rect x="1" y="1" width="32" height="32" rx="9" fill="#bafa63"/>
<g transform="translate(5,5)" stroke="#141e0e" stroke-width="1.85" stroke-linecap="round"
stroke-linejoin="round" fill="none">{shape}</g></svg>"""
image = QImage(512, 512, QImage.Format.Format_ARGB32)
image.fill(0)
painter = QPainter(image)
QSvgRenderer(svg.encode("utf-8")).render(painter)
painter.end()
buffer = QBuffer()
buffer.open(QIODevice.OpenModeFlag.WriteOnly)
image.save(buffer, "PNG")
with Image.open(BytesIO(bytes(buffer.data()))) as bitmap:
    bitmap.save(
        root / "DropDeskXP.ico", "ICO", sizes=[(x, x) for x in (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)]
    )
