"""Main window: navigation, file handling and autosave."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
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
from ..workspace import Opened, Workspace, add_examples, backup_dir, open_data_file, save_workspace
from .notes import GuideDialog, notes_switch
from .pages import DashboardPage, ProjectsPage, QueuePage, SettingsPage
from .project_page import ProjectPage

APP_NAME = "GeoSched"
DATA_FILTER = "GeoSched data (*.json)"
NAV = ["Lab dashboard", "Projects", "Lab queue", "Settings"]
PROJECT_PAGE = len(NAV)


def settings_store() -> QSettings:
    return QSettings(APP_NAME, APP_NAME)


def remembered_data_path() -> Path | None:
    """The data file used last time, if any."""
    stored = settings_store().value("data_file", "")
    return Path(stored) if stored else None


def default_data_path() -> Path:
    remembered = remembered_data_path()
    if remembered is not None:
        return remembered
    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or str(Path.home())
    return Path(docs) / APP_NAME / "geosched-data.json"


class MainWindow(QMainWindow):
    def __init__(self, ws: Workspace, path: Path | None, autosave: bool = True, remember: bool = True) -> None:
        super().__init__()
        self.ws = ws
        self.path = path
        self.autosave = autosave
        self.remember = remember  # store the file as "the data file" for the next start
        self._backed_up = False
        self._unsaved = False  # edits made while there is no data file
        self._today_override: dt.date | None = None
        self.guide: GuideDialog | None = None
        if remember:  # notes on or off, as the user left them
            notes_switch().set(settings_store().value("show_notes", True, type=bool))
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
        act(m, "Save data file as…", self.save_as)
        act(m, "Save a backup copy…", self.save_backup_copy)
        act(m, "Show data file in folder", self.show_data_folder)
        m.addSeparator()
        act(m, "Export results to Excel…", self.export_excel, "Ctrl+E")
        m.addSeparator()
        act(m, "Exit", self.close, QKeySequence.Quit)
        m = self.menuBar().addMenu("&Help")
        act(m, "User guide", self.show_guide, "F1")
        self.notes_action = QAction("Show notes on pages", self)
        self.notes_action.setCheckable(True)
        self.notes_action.setChecked(notes_switch().visible)
        self.notes_action.toggled.connect(notes_switch().set)
        m.addAction(self.notes_action)
        notes_switch().changed.connect(self._notes_switched)
        m.addSeparator()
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

    def show_guide(self) -> None:
        if self.guide is None:
            self.guide = GuideDialog(self)
        self.guide.show()
        self.guide.raise_()
        self.guide.activateWindow()

    def _notes_switched(self, visible: bool) -> None:
        self.notes_action.blockSignals(True)
        self.notes_action.setChecked(visible)
        self.notes_action.blockSignals(False)
        if self.remember:
            settings_store().setValue("show_notes", visible)
        if not visible:
            self.statusBar().showMessage("Notes hidden. Help ▸ Show notes on pages brings them back.", 8000)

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
        if self.path is None:
            self._unsaved = True
            self.save_state.setText("Not saved to a file — use File ▸ Save data file as…")
        elif self.autosave:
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
        if self.remember:
            settings_store().setValue("data_file", str(self.path))
        self.save_state.setText(f"Saved {dt.datetime.now():%H:%M:%S} — {self.path}")

    def _switch_to(self, ws: Workspace, path: Path | None) -> None:
        self.save_now()
        self.ws, self.path, self._backed_up, self._unsaved = ws, path, False, False
        self.result = compute(ws)
        self._stale = set(range(len(self.pages)))
        self._update_title()
        if path is not None and not path.exists():
            self.save_now()
        self.show_page(0)

    def _start_dir(self) -> str:
        return str((self.path or default_data_path()).parent)

    def new_file(self) -> None:
        name, _ = QFileDialog.getSaveFileName(self, "New data file", self._start_dir(), DATA_FILTER)
        if name:
            self._switch_to(Workspace(), Path(name))

    def load_path(self, path: Path) -> Opened:
        """Open a data file; on success the window switches to it. Shows nothing itself."""
        opened = open_data_file(path)
        if opened.error is None:
            self._switch_to(opened.ws, opened.path)
        return opened

    def open_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Open data file", self._start_dir(), DATA_FILTER)
        if not name:
            return
        opened = self.load_path(Path(name))
        if opened.error:
            QMessageBox.warning(self, "Open data file", opened.error)
        elif opened.notice:
            QMessageBox.information(self, "Data file upgraded", opened.notice)

    def save_as(self) -> None:
        """Move to a new data file: save everything there and keep working on it."""
        name, _ = QFileDialog.getSaveFileName(self, "Save data file as", self._start_dir(), DATA_FILTER)
        if not name or (self.path is not None and Path(name).resolve() == self.path.resolve()):
            return
        self.save_now()
        self.path, self._backed_up, self._unsaved = Path(name), False, False
        self.save_now()
        self._update_title()
        self._stale = set(range(len(self.pages)))
        self.show_page(self.stack.currentIndex())

    def write_backup_copy(self, path: Path) -> bool:
        """Write the current data to ``path`` and keep working on the current file."""
        self.save_now()
        try:
            save_workspace(self.ws, path)
        except OSError as exc:
            QMessageBox.warning(self, "Save a backup copy", f"Could not write {path}:\n\n{exc}")
            return False
        self.statusBar().showMessage(f"Backup copy saved to {path}", 8000)
        return True

    def save_backup_copy(self) -> None:
        stem = self.path.stem if self.path else "geosched-data"
        start = Path(self._start_dir()) / f"{stem} copy {self.today():%Y-%m-%d}.json"
        name, _ = QFileDialog.getSaveFileName(self, "Save a backup copy", str(start), DATA_FILTER)
        if name and (self.path is None or Path(name).resolve() != self.path.resolve()):
            self.write_backup_copy(Path(name))

    def show_data_folder(self) -> None:
        if self.path is None:
            self.show_error("There is no data file yet — use File ▸ Save data file as…")
            return
        folder = self.path.parent
        if not folder.exists():
            self.show_error(f"Folder not found: {folder}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def export_excel(self) -> None:
        start = str(Path(self._start_dir()) / f"GeoSched results {self.today():%Y-%m-%d}.xlsx")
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
                          f"Data file: {self.path or 'not saved'}<br>"
                          f"Backups: {backup_dir(self.path) if self.path else '—'}")

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._save_timer.isActive():
            self.save_now()
        if self.path is None and self._unsaved:
            answer = QMessageBox.question(
                self, APP_NAME, "Your changes are not saved in a data file. Save them before closing?",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
            if answer == QMessageBox.Cancel:
                event.ignore()
                return
            if answer == QMessageBox.Save:
                self.save_as()
                if self.path is None:
                    event.ignore()
                    return
        super().closeEvent(event)
