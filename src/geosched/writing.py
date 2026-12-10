"""Report writing: writer workload, writing period load, and the writing queue (spec section 8).

A report can be written from the day the shared lab completes the project's last batch up to the
report deadline (the *writing period*). Its work is a fixed number of writer-days plus some per
borehole. Two results:

* **Writing load**: writer-days needed per office working day if each report is spread evenly over
  its writing period, summed over the reports being written on a day. Above the writers' capacity
  (one writer-day a day per writer) = OVERLOADED.
* **Report ready**: the reports written one after another, first come first served, at the writers'
  full capacity; compared with the deadline (LATE / TIGHT / OK).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from .calendars import WorkCalendar
from .models import MasterSettings
from .rounding import r6, xl_int, xl_roundup
from .status import load_status, margin_status


def writer_days(n_boreholes: int, settings: MasterSettings) -> float:
    """Writer-days for one report (its total work): a fixed amount plus an amount per borehole."""
    return settings.report_base_days + settings.report_days_per_borehole * n_boreholes


def load_levels(settings: MasterSettings) -> tuple[float, float]:
    """(busy, overload) writing load in writer-days per office day: a share of the writers' capacity."""
    capacity = settings.report_writers  # one writer-day per office day per writer
    return settings.report_busy_pct * capacity, settings.report_overload_pct * capacity


def period_days(lab_complete: dt.date, deadline: dt.date, office_cal: WorkCalendar) -> int:
    """Office working days from the lab-complete day to the deadline, both included (0 if none)."""
    if deadline < lab_complete:
        return 0
    return office_cal.days_through(deadline) - office_cal.days_before(lab_complete)


@dataclass(frozen=True)
class ReportJob:
    """One report to be written."""

    code: str
    lab_complete: dt.date  # shared lab: the last batch's results are ready
    n_boreholes: int
    deadline: dt.date


@dataclass(frozen=True)
class WritingRow:
    code: str
    lab_complete: dt.date  # first day of the writing period
    n_boreholes: int
    writer_days: float  # report_base_days + report_days_per_borehole * n_boreholes
    deadline: dt.date  # last day of the writing period
    period_days: int  # office working days in the writing period
    load: float | None  # writer-days per office day = writer_days / period_days (None: no days left)
    load_status: str  # OVERLOADED / Busy / OK
    available: int  # office days before lab_complete: writing can start on lab_complete
    start: float  # office-day index (first come, first served)
    finish: float  # start + writer_days / report_writers
    writing_start: dt.date
    report_ready: dt.date
    margin_days: int  # deadline - report ready (calendar days)
    status: str  # LATE / TIGHT / OK


def run_writing_queue(
    jobs: Sequence[ReportJob], settings: MasterSettings, office_cal: WorkCalendar
) -> list[WritingRow]:
    """Writing load per report, and the reports written first come, first served by lab completion
    (ties keep the given order) starting the day the lab completes."""
    busy, overload = load_levels(settings)
    avail = {id(j): office_cal.days_before(j.lab_complete) for j in jobs}
    out: list[WritingRow] = []
    prev_finish = 0.0
    for j in sorted(jobs, key=lambda j: avail[id(j)]):  # stable sort keeps the given order
        a = avail[id(j)]
        w = writer_days(j.n_boreholes, settings)
        days = period_days(j.lab_complete, j.deadline, office_cal)
        load = w / days if days else None
        if load is None:
            l_status = "OVERLOADED" if r6(w) > 0 else "OK"
        else:
            l_status = load_status(load, busy, overload) or "OK"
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
                deadline=j.deadline,
                period_days=days,
                load=load,
                load_status=l_status,
                available=a,
                start=start,
                finish=finish,
                writing_start=office_cal.date_of(first_day),
                report_ready=ready,
                margin_days=margin,
                status=margin_status(margin, settings.report_tight_days),
            )
        )
    return out


@dataclass(frozen=True)
class WritingDay:
    day: dt.date
    is_office_day: bool
    load: float  # writer-days per day needed by the reports in their writing period (0 if closed)
    reports: tuple[tuple[str, float], ...]  # (project code, its load) of those reports
    status: str  # OVERLOADED / Busy / OK / ""


def daily_writing_load(
    rows: Sequence[WritingRow],
    office_cal: WorkCalendar,
    start: dt.date,
    end: dt.date,
    busy: float,
    overload: float,
) -> list[WritingDay]:
    """Writing load on each calendar day from ``start`` to ``end``: the sum of the loads of the
    reports whose writing period includes the day (office working days only)."""
    out: list[WritingDay] = []
    d = start
    while d <= end:
        is_office = office_cal.is_working(d)
        mine: tuple[tuple[str, float], ...] = ()
        if is_office:
            mine = tuple((r.code, r.load) for r in rows
                         if r.load is not None and r.lab_complete <= d <= r.deadline)
        load = sum(x for _c, x in mine)
        out.append(WritingDay(d, is_office, load, mine, load_status(load, busy, overload)))
        d += dt.timedelta(days=1)
    return out
