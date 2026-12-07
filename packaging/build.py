"""Build the single-file app with PyInstaller: ``python packaging/build.py``.

On Windows this produces ``dist/GeoSched.exe`` (no console window). It must run on Windows to get
a Windows exe; the GitHub Actions workflow does that. On Linux it builds ``dist/GeoSched`` for
checking the packaging.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def make_icon(path: Path) -> None:
    """Draw the app icon (soil layers and a borehole) and save it as .ico."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPolygonF

    _app = QGuiApplication.instance() or QGuiApplication([])
    size = 256
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(8, 8, 240, 240), 48, 48)
    p.setClipPath(clip)
    p.fillRect(QRectF(8, 8, 240, 240), QColor("#257de0"))
    for i, color in enumerate(("#9dc8f7", "#f9b48f", "#f47230")):
        p.fillRect(QRectF(8, 112 + i * 46, 240, 46), QColor(color))
    p.setClipping(False)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ffffff"))
    p.drawRoundedRect(QRectF(114, 40, 28, 170), 8, 8)
    p.drawPolygon(QPolygonF([QPointF(108, 200), QPointF(148, 200), QPointF(128, 232)]))
    p.end()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not img.save(str(path), "ICO"):
        raise RuntimeError(f"could not write {path}")


def main() -> int:
    icon = ROOT / "build" / "geosched.ico"
    make_icon(icon)
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "GeoSched",
        "--paths", str(ROOT / "src"),
        "--icon", str(icon),
        "--exclude-module", "tkinter",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build" / "pyinstaller"),
        "--specpath", str(ROOT / "build"),
        str(ROOT / "packaging" / "launcher.py"),
    ]
    return subprocess.run(args, cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main())
