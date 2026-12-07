"""Status flags (spec section 7)."""

from __future__ import annotations

from .rounding import r6


def margin_status(margin_days: int, tight_days: int = 7) -> str:
    """Report-deadline margin: ``LATE`` if < 0, ``TIGHT`` if < ``tight_days``, else ``OK``."""
    if margin_days < 0:
        return "LATE"
    if margin_days < tight_days:
        return "TIGHT"
    return "OK"


def week_status(backlog_end: float, active: bool, busy: float = 5.0, overload: float = 10.0) -> str:
    """Weekly lab status from the week-end backlog (lab-days)."""
    b = r6(backlog_end)
    if b >= overload:
        return "OVERLOADED"
    if b >= busy:
        return "Busy"
    return "OK" if active else ""
