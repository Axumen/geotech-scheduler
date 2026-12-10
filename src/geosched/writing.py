"""Report writing: writer workload, first-come-first-served writing queue (spec section 8).

A report can be written once the shared lab has the last batch's results: writing starts at the
earliest on the Lab/Office working day after the project's shared-lab complete date and has to
be done by the report deadline. Reports are written one after another by the office's writers.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from .calendars import WorkCalendar
from .models import MasterSettings
from .rounding import xl_int, xl_roundup
from .status import margin_status


def writer_days(n_boreholes: int, settings: MasterSettings) -> float:
    """Writer-days for one report: a fixed amount plus an amount per borehole."""
    return settings.report_base_days + settings.report_days_per_borehole * n_boreholes


@dataclass(frozen=True)
class ReportJob:
    """One report waiting to be written."""

    code: str
    lab_complete: dt.date  # shared lab: the last batch's results are ready
    n_boreholes: int
    deadline: dt.date


@dataclass(frozen=True)
class WritingRow:
    code: str
    lab_complete: dt.date
    n_boreholes: int
    writer_days: float  # report_base_days + report_days_per_borehole * n_boreholes
    available: int  # office days through lab_complete; writing can start on the next one
    start: float  # office-day index
    finish: float  # start + writer_days / report_writers
    writing_start: dt.date
    report_ready: dt.date
    deadline: dt.date
    margin_days: int  # deadline - report ready (calendar days)
    status: str  # LATE / TIGHT / OK


def run_writing_queue(
    jobs: Sequence[ReportJob], settings: MasterSettings, office_cal: WorkCalendar
) -> list[WritingRow]:
    """Write reports first come, first served by lab completion; ties keep the given order."""
    avail = {id(j): office_cal.days_through(j.lab_complete) for j in jobs}
    out: list[WritingRow] = []
    prev_finish = 0.0
    for j in sorted(jobs, key=lambda j: avail[id(j)]):  # stable sort keeps the given order
        a = avail[id(j)]
        w = writer_days(j.n_boreholes, settings)
        start = max(a, prev_finish)
        finish = start + w / settings.report_writers
        prev_finish = finish
        first_day = xl_int(start) + 1
        ready = office_cal.date_of(max(xl_roundup(finish), first_day))
        margin = (j.deadline - ready).days
        out.append(
            WritingRow(
                code=j.code,
                lab_complete=j.lab_complete,
                n_boreholes=j.n_boreholes,
                writer_days=w,
                available=a,
                start=start,
                finish=finish,
                writing_start=office_cal.date_of(first_day),
                report_ready=ready,
                deadline=j.deadline,
                margin_days=margin,
                status=margin_status(margin, settings.report_tight_days),
            )
        )
    return out


def writing_deliveries(rows: Sequence[WritingRow], office_cal: WorkCalendar) -> list[tuple[dt.date, float]]:
    """``(date, writer-days)`` arriving on each report's first possible writing day (for the backlog)."""
    return [(office_cal.date_of(r.available + 1), r.writer_days) for r in rows]
