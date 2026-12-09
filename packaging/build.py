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
    """Save the app icon (the same drawing as the window icon) as .ico for the exe file."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT / "src"))
    from PySide6.QtGui import QGuiApplication

    from geosched_app.ui.icon import draw_icon

    _app = QGuiApplication.instance() or QGuiApplication([])
    path.parent.mkdir(parents=True, exist_ok=True)
    if not draw_icon(256).save(str(path), "ICO"):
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
