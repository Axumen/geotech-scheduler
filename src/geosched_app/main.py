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

    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("GeoSched")
    app.setOrganizationName("GeoSched")
    app.setStyle("Fusion")
    try:  # keep the light look even when Windows is in dark mode (Qt >= 6.8)
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except AttributeError:
        pass
    app.setStyleSheet(APP_STYLE)
    return app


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

    from .ui.main_window import MainWindow, default_data_path, open_or_create

    ws, path, error = open_or_create(Path(args.data) if args.data else default_data_path())
    win = MainWindow(ws, path)
    win.show()
    if error:
        QMessageBox.warning(win, "GeoSched", error + "\n\nUse File ▸ Open data file… or File ▸ New data file….")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
