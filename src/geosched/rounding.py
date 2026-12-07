"""Excel-compatible rounding helpers.

The spec rounds every index with ``ROUND(x, 6)`` before ``INT``/``ROUNDUP`` so float noise
(e.g. 12.000000000000002) never pushes a date one day later.

Excel's ROUND rounds halves away from zero; Python's ``round`` rounds halves to even, so
``round(6.5) == 6`` while Excel gives 7. Use :func:`excel_round` wherever the workbook uses ROUND.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal


def excel_round(x: float, digits: int = 0) -> float:
    """Excel ``ROUND(x, digits)``: halves rounded away from zero."""
    quantum = Decimal(1).scaleb(-digits)
    return float(Decimal(repr(float(x))).quantize(quantum, rounding=ROUND_HALF_UP))


def r6(x: float) -> float:
    """``ROUND(x, 6)``: strips float noise before INT / ROUNDUP."""
    return excel_round(x, 6)


def xl_int(x: float) -> int:
    """``INT(ROUND(x, 6))``: round down to the next lower integer."""
    return math.floor(r6(x))


def xl_roundup(x: float) -> int:
    """``ROUNDUP(ROUND(x, 6), 0)``: round away from zero."""
    y = r6(x)
    return math.ceil(y) if y >= 0 else math.floor(y)
