"""Lab workload, first-come-first-served queue, daily backlog and weekly load (spec 5 and 7)."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Hashable, Iterable, Sequence
from dataclasses import dataclass

from .calendars import WorkCalendar
from .models import LabRates
from .rounding import r6, xl_int, xl_roundup
from .status import week_status


def workload(spt_to_test: float, n_ud: float, n_rock: float, rates: LabRates) -> float:
    """Lab-days of bench work at capacity factor 1.0."""
    return spt_to_test / rates.spt_per_day + n_ud / rates.ud_per_day + n_rock / rates.rock_per_day


# --- FIFO queue -------------------------------------------------------------------------
@dataclass(frozen=True)
class Batch:
    """One delivery waiting for the lab. ``key`` identifies it (e.g. ``(code, bh_id)``)."""

    key: Hashable
    delivered: dt.date
    arrival: int  # lab days elapsed before the delivery day
    workload: float  # lab-days at factor 1.0


@dataclass(frozen=True)
class QueuedBatch:
    key: Hashable
    delivered: dt.date
    arrival: int
    workload: float
    bench_time: float  # workload / capacity factor
    bench_start: float  # lab-day index
    bench_finish: float
    results: float  # bench_finish + test cycle time
    lab_start: dt.date
    lab_complete: dt.date


def run_queue(batches: Sequence[Batch], rates: LabRates, lab_cal: WorkCalendar) -> list[QueuedBatch]:
    """First come, first served. Sorted by arrival index; ties keep the given order."""
    out: list[QueuedBatch] = []
    prev_finish = 0.0
    for b in sorted(batches, key=lambda b: b.arrival):  # stable sort keeps listed order
        bench_time = b.workload / rates.capacity_factor
        start = max(b.arrival, prev_finish)
        finish = start + bench_time
        results = finish + rates.test_cycle_days
        prev_finish = finish
        first_day = xl_int(start) + 1
        out.append(
            QueuedBatch(
                key=b.key,
                delivered=b.delivered,
                arrival=b.arrival,
                workload=b.workload,
                bench_time=bench_time,
                bench_start=start,
                bench_finish=finish,
                results=results,
                lab_start=lab_cal.date_of(first_day),
                lab_complete=lab_cal.date_of(max(xl_roundup(results), first_day)),
            )
        )
    return out


# --- daily backlog ----------------------------------------------------------------------
@dataclass(frozen=True)
class BacklogDay:
    day: dt.date
    is_lab_day: bool
    delivered: float  # E_d: lab-days (workload / factor) delivered on this date
    capacity: float  # cap_d: 1 on lab days (writers, for report writing), else 0
    done: float  # MIN(B_{d-1} + E_d, cap_d)
    backlog: float  # B_d at the end of the day


def daily_backlog(
    deliveries: Iterable[tuple[dt.date, float]],
    lab_cal: WorkCalendar,
    start: dt.date,
    end: dt.date | None = None,
    capacity: float = 1.0,
) -> list[BacklogDay]:
    """``B_d = MAX(0, B_{d-1} + E_d - cap_d)`` from ``start``.

    Runs to ``end`` or, if later, until the backlog has cleared after the last delivery.
    ``deliveries`` are ``(date, lab-days)`` pairs with the capacity factor already applied.
    ``capacity`` is cleared per working day (1 lab-day for the lab; the number of writers for
    report writing).
    """
    per_day: dict[dt.date, float] = defaultdict(float)
    for d, e in deliveries:
        if d < start:
            raise ValueError(f"delivery on {d} is before the backlog start {start}")
        per_day[d] += e
    last_delivery = max(per_day, default=start)
    out: list[BacklogDay] = []
    prev = 0.0
    d = start
    while True:
        e = per_day.get(d, 0.0)
        is_lab = lab_cal.is_working(d)
        cap = capacity if is_lab else 0.0
        backlog = max(0.0, prev + e - cap)
        out.append(BacklogDay(d, is_lab, e, cap, min(prev + e, cap), backlog))
        prev = backlog
        if d >= last_delivery and (end is None or d >= end) and r6(backlog) <= 0:
            break
        d += dt.timedelta(days=1)
    return out


# --- weekly load ------------------------------------------------------------------------
@dataclass(frozen=True)
class WeekLoad:
    week_start: dt.date  # Monday
    capacity: float  # lab-days available
    delivered: float  # lab-days delivered
    done: float
    load: float | None  # delivered / capacity (None if no capacity)
    backlog_end: float  # backlog at the end of the week's last day
    status: str  # OVERLOADED / Busy / OK / ""


def weekly_load(days: Sequence[BacklogDay], busy: float, overload: float) -> list[WeekLoad]:
    """Group a backlog series (starting on a Monday) into Monday-Sunday weeks."""
    weeks: list[WeekLoad] = []
    for i in range(0, len(days), 7):
        chunk = days[i : i + 7]
        cap = sum(x.capacity for x in chunk)
        delivered = sum(x.delivered for x in chunk)
        done = sum(x.done for x in chunk)
        backlog_end = chunk[-1].backlog
        active = r6(delivered) > 0 or r6(done) > 0 or r6(backlog_end) > 0
        weeks.append(
            WeekLoad(
                week_start=chunk[0].day,
                capacity=cap,
                delivered=delivered,
                done=done,
                load=delivered / cap if cap else None,
                backlog_end=backlog_end,
                status=week_status(backlog_end, active, busy, overload),
            )
        )
    return weeks
