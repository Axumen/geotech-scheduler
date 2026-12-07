"""Sample delivery rule (spec section 4): one delivery per borehole."""

from __future__ import annotations

import datetime as dt

from .calendars import WorkCalendar


def delivery_date(finish: dt.date, lag_days: int, lab_cal: WorkCalendar) -> dt.date:
    """``lag`` lab/office working days after the hole is finished (0 = same day), never before
    the first lab day on or after the finish date."""
    k = max(lab_cal.days_before(finish) + 1, lab_cal.days_through(finish) + lag_days)
    return lab_cal.date_of(k)


def arrival_index(delivered: dt.date, lab_cal: WorkCalendar) -> int:
    """Lab days elapsed before the delivery day: ``lab_days_before(delivered)``.

    On a lab day this equals ``lab_days_through(delivered) - 1``. A delivery dated on a non-lab
    day (possible in the Lab Master when its calendar differs from a drilling sheet's) starts
    bench work on the next lab day, never on the lab day before it (user decision, 07-Dec-26).
    """
    return lab_cal.days_before(delivered)
