"""Start the GeoSched desktop app.

    GeoSched.exe                      open the last data file (or create one in Documents\\GeoSched)
    GeoSched.exe --data FILE.json     open a specific data file
    GeoSched.exe --selftest --log F   check the calculations and the window, write a report, exit 0/1
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def make_app(argv: list[str]):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from .ui.common import APP_STYLE
    from .ui.icon import app_icon

    _windows_taskbar_id()
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("GeoSched")
    app.setOrganizationName("GeoSched")
    app.setWindowIcon(app_icon())  # title bar, taskbar and dialogs
    app.setStyle("Fusion")
    try:  # keep the light look even when Windows is in dark mode (Qt >= 6.8)
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except AttributeError:
        pass
    app.setStyleSheet(APP_STYLE)
    return app


def _windows_taskbar_id() -> None:
    """Give the process its own taskbar identity on Windows, so the taskbar shows the GeoSched
    icon even when the app is run from Python rather than from GeoSched.exe."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GeoSched.GeoSched")
    except (AttributeError, OSError):
        pass


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    parser = argparse.ArgumentParser(prog="GeoSched", description="GeoSched desktop app")
    parser.add_argument("--data", help="data file to open (.json)")
    parser.add_argument("--selftest", action="store_true", help="run the built-in checks and exit")
    parser.add_argument("--log", help="with --selftest: write the report to this file")
    args, qt_args = parser.parse_known_args(argv[1:])

    if args.selftest:
        from .selftest import run_selftest

        return run_selftest(args.log)

    app = make_app([argv[0], *qt_args])
    from PySide6.QtWidgets import QMessageBox

    from .ui.main_window import MainWindow, default_data_path, remembered_data_path
    from .workspace import open_data_file

    path = Path(args.data) if args.data else default_data_path()
    expected = bool(args.data) or remembered_data_path() is not None
    if expected and not path.exists():
        path = find_missing_file(path)
        if path is None:
            return 0
    opened = open_data_file(path)
    win = MainWindow(opened.ws, opened.path)
    win.show()
    if opened.error:
        QMessageBox.warning(win, "GeoSched", opened.error + "\n\nUse File ▸ Open data file… or File ▸ New data file….")
    elif opened.notice:
        QMessageBox.information(win, "Data file upgraded", opened.notice)
    return app.exec()


def find_missing_file(path: Path) -> Path | None:
    """The data file used last time is not there (moved, renamed, OneDrive or USB drive not
    connected). Ask instead of silently starting with no projects. Returns the file to open, or
    None to quit."""
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from .workspace import backup_dir

    text = (f"GeoSched can't find its data file:\n{path}\n\nIt may have been moved or renamed, or it is on a "
            "drive that isn't connected (OneDrive, USB stick, network drive).")
    backups = backup_dir(path)
    if backups.is_dir() and any(backups.glob(f"{path.stem} *{path.suffix}")):
        text += f"\n\nBackup copies are in:\n{backups}"
    while True:
        box = QMessageBox(QMessageBox.Warning, "GeoSched", text)
        b_find = box.addButton("Find the file…", QMessageBox.AcceptRole)
        b_new = box.addButton("Start a new, empty data file", QMessageBox.DestructiveRole)
        box.addButton("Quit", QMessageBox.RejectRole)
        box.setDefaultButton(b_find)
        box.exec()
        if box.clickedButton() is b_new:
            return path
        if box.clickedButton() is not b_find:
            return None
        start = str(path.parent if path.parent.exists() else Path.home())
        name, _ = QFileDialog.getOpenFileName(None, "Find the GeoSched data file", start,
                                              "GeoSched data (*.json)")
        if name:
            return Path(name)


if __name__ == "__main__":
    sys.exit(main())
