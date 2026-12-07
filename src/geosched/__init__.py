"""Calculation engine for geotechnical drilling completion-time estimates and the shared lab queue.

Pure Python, no UI or database. The Excel workbooks are the specification; see CLAUDE.md.
"""

from .calendars import WorkCalendar, group_calendar
from .estimate import BoreholeRow, ProjectEstimate, estimate_project
from .master import MasterResult, ProjectLoad, run_lab_master
from .models import (
    DEFAULT_EXCEPTIONS,
    BoreholeInput,
    CalendarException,
    FieldSettings,
    LabExportRow,
    LabRates,
    MasterSettings,
    ProjectInput,
    ProjectLabSettings,
    ReportSettings,
    TrackerEntry,
)

__all__ = [
    "DEFAULT_EXCEPTIONS",
    "BoreholeInput",
    "BoreholeRow",
    "CalendarException",
    "FieldSettings",
    "LabExportRow",
    "LabRates",
    "MasterResult",
    "MasterSettings",
    "ProjectEstimate",
    "ProjectInput",
    "ProjectLabSettings",
    "ProjectLoad",
    "ReportSettings",
    "TrackerEntry",
    "WorkCalendar",
    "estimate_project",
    "group_calendar",
    "run_lab_master",
]
