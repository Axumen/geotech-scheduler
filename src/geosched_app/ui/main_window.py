"""Main window: navigation, file handling and autosave."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QWidget,
)

from .. import __version__
from ..export import export_workbook
from ..service import WorkspaceResult, compute
from ..workspace import Workspace, add_examples, load_workspace, save_workspace
from .pages import DashboardPage, ProjectsPage, QueuePage, SettingsPage
from .project_page import ProjectPage

APP_NAME = "GeoSched"
DATA_FILTER = "GeoSched data (*.json)"
NAV = ["Lab dashboard", "Projects", "Lab queue", "Settings"]
PROJECT_PAGE = len(NAV)


def settings_store() -> QSettings:
    return QSettings(APP_NAME, APP_NAME)


def default_data_path() -> Path:
    stored = settings_store().value("data_file", "")
    if stored:
        return Path(stored)
    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or str(Path.home())
    return Path(docs) / APP_NAME / "geosched-data.json"


def open_or_create(path: Path) -> tuple[Workspace, Path | None, str | None]:
    """Load ``path``; a missing file starts a new workspace there. A file that can't be read is
    never overwritten: the workspace then has no file until the user picks one."""
    if not path.exists():
        return Workspace(), path, None
    try:
        return load_workspace(path), path, None
    except Exception as exc:  # noqa: BLE001 - shown to the user
        return Workspace(), None, f"Could not read {path}:\n\n{exc}\n\nThe file was left untouched."


class MainWindow(QMainWindow):
    def __init__(self, ws: Workspace, path: Path | None, autosave: bool = True) -> None:
        super().__init__()
        self.ws = ws
        self.path = path
        self.autosave = autosave
        self._backed_up = False
        self._today_override: dt.date | None = None
        self.result: WorkspaceResult = compute(ws)
        self.setWindowTitle(APP_NAME)
        self.resize(1360, 860)

        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.addItems(NAV)
        self.nav.setFixedWidth(190)
        row.addWidget(self.nav)
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.dashboard = DashboardPage(self)
        self.projects = ProjectsPage(self)
        self.queue = QueuePage(self)
        self.settings_page = SettingsPage(self)
        self.project_page = ProjectPage(self)
        self.pages = [self.dashboard, self.projects, self.queue, self.settings_page, self.project_page]
        for page in self.pages:
            self.stack.addWidget(page)
        self._stale = set(range(len(self.pages)))
        self.nav.currentRowChanged.connect(self._nav_changed)

        self.save_state = QLabel()
        self.statusBar().addPermanentWidget(self.save_state)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self.save_now)

        self._build_menus()
        self._update_title()
        self.nav.setCurrentRow(0)
        if self.path is not None and not self.path.exists() and self.autosave:
            self.save_now()

    # --- menus --------------------------------------------------------------------------
    def _build_menus(self) -> None:
        def act(menu, text, slot, shortcut=None):
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.triggered.connect(slot)
            menu.addAction(a)
            return a

        m = self.menuBar().addMenu("&File")
        act(m, "New data file…", self.new_file)
        act(m, "Open data file…", self.open_file, QKeySequence.Open)
        act(m, "Save a copy as…", self.save_copy_as)
        m.addSeparator()
        act(m, "Export results to Excel…", self.export_excel, "Ctrl+E")
        m.addSeparator()
        act(m, "Exit", self.close, QKeySequence.Quit)
        m = self.menuBar().addMenu("&Help")
        act(m, "Add example projects (A, B, C)", self.add_examples)
        act(m, "About GeoSched", self.about)

    # --- navigation ---------------------------------------------------------------------
    def today(self) -> dt.date:
        return self._today_override or dt.date.today()

    def _nav_changed(self, row: int) -> None:
        if row >= 0:
            self.show_page(row)

    def show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        nav_row = 1 if index == PROJECT_PAGE else index
        if self.nav.currentRow() != nav_row:
            self.nav.blockSignals(True)
            self.nav.setCurrentRow(nav_row)
            self.nav.blockSignals(False)
        if index in self._stale:
            self._stale.discard(index)
            self.pages[index].refresh()

    def open_project(self, code: str) -> None:
        self.project_page.open(code)
        self._stale.discard(PROJECT_PAGE)
        self.show_page(PROJECT_PAGE)

    # --- changes ------------------------------------------------------------------------
    def changed(self) -> None:
        """Call after any edit: recalculate, refresh the visible page, save shortly."""
        self.result = compute(self.ws)
        self._stale = set(range(len(self.pages)))
        current = self.stack.currentIndex()
        if current == PROJECT_PAGE and not self.ws.has_code(self.project_page.code or ""):
            self.show_page(1)
            return
        self._stale.discard(current)
        self.pages[current].refresh()
        if self.autosave and self.path is not None:
            self.save_state.setText("Saving…")
            self._save_timer.start()

    def show_error(self, message: str) -> None:
        self.statusBar().showMessage(f"⚠ {message}", 8000)

    # --- files --------------------------------------------------------------------------
    def _update_title(self) -> None:
        name = self.path.name if self.path else "not saved"
        self.setWindowTitle(f"{APP_NAME} {__version__} — {name}")
        self.save_state.setText(f"Data file: {self.path}" if self.path else "Not saved to a file")

    def save_now(self) -> None:
        self._save_timer.stop()
        if self.path is None:
            return
        try:
            save_workspace(self.ws, self.path, backup=not self._backed_up)
        except OSError as exc:
            self.save_state.setText("Not saved!")
            QMessageBox.critical(self, "Save failed", f"Could not save to {self.path}:\n\n{exc}")
            return
        self._backed_up = True
        settings_store().setValue("data_file", str(self.path))
        self.save_state.setText(f"Saved {dt.datetime.now():%H:%M:%S} — {self.path}")

    def _switch_to(self, ws: Workspace, path: Path | None) -> None:
        self.save_now()
        self.ws, self.path, self._backed_up = ws, path, False
        self.result = compute(ws)
        self._stale = set(range(len(self.pages)))
        self._update_title()
        if path is not None and not path.exists():
            self.save_now()
        self.show_page(0)

    def new_file(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, "New data file", str(default_data_path().parent), DATA_FILTER)
        if name:
            self._switch_to(Workspace(), Path(name))

    def open_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Open data file", str(default_data_path().parent), DATA_FILTER)
        if not name:
            return
        try:
            ws = load_workspace(name)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Open data file", f"Could not read {name}:\n\n{exc}")
            return
        self._switch_to(ws, Path(name))

    def save_copy_as(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, "Save a copy as", str(default_data_path().parent), DATA_FILTER)
        if not name:
            return
        self.save_now()
        self.path, self._backed_up = Path(name), False
        self.save_now()
        self._update_title()
        self.save_now()
        self._stale = set(range(len(self.pages)))
        self.show_page(self.stack.currentIndex())

    def export_excel(self) -> None:
        start = str(default_data_path().parent / f"GeoSched results {self.today():%Y-%m-%d}.xlsx")
        name, _ = QFileDialog.getSaveFileName(self, "Export results to Excel", start, "Excel workbook (*.xlsx)")
        if not name:
            return
        try:
            export_workbook(self.result, name)
        except OSError as exc:
            QMessageBox.warning(self, "Export", f"Could not write {name}:\n\n{exc}\n\nIs it open in Excel?")
            return
        self.statusBar().showMessage(f"Exported to {name}", 8000)

    def add_examples(self) -> None:
        added = add_examples(self.ws)
        if not added:
            QMessageBox.information(self, "Example projects", "The example projects are already here.")
            return
        self.changed()
        QMessageBox.information(self, "Example projects",
                                f"Added {', '.join(added)}. Set them to Done or delete them when you no longer "
                                "need them.")

    def about(self) -> None:
        QMessageBox.about(self, f"About {APP_NAME}",
                          f"<b>{APP_NAME} {__version__}</b><br>Drilling completion-time estimates and the "
                          "shared lab queue.<br><br>"
                          f"Data file: {self.path or 'not saved'}")

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._save_timer.isActive():
            self.save_now()
        super().closeEvent(event)
