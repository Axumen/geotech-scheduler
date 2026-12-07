"""Everything the desktop app stores, kept in one JSON data file.

One workspace = the global holiday list, default settings for new projects, the Lab Master
settings and every project (inputs, Done switch, actual milestone dates).
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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

SCHEMA_VERSION = 1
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
    settings: AppSettings = Field(default_factory=AppSettings)
    projects: list[ProjectRecord] = Field(default_factory=list)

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


# --- files ------------------------------------------------------------------------------
def load_workspace(path: str | Path) -> Workspace:
    return Workspace.model_validate_json(Path(path).read_text(encoding="utf-8"))


def save_workspace(ws: Workspace, path: str | Path, backup: bool = False) -> None:
    """Write atomically (temp file + replace). With ``backup``, keep the previous file as .bak."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup and path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(ws.model_dump_json(indent=2), encoding="utf-8")
    os.replace(tmp, path)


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
