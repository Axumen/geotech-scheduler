"""Working-day calendars (spec section 1).

A calendar has a days-per-week setting (5 = Mon-Fri, 6 = Mon-Sat, 7 = all days; weekday numbering
Mon=1 ... Sun=7) plus exception dates: ``Off`` forces a non-working day, ``Work`` forces a working
day (e.g. a Sunday). ``Date(k)`` is the k-th working day counting from the calendar's origin.

numpy's busday functions cannot express ``Work`` exceptions, hence this small class.
Holidays and exceptions only shift dates; they never change working-day totals.
"""

from __future__ import annotations

import datetime as dt
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .models import CalendarException

Group = Literal["Field", "Lab/Office"]

_ONE_DAY = dt.timedelta(days=1)


class WorkCalendar:
    """Working days counted from ``origin`` (a project start date or a Lab Master chart start)."""

    def __init__(
        self,
        origin: dt.date,
        days_per_week: int,
        off: Iterable[dt.date] = (),
        work: Iterable[dt.date] = (),
    ) -> None:
        if not 1 <= days_per_week <= 7:
            raise ValueError(f"days_per_week must be 1-7, got {days_per_week}")
        self.origin = origin
        self.days_per_week = days_per_week
        self.off = frozenset(off)
        self.work = frozenset(work)
        both = self.off & self.work
        if both:
            raise ValueError(f"dates marked both Off and Work: {sorted(both)}")
        self._days: list[dt.date] = []  # working dates >= origin, ascending
        self._scanned = origin - _ONE_DAY  # last date examined

    # --- day classification -------------------------------------------------------------
    def is_working(self, d: dt.date) -> bool:
        if d in self.off:
            return False
        if d in self.work:
            return True
        return d.isoweekday() <= self.days_per_week

    def is_off_exception(self, d: dt.date) -> bool:
        """True only for dates explicitly marked ``Off`` (not ordinary rest days)."""
        return d in self.off

    # --- lazy table of working days -----------------------------------------------------
    def _scan_to(self, d: dt.date) -> None:
        day = self._scanned
        while day < d:
            day += _ONE_DAY
            if self.is_working(day):
                self._days.append(day)
        self._scanned = max(self._scanned, d)

    def _scan_until_count(self, k: int) -> None:
        day = self._scanned
        while len(self._days) < k:
            day += _ONE_DAY
            if self.is_working(day):
                self._days.append(day)
        self._scanned = max(self._scanned, day)

    # --- spec functions -----------------------------------------------------------------
    def date_of(self, k: int) -> dt.date:
        """``Date(k)``: the k-th working day on or after the origin (k >= 1)."""
        if k < 1:
            raise ValueError(f"working-day number must be >= 1, got {k}")
        self._scan_until_count(k)
        return self._days[k - 1]

    def days_through(self, d: dt.date) -> int:
        """Number of working days from the origin up to and including ``d``."""
        if d < self.origin:
            return 0
        self._scan_to(d)
        return bisect_right(self._days, d)

    def days_before(self, d: dt.date) -> int:
        """Number of working days from the origin strictly before ``d``."""
        if d <= self.origin:
            return 0
        self._scan_to(d)
        return bisect_left(self._days, d)

    def next_working_after(self, d: dt.date) -> dt.date:
        """First working day strictly after ``d``."""
        return self.date_of(self.days_through(d) + 1)


def group_calendar(
    origin: dt.date,
    days_per_week: int,
    exceptions: Iterable[CalendarException],
    group: Group,
) -> WorkCalendar:
    """Build the ``Field`` or ``Lab/Office`` calendar from the shared exception list."""
    attr = "field" if group == "Field" else "lab"
    off: list[dt.date] = []
    work: list[dt.date] = []
    for ex in exceptions:
        mark = getattr(ex, attr)
        if mark == "Off":
            off.append(ex.day)
        elif mark == "Work":
            work.append(ex.day)
    return WorkCalendar(origin, days_per_week, off, work)


def monday_of(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.isoweekday() - 1)
