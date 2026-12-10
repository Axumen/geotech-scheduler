"""Everything the desktop app stores, kept in one JSON data file outside the program.

One workspace = the global holiday list, default settings for new projects, the Lab Master
settings and every project (inputs, Done switch, actual milestone dates).

The file carries a format number (``schema_version``). A newer GeoSched reads every older format
by upgrading it step by step (``MIGRATIONS``), after copying the original into the ``backups``
folder next to the data file. An older GeoSched refuses a newer format instead of guessing.
Rule for developers: any change to what is stored bumps ``SCHEMA_VERSION``, adds a migration and
adds a sample file to ``tests/data`` (see tests/test_app_data_file.py).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from geosched.models import (
    DEFAULT_EXCEPTIONS,
    BoreholeInput,
    CalendarException,
    FieldSettings,
    MasterSettings,
    Milestone,
    ProjectInput,
    ProjectLabSettings,
    ReportSettings,
    TrackerEntry,
)

from . import __version__

SCHEMA_VERSION = 4  # data file format; history in MIGRATIONS below
BACKUP_DIR = "backups"
KEEP_BACKUPS = 30  # newest automatic backups kept; labelled ones (e.g. before an upgrade) are never pruned
Status = Literal["In progress", "Done"]


def _check_unique_dates(rows: list[CalendarException], where: str) -> None:
    seen: set[dt.date] = set()
    for ex in rows:
        if ex.day in seen:
            raise ValueError(f"{where}: {ex.day:%d-%b-%y} is listed twice")
        seen.add(ex.day)


def merge_exceptions(
    holidays: list[CalendarException], project_rows: list[CalendarException]
) -> tuple[CalendarException, ...]:
    """Global holiday list plus a project's own rows; a project row replaces a holiday row on the
    same date (e.g. a Sunday worked on site, or a site-only day off)."""
    by_day = {ex.day: ex for ex in holidays}
    by_day.update({ex.day: ex for ex in project_rows})
    return tuple(by_day[d] for d in sorted(by_day))


class ProjectRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    code: str = Field(min_length=1)
    name: str = ""
    status: Status = "In progress"
    start_date: dt.date
    boreholes: list[BoreholeInput] = Field(default_factory=list)
    field: FieldSettings = FieldSettings()
    lab: ProjectLabSettings = ProjectLabSettings()
    report: ReportSettings = ReportSettings()
    exceptions: list[CalendarException] = Field(default_factory=list)  # project-only rows
    actual: dict[Milestone, dt.date] = Field(default_factory=dict)

    # Field validators run before an assignment is stored, so a rejected edit leaves the old value.
    @field_validator("exceptions")
    @classmethod
    def _unique_exceptions(cls, rows: list[CalendarException]) -> list[CalendarException]:
        _check_unique_dates(rows, "Project exceptions")
        return rows

    def to_input(self, holidays: list[CalendarException]) -> ProjectInput:
        """Engine input; raises ``ValidationError`` if the project is incomplete."""
        return ProjectInput(
            code=self.code,
            name=self.name,
            start_date=self.start_date,
            boreholes=tuple(self.boreholes),
            field=self.field,
            lab=self.lab,
            report=self.report,
            exceptions=merge_exceptions(holidays, self.exceptions),
        )

    def tracker_entry(self) -> TrackerEntry:
        return TrackerEntry(code=self.code, status=self.status, actual=dict(self.actual))


class AppSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    # Defaults copied into each new project (existing projects keep their own copy).
    field: FieldSettings = FieldSettings()
    lab: ProjectLabSettings = ProjectLabSettings()
    report: ReportSettings = ReportSettings()
    # The Lab Master's own settings; its holiday list is ``holidays`` below.
    master: MasterSettings = MasterSettings(exceptions=())
    # Used by every project (Field and Lab/Office columns) and by the Lab Master (Lab/Office).
    holidays: list[CalendarException] = Field(default_factory=lambda: list(DEFAULT_EXCEPTIONS))

    @field_validator("holidays")
    @classmethod
    def _unique_holidays(cls, rows: list[CalendarException]) -> list[CalendarException]:
        _check_unique_dates(rows, "Holiday list")
        return rows


class Workspace(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    schema_version: int = SCHEMA_VERSION
    saved_by: str = ""  # program version that last wrote the file, e.g. "GeoSched 0.3.0"
    settings: AppSettings = Field(default_factory=AppSettings)
    projects: list[ProjectRecord] = Field(default_factory=list)

    @field_validator("schema_version")
    @classmethod
    def _current_format(cls, v: int) -> int:
        if v != SCHEMA_VERSION:
            raise ValueError(f"format {v} is not the current format {SCHEMA_VERSION}; "
                             "read data files with read_workspace(), which upgrades them")
        return v

    @model_validator(mode="after")
    def _check(self) -> Workspace:
        codes = [p.code for p in self.projects]
        dupes = sorted({c for c in codes if codes.count(c) > 1})
        if dupes:
            raise ValueError(f"duplicate project codes: {dupes}")
        return self

    # --- lookups ------------------------------------------------------------------------
    def project(self, code: str) -> ProjectRecord:
        for p in self.projects:
            if p.code == code:
                return p
        raise KeyError(code)

    def has_code(self, code: str) -> bool:
        return any(p.code == code for p in self.projects)

    def master_settings(self) -> MasterSettings:
        return self.settings.master.model_copy(update={"exceptions": tuple(self.settings.holidays)})

    # --- edits --------------------------------------------------------------------------
    def new_project(
        self, code: str, name: str, start: dt.date, n_boreholes: int = 1, n_rigs: int = 1
    ) -> ProjectRecord:
        code = code.strip()
        if not code:
            raise ValueError("Enter a project code")
        if self.has_code(code):
            raise ValueError(f"Project code {code} already exists")
        n_rigs = max(1, n_rigs)
        record = ProjectRecord(
            code=code,
            name=name.strip(),
            start_date=start,
            boreholes=[
                BoreholeInput(bh_id=f"BH-{i + 1}", rig=i % n_rigs + 1, soil_depth_m=30.0)
                for i in range(max(1, n_boreholes))
            ],
            field=self.settings.field,
            lab=self.settings.lab,
            report=self.settings.report,
        )
        self.projects.append(record)
        return record

    def unique_code(self, base: str) -> str:
        code, n = f"{base}-copy", 2
        while self.has_code(code):
            code, n = f"{base}-copy{n}", n + 1
        return code

    def duplicate_project(self, code: str) -> ProjectRecord:
        src = self.project(code)
        copy = ProjectRecord.model_validate(
            {**src.model_dump(), "code": self.unique_code(code), "status": "In progress", "actual": {}}
        )
        self.projects.insert(self.projects.index(src) + 1, copy)
        return copy

    def rename_project(self, old: str, new: str) -> None:
        new = new.strip()
        if new == old:
            return
        if not new:
            raise ValueError("Enter a project code")
        if self.has_code(new):
            raise ValueError(f"Project code {new} already exists")
        self.project(old).code = new

    def delete_project(self, code: str) -> None:
        self.projects.remove(self.project(code))


# --- file format history -----------------------------------------------------------------
# Each migration takes the raw JSON data of format N and returns format N + 1.
def _migrate_1_to_2(data: dict[str, Any]) -> dict[str, Any]:
    """Format 2 (GeoSched 0.3.0) records which program version saved the file."""
    data.setdefault("saved_by", "GeoSched 0.2.0")
    return data


#: Report-writing settings added in format 3, with the values they had when they were added.
#: Hard-coded on purpose: a later change of the defaults must not change upgraded old files.
_REPORT_WRITING_V3 = {
    "report_writers": 1.0,
    "report_base_days": 3.0,
    "report_days_per_borehole": 0.5,
    "report_busy_backlog": 5.0,
    "report_overload_backlog": 10.0,
    "report_tight_days": 2,
}


def _migrate_2_to_3(data: dict[str, Any]) -> dict[str, Any]:
    """Format 3 (development builds of GeoSched 0.4.0) adds the Lab Master's report-writing settings."""
    master = data.setdefault("settings", {}).setdefault("master", {})
    for key, value in _REPORT_WRITING_V3.items():
        master.setdefault(key, value)
    return data


