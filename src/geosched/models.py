"""Validated inputs (pydantic). Defaults are the placeholder values listed in CLAUDE.md."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Mark = Literal["Off", "Work"]
PosFloat = Annotated[float, Field(gt=0)]
NonNegFloat = Annotated[float, Field(ge=0)]
NonNegInt = Annotated[int, Field(ge=0)]
DaysPerWeek = Annotated[int, Field(ge=1, le=7)]
Fraction = Annotated[float, Field(ge=0, le=1)]

JOB_NO_PLACEHOLDER = "[Job No.]"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- calendars --------------------------------------------------------------------------
class CalendarException(_Model):
    """One row of the exception list: ``date, description, Field, Lab/Office``."""

    day: dt.date
    description: str = ""
    field: Mark | None = None  # Field (rigs) calendar
    lab: Mark | None = None  # Lab/Office calendar

    @field_validator("field", "lab", mode="before")
    @classmethod
    def _normalise_mark(cls, v: object) -> object:
        if v is None:
            return None
        if isinstance(v, str):
            v = v.strip()
            return v.capitalize() if v else None
        return v


def _holiday(y: int, m: int, d: int, name: str) -> CalendarException:
    return CalendarException(day=dt.date(y, m, d), description=name, field="Off", lab="Off")


#: Default exceptions (Off for all groups). Re-check against each year's proclamation.
DEFAULT_EXCEPTIONS: tuple[CalendarException, ...] = (
    _holiday(2026, 11, 30, "Bonifacio Day"),
    _holiday(2026, 12, 8, "Feast of the Immaculate Conception"),
    _holiday(2026, 12, 25, "Christmas Day"),
    _holiday(2026, 12, 30, "Rizal Day"),
    _holiday(2027, 1, 1, "New Year's Day"),
    _holiday(2027, 3, 25, "Maundy Thursday"),
    _holiday(2027, 3, 26, "Good Friday"),
    _holiday(2027, 4, 9, "Araw ng Kagitingan"),
    _holiday(2027, 5, 1, "Labor Day"),
)


def _check_unique_exception_dates(exceptions: tuple[CalendarException, ...]) -> None:
    seen: set[dt.date] = set()
    for ex in exceptions:
        if ex.day in seen:
            raise ValueError(f"exception date {ex.day} is listed twice")
        seen.add(ex.day)


# --- settings ---------------------------------------------------------------------------
class FieldSettings(_Model):
    hours_per_day: PosFloat = 8.0
    days_per_week: DaysPerWeek = 6
    mobilization_days: NonNegFloat = 2.0
    demobilization_days: NonNegFloat = 1.0
    spt_interval_m: PosFloat = 1.5
    soil_advance_m_per_hr: PosFloat = 2.5  # excluding SPT time
    hr_per_spt: NonNegFloat = 0.33
    hr_per_ud: NonNegFloat = 0.75
    rock_coring_m_per_hr: PosFloat = 0.75
    setup_hr: NonNegFloat = 3.0
    move_hr: NonNegFloat = 2.0
    completion_hr: NonNegFloat = 2.0
    contingency_pct: NonNegFloat = 0.15  # fraction of the drilling period


class LabRates(_Model):
    """Lab settings shared by the drilling sheet and the Lab Master."""

    days_per_week: DaysPerWeek = 6  # Lab/Office calendar
    spt_per_day: PosFloat = 10.0
    ud_per_day: PosFloat = 2.0
    rock_per_day: PosFloat = 4.0
    capacity_factor: PosFloat = 1.0
    test_cycle_days: NonNegFloat = 3.0  # lab working days; 10-14 with consolidation tests


class ProjectLabSettings(LabRates):
    spt_tested_pct: Fraction = 1.0
    delivery_lag_days: NonNegInt = 1  # lab working days after the hole is finished


class ReportSettings(_Model):
    mode: Literal["calendar", "working"] = "calendar"
    period_days: NonNegInt = 30  # counted from field work complete


# --- per-project input ------------------------------------------------------------------
class BoreholeInput(_Model):
    bh_id: Annotated[str, Field(min_length=1)]
    rig: Annotated[int, Field(ge=1)]
    soil_depth_m: NonNegFloat
    rock_length_m: NonNegFloat = 0.0
    n_ud: NonNegInt = 0
    n_rock_specimens: NonNegInt = 0
    difficulty: PosFloat | None = None  # blank = 1.0

    @property
    def factor(self) -> float:
        return 1.0 if self.difficulty is None else self.difficulty


class ProjectInput(_Model):
    code: str = ""
    name: str = ""
    start_date: dt.date
    boreholes: Annotated[tuple[BoreholeInput, ...], Field(min_length=1)]
    field: FieldSettings = FieldSettings()
    lab: ProjectLabSettings = ProjectLabSettings()
    report: ReportSettings = ReportSettings()
    exceptions: tuple[CalendarException, ...] = DEFAULT_EXCEPTIONS

    @model_validator(mode="after")
    def _check(self) -> ProjectInput:
        ids = [bh.bh_id for bh in self.boreholes]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate borehole IDs: {dupes}")
        _check_unique_exception_dates(self.exceptions)
        return self

    @property
    def export_code(self) -> str:
        """LabExport project code: falls back to the project name if blank or ``[Job No.]``."""
        code = self.code.strip()
        return self.name if code in ("", JOB_NO_PLACEHOLDER) else code


# --- Lab Master input -------------------------------------------------------------------
class LabExportRow(_Model):
    """One LabExport row (columns A-N), i.e. one row of the Lab Master ``Data`` tab."""

    project_code: Annotated[str, Field(min_length=1)]
    project_name: str = ""
    field_complete: dt.date
    report_deadline: dt.date
    lab_complete_alone: dt.date
    bh_id: str
    delivered: dt.date
    spt_to_test: NonNegInt
    n_ud: NonNegInt = 0
    n_rock_specimens: NonNegInt = 0
    mobilization_start: dt.date
    drilling_start: dt.date
    drilling_complete: dt.date
    first_delivered: dt.date


Milestone = Literal[
    "mobilization_start",
    "drilling_start",
    "drilling_complete",
    "field_complete",
    "first_delivered",
    "lab_complete",
    "report_submitted",
]


class TrackerEntry(_Model):
    """Lab Master Tracker row: Done switch and actual milestone dates, keyed by project code."""

    code: Annotated[str, Field(min_length=1)]
    status: Literal["In progress", "Done"] = "In progress"
    actual: dict[Milestone, dt.date] = Field(default_factory=dict)


class MasterSettings(LabRates):
    busy_backlog: NonNegFloat = 5.0  # lab-days
    overload_backlog: NonNegFloat = 10.0  # lab-days
    tight_margin_days: int = 7  # calendar days
    # Report writing (section 8): writer-days per report = base + per borehole x boreholes, written
    # in the writing period from the day the shared lab completes the last batch to the deadline.
    report_writers: PosFloat = 1.0  # writer-days of capacity per Lab/Office working day
    report_base_days: NonNegFloat = 3.0  # writer-days per report
    report_days_per_borehole: NonNegFloat = 0.5  # writer-days per borehole
    report_busy_pct: NonNegFloat = 0.8  # writing load Busy from this share of the writers' capacity
    report_overload_pct: NonNegFloat = 1.0  # OVERLOADED above this share (1.0 = more than they can do)
    report_tight_days: NonNegInt = 2  # calendar days between report ready and deadline
    chart_start: dt.date | None = None
    exceptions: tuple[CalendarException, ...] = DEFAULT_EXCEPTIONS

    @model_validator(mode="after")
    def _check(self) -> MasterSettings:
        _check_unique_exception_dates(self.exceptions)
        return self
