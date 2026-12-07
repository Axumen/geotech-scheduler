"""Report deadline, counted from field work complete (spec section 6)."""

from __future__ import annotations

import datetime as dt

from .calendars import WorkCalendar
from .models import ReportSettings

_SUNDAY = 7


def report_deadline(field_complete: dt.date, report: ReportSettings, lab_cal: WorkCalendar) -> dt.date:
    """The office uses the Lab/Office calendar in both modes."""
    if report.mode == "working":
        return lab_cal.date_of(lab_cal.days_through(field_complete) + report.period_days)
    return calendar_day_deadline(field_complete, report.period_days, lab_cal)


def calendar_day_deadline(field_complete: dt.date, n_days: int, lab_cal: WorkCalendar) -> dt.date:
    """N calendar days, +1 for every Lab/Office ``Off`` exception date inside the period.

    Equivalent to the workbook's cumulative count of calendar days that are not Off dates:
    the deadline is the first date whose count reaches ``count(field_complete) + N``, never
    before ``field_complete``. A Sunday deadline rolls to the next Lab/Office working day, even
    when Sunday is itself a Lab/Office working day (7-day week or Sunday = Work; user decision,
    07-Dec-26). Saturday deadlines stay.
    """
    d = field_complete
    counted = 0
    while counted < n_days:
        d += dt.timedelta(days=1)
        if not lab_cal.is_off_exception(d):
            counted += 1
    if d.isoweekday() == _SUNDAY:
        d = lab_cal.next_working_after(d)
    return d