def _migrate_3_to_4(data: dict[str, Any]) -> dict[str, Any]:
    """Format 4 measures report-writing overload by the load in each writing period (writer-days per
    day, as a share of the writers' capacity) instead of a writing backlog. Format 3 only existed in
    development builds of 0.4.0."""
    master = data.setdefault("settings", {}).setdefault("master", {})
    master.pop("report_busy_backlog", None)
    master.pop("report_overload_backlog", None)
    master.setdefault("report_busy_pct", 0.8)
    master.setdefault("report_overload_pct", 1.0)
    return data


MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {
    1: _migrate_1_to_2,
    2: _migrate_2_to_3,
    3: _migrate_3_to_4,
}
assert sorted(MIGRATIONS) == list(range(1, SCHEMA_VERSION)), "one migration per older format"


class DataFileError(Exception):
    """A data file that can't be used; the message is written for the user."""


def upgrade(data: Any) -> tuple[dict[str, Any], int]:
    """Bring raw file data up to the current format. Returns (data, format the file was in)."""
    if not isinstance(data, dict) or "schema_version" not in data or "projects" not in data:
        raise DataFileError("This is not a GeoSched data file.")
    version = data["schema_version"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise DataFileError(f"The file has an unknown format number ({version!r}).")
    if version > SCHEMA_VERSION:
        by = data.get("saved_by") or "a newer version of GeoSched"
        raise DataFileError(
            f"This file was saved by {by} (data format {version}). This copy of GeoSched is "
            f"{__version__} and reads up to format {SCHEMA_VERSION}.\n\nDownload the latest "
            "GeoSched.exe from the Releases page and open the file with that.")
    original = version
    while version < SCHEMA_VERSION:
        data = MIGRATIONS[version](data)
        version += 1
        data["schema_version"] = version
    return data, original


def _describe(exc: ValidationError, limit: int = 6) -> str:
    lines = []
    for err in exc.errors()[:limit]:
        where = " › ".join(str(part) for part in err["loc"]) or "file"
        lines.append(f"• {where}: {err['msg']}")
    if exc.error_count() > limit:
        lines.append(f"• … and {exc.error_count() - limit} more")
    return "\n".join(lines)


def read_workspace(path: str | Path) -> tuple[Workspace, int]:
    """Read a data file of any known format. Returns (workspace, format the file was in).
    Raises ``DataFileError`` with a message for the user; never changes the file."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise DataFileError("This is not a GeoSched data file (it is not a text file).") from None
    except OSError as exc:
        raise DataFileError(f"The file could not be read: {exc.strerror or exc}") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise DataFileError(
            "The file is damaged or is not a GeoSched data file "
            f"(error at line {exc.lineno}, column {exc.colno}: {exc.msg}).") from None
    data, original = upgrade(data)
    try:
        return Workspace.model_validate(data), original
    except ValidationError as exc:
        raise DataFileError(f"The file has values GeoSched can't use:\n{_describe(exc)}") from None


def load_workspace(path: str | Path) -> Workspace:
    return read_workspace(path)[0]


def backup_dir(path: str | Path) -> Path:
    return Path(path).parent / BACKUP_DIR


def _auto_backup_pattern(path: Path) -> re.Pattern[str]:
    stamp = r"\d{4}-\d{2}-\d{2} \d{6}"
    return re.compile(rf"{re.escape(path.stem)} {stamp}( \(\d+\))?{re.escape(path.suffix)}")


def backup_file(path: str | Path, label: str = "", keep: int = KEEP_BACKUPS,
                now: dt.datetime | None = None) -> Path | None:
    """Copy the data file into the ``backups`` folder next to it, named with the date and time
    (and ``label`` if given). Keeps the newest ``keep`` unlabelled backups; labelled backups are
    never deleted. Returns the copy, or None if there is no file yet."""
    path = Path(path)
    if not path.exists():
        return None
    folder = backup_dir(path)
    folder.mkdir(parents=True, exist_ok=True)
    base = f"{path.stem} {(now or dt.datetime.now()):%Y-%m-%d %H%M%S}" + (f" {label}" if label else "")
    target, n = folder / f"{base}{path.suffix}", 2
    while target.exists():
        target, n = folder / f"{base} ({n}){path.suffix}", n + 1
    shutil.copy2(path, target)
    if not label:
        pattern = _auto_backup_pattern(path)
        autos = sorted(p for p in folder.iterdir() if pattern.fullmatch(p.name))
        for old in autos[:-keep] if keep > 0 else []:
            old.unlink(missing_ok=True)
    return target


def save_workspace(ws: Workspace, path: str | Path, backup: bool = False) -> None:
    """Write atomically (temp file + replace). With ``backup``, first copy the existing file into
    the backups folder."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup:
        backup_file(path)
    stamped = ws.model_copy(update={"saved_by": f"GeoSched {__version__}"})
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(stamped.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, path)


@dataclass
class Opened:
    """Result of opening a data file in the app."""

    ws: Workspace
    path: Path | None  # None: nothing will be saved until the user picks a file
    error: str | None = None  # the file could not be used (it was left untouched)
    notice: str | None = None  # e.g. the file was upgraded from an older format


def open_data_file(path: str | Path) -> Opened:
    """Open ``path`` for the app. A missing file starts a new, empty workspace there. A file that
    can't be read is never overwritten. An older format is upgraded in memory after a labelled
    copy of the original is put in the backups folder."""
    path = Path(path)
    if not path.exists():
        return Opened(Workspace(), path)
    try:
        ws, original = read_workspace(path)
    except DataFileError as exc:
        return Opened(Workspace(), None, error=f"Could not open {path}\n\n{exc}\n\nThe file was left untouched.")
    if original == SCHEMA_VERSION:
        return Opened(ws, path)
    try:
        copy = backup_file(path, label=f"before upgrade from format {original}")
    except OSError as exc:
        return Opened(Workspace(), None, error=(
            f"Could not open {path}\n\nIt was saved by an older GeoSched and has to be upgraded, but "
            f"a backup copy could not be made first ({exc.strerror or exc}).\n\nThe file was left untouched."))
    return Opened(ws, path, notice=(
        f"This data file was saved by {ws.saved_by or 'an older version of GeoSched'}. GeoSched "
        f"{__version__} has upgraded it and will save it in the new format; all your projects and "
        f"settings are kept.\n\nThe original file is kept unchanged in:\n{copy}"))


def example_workspace() -> Workspace:
    """A workspace holding the golden example projects A, B and C."""
    ws = Workspace()
    add_examples(ws)
    return ws


def add_examples(ws: Workspace) -> list[str]:
    """Add examples A, B and C (skipping codes already present). Returns the codes added."""
    from geosched.examples import example_a, example_b, example_c

    added = []
    for ex in (example_a, example_b, example_c):
        p = ex()
        if ws.has_code(p.code):
            continue
        ws.projects.append(
            ProjectRecord(
                code=p.code,
                name=p.name,
                start_date=p.start_date,
                boreholes=list(p.boreholes),
                field=p.field,
                lab=p.lab,
                report=p.report,
            )
        )
        added.append(p.code)
    return added
