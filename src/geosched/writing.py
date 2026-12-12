"""Report writing: writer workload, writing period load, and the writing queue (spec section 8).

A report can be written from the day the shared lab completes the project's last batch up to the
report deadline (the *writing period*). Its work is a fixed number of writer-days plus some per
borehole. Two results:

* **Writing load**: writer-days needed per office working day if each report is spread evenly over
  its writing period, summed over the reports being written on a day. Above the writers' capacity
  (one writer-day a day per writer) = OVERLOADED.
* **Report ready**: the reports written one after another, first come first served, at the writers'
  full capacity; compared with the deadline (LATE / TIGHT / OK).
* **Work on hand**: writer-days still to write on each day, as the reports are written one at a time at the
  writers' standard rate (1 writer-day per office day per writer). A report adds its full writer-days the
  day the lab finishes; it only goes down while it is being written. Writer-days not written by a report's
  deadline are its *writer-days short*.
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
    writer_days_short: float = 0.0  # writer-days not yet written at the end of the deadline day (> 0 iff LATE)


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
        t_deadline = office_cal.days_through(j.deadline)  # office days up to the end of the deadline day
        short = r6(min(w, settings.report_writers * (finish - t_deadline))) if r6(finish) > t_deadline else 0.0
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
                writer_days_short=short,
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


# --- work on hand ------------------------------------------------------------------------
def writer_days_left(row: WritingRow, t: float, writers: float) -> float:
    """Writer-days of ``row`` not yet written after ``t`` office days: it is written from ``row.start`` at
    the writers' standard rate (``writers`` writer-days per office day)."""
    done = writers * min(max(t - row.start, 0.0), row.writer_days / writers)
    left = row.writer_days - done
    return left if r6(left) > 0 else 0.0


_RANK = {"OK": 1, "TIGHT": 2, "LATE": 3}


@dataclass(frozen=True)
class OnHandDay:
    day: dt.date
    is_office_day: bool
    on_hand: float  # writer-days on hand at the start of the day (the day's new reports included)
    waiting: float  # the part of on_hand whose writing has not started
    end: float  # writer-days on hand at the end of the day
    points: tuple[tuple[float, float, float], ...]  # the line through the day: (fraction of the day, on hand, waiting)
    arrived: tuple[tuple[str, float], ...]  # (project code, writer-days) of reports added this day
    start_left: tuple[tuple[str, float], ...]  # (code, writer-days left) at the start of the day, queue order
    end_left: tuple[tuple[str, float], ...]  # the same at the end of the day
    status: str  # worst ready status (LATE / TIGHT / OK) of the reports on hand at the start; "" if none

    @property
    def reports(self) -> tuple[str, ...]:
        """Project codes on hand at the start of the day, in queue order (the first is being written)."""
        return tuple(c for c, _v in self.start_left)


def work_on_hand(
    rows: Sequence[WritingRow],
    office_cal: WorkCalendar,
    start: dt.date,
    end: dt.date,
    writers: float,
) -> list[OnHandDay]:
    """Writer-days on hand on each calendar day from ``start`` to ``end`` (``rows`` in queue order).

    A report is on hand from the start of the day its shared lab completes until it is written. One report
    is written at a time, in queue order, at ``writers`` writer-days per office day; the others wait at their
    full writer-days. Nothing is written on days the office is closed."""
    rows = list(rows)
    status_of = {r.code: r.status for r in rows}

    def snapshot(t: float, day: dt.date, before: bool) -> tuple[float, float, tuple[tuple[str, float], ...]]:
        # ``before``: a report that starts exactly at ``t`` still counts as waiting
        total = wait = 0.0
        left_by: list[tuple[str, float]] = []
        for r in rows:
            if r.lab_complete > day:
                continue
            left = writer_days_left(r, t, writers)
            if left <= 0:
                continue
            total += left
            left_by.append((r.code, r6(left)))
            gap = r6(r.start - t)
            if gap > 0 or (before and gap == 0):
                wait += left
        return r6(total), r6(wait), tuple(left_by)

    out: list[OnHandDay] = []
    d = start
    while d <= end:
        k = office_cal.days_before(d)
        is_office = office_cal.is_working(d)
        if is_office:
            first = snapshot(k, d, before=False)
            points = [(0.0, first[0], first[1])]
            breaks = sorted({r6(t - k) for r in rows for t in (r.start, r.finish) if 0 < r6(t - k) < 1})
            for f in breaks:
                b, a = snapshot(k + f, d, before=True), snapshot(k + f, d, before=False)
                points.append((f, b[0], b[1]))
                if a[1] != b[1]:
                    points.append((f, a[0], a[1]))
            last = snapshot(k + 1, d, before=True)
            points.append((1.0, last[0], last[1]))
        else:
            first = last = snapshot(k, d, before=True)
            points = [(0.0, first[0], first[1]), (1.0, first[0], first[1])]
        statuses = [status_of[c] for c, _v in first[2]]
        out.append(
            OnHandDay(
                day=d,
                is_office_day=is_office,
                on_hand=first[0],
                waiting=first[1],
                end=last[0],
                points=tuple(points),
                arrived=tuple((r.code, r.writer_days) for r in rows if r.lab_complete == d),
                start_left=first[2],
                end_left=last[2],
                status=max(statuses, key=_RANK.__getitem__) if statuses else "",
            )
        )
        d += dt.timedelta(days=1)
    return out
