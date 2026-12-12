"""Hand-drawn charts (QPainter): daily bars (lab backlog, writing load), the writing work on hand and Gantt
bars. No chart library."""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .common import (
    AXIS,
    BORDER,
    GRID,
    INK,
    INK2,
    LAB,
    STATUS_INK,
    STATUS_TINT,
    SURFACE,
    WRITING,
    WRITING_DARK,
    WRITING_LIGHT,
    fmt_date,
    status_text,
    writer_days_text,
)

ONE_DAY = dt.timedelta(days=1)


def nice_step(span: float, target: int = 5) -> float:
    raw = max(span, 1e-9) / target
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _bar_path(rect: QRectF, radius: float, top_only: bool) -> QPainterPath:
    """Rounded data end(s); with ``top_only`` the bottom stays square on the baseline."""
    path = QPainterPath()
    r = min(radius, rect.width() / 2, rect.height() / 2)
    path.addRoundedRect(rect, r, r)
    if top_only and rect.height() > r:
        square = QPainterPath()
        square.addRect(QRectF(rect.left(), rect.bottom() - r, rect.width(), r))
        path = path.united(square)
    return path


class _Chart(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.small = QFont(self.font())
        self.small.setPointSizeF(max(7.5, self.font().pointSizeF() - 1.5))

    def _frame(self, p: QPainter) -> None:
        p.setPen(QPen(QColor(BORDER), 1))
        p.setBrush(QColor(SURFACE))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)


# --- backlog ----------------------------------------------------------------------------
class BacklogChart(_Chart):
    """One bar per calendar day: the lab backlog (lab-days of bench work waiting at the end of the day)
    by default, or another daily series such as the report-writing load (``writing_chart``)."""

    def __init__(self, parent=None, *, unit: str = "lab-days", color: str = LAB,
                 empty: str = "No samples in the lab queue", label: str = "Backlog at end of day",
                 value: Callable[[Any], float] = lambda d: d.backlog,
                 is_open: Callable[[Any], bool] = lambda d: d.is_lab_day,
                 status: Callable[[Any], str] | None = None,
                 details: Callable[[Any], list[str]] | None = None,
                 closed: str = "Lab closed (rest day or holiday)") -> None:
        super().__init__(parent)
        self.unit, self.color, self.empty, self.label, self.closed = unit, color, empty, label, closed
        self.value, self.is_open = value, is_open
        self.status_of = status or self._threshold_status
        self.details = details or (lambda d: [f"Delivered {d.delivered:.2f} · worked {d.done:.2f}"])
        self.days: list[Any] = []
        self.busy = 5.0
        self.overload = 10.0
        self.today: dt.date | None = None
        self.hover: int | None = None
        self.setFixedHeight(250)

    def _threshold_status(self, d) -> str:
        v = self.value(d)
        return "Overloaded" if v >= self.overload - 1e-6 else "Busy" if v >= self.busy - 1e-6 else ""

    def set_data(self, days: Sequence[Any], busy: float, overload: float, today: dt.date | None) -> None:
        self.days, self.busy, self.overload, self.today = list(days), busy, overload, today
        self.hover = None
        self.update()

    def _plot(self) -> QRectF:
        return QRectF(52, 30, self.width() - 52 - 64, self.height() - 30 - 34)

    def _slot(self) -> float:
        return self._plot().width() / max(1, len(self.days))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._frame(p)
        plot = self._plot()
        p.setFont(self.small)
        fm = QFontMetrics(self.small)
        if not self.days:
            p.setPen(QColor(INK2))
            p.drawText(self.rect(), Qt.AlignCenter, self.empty)
            return
        top_val = max(max(self.value(d) for d in self.days), self.overload) * 1.12
        step = nice_step(top_val)
        ymax = math.ceil(top_val / step) * step

        def y_of(v: float) -> float:
            return plot.bottom() - v / ymax * plot.height()

        slot = self._slot()
        # rest days (no lab capacity): faint band
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#f4f4f4"))
        for i, d in enumerate(self.days):
            if not self.is_open(d):
                p.drawRect(QRectF(plot.left() + i * slot, plot.top(), slot, plot.height()))
        # gridlines + y labels
        v = 0.0
        while v <= ymax + 1e-9:
            y = y_of(v)
            p.setPen(QPen(QColor(GRID), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(INK2))
            p.drawText(QRectF(0, y - 8, plot.left() - 8, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v:g}")
            v += step
        # bars (2px surface gap between neighbours, rounded top, square on the baseline)
        gap = 2 if slot >= 5 else 0
        for i, d in enumerate(self.days):
            v = self.value(d)
            if v <= 1e-9:
                continue
            x = plot.left() + i * slot + gap / 2
            rect = QRectF(x, y_of(v), max(1.0, slot - gap), plot.bottom() - y_of(v))
            color = QColor(self.color)
            if self.hover is not None and i != self.hover:
                color.setAlpha(150)
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawPath(_bar_path(rect, 4 if slot >= 8 else 1, top_only=True))
        # baseline
        p.setPen(QPen(QColor(AXIS), 1))
        p.drawLine(QPointF(plot.left(), plot.bottom()), QPointF(plot.right(), plot.bottom()))
        # thresholds, labelled at the right end (status colour + text label)
        for value, label, ink in ((self.busy, "Busy", STATUS_INK["warning"]),
                                  (self.overload, "Overload", STATUS_INK["critical"])):
            if value <= 0 or value > ymax:
                continue
            y = y_of(value)
            p.setPen(QPen(QColor(ink), 1.5, Qt.DashLine))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(INK2))
            p.drawText(QRectF(plot.right() + 6, y - 8, 60, 16), Qt.AlignLeft | Qt.AlignVCenter, f"{label} {value:g}")
        # today
        first = self.days[0].day
        if self.today and first <= self.today <= self.days[-1].day:
            x = plot.left() + ((self.today - first).days + 0.5) * slot
            p.setPen(QPen(QColor(INK), 1, Qt.DashLine))
            p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            p.setPen(QColor(INK))
            p.drawText(QRectF(x - 30, 12, 60, 14), Qt.AlignCenter, "Today")
        # x labels on Mondays, thinned to fit
        mondays = [i for i, d in enumerate(self.days) if d.day.isoweekday() == 1]
        every = max(1, math.ceil((fm.horizontalAdvance("00-Mmm") + 16) / (7 * slot)))
        p.setPen(QColor(INK2))
        for n, i in enumerate(mondays):
            if n % every:
                continue
            x = plot.left() + i * slot
            p.setPen(QPen(QColor(AXIS), 1))
            p.drawLine(QPointF(x, plot.bottom()), QPointF(x, plot.bottom() + 4))
            p.setPen(QColor(INK2))
            p.drawText(QRectF(x - 40, plot.bottom() + 6, 80, 16), Qt.AlignCenter,
                       self.days[i].day.strftime("%d-%b"))
        p.setPen(QColor(INK2))
        p.drawText(QRectF(8, 8, 200, 14), Qt.AlignLeft, self.unit)

    def _index_at(self, x: float) -> int | None:
        plot = self._plot()
        if not self.days or not plot.left() <= x <= plot.right():
            return None
        return min(len(self.days) - 1, int((x - plot.left()) / self._slot()))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = self._index_at(event.position().x())
        if i != self.hover:
            self.hover = i
            self.update()
        if i is None:
            QToolTip.hideText()
            return
        d = self.days[i]
        status = self.status_of(d)
        lines = [f"<b>{d.day:%a} {fmt_date(d.day)}</b>",
                 f"{self.label}: <b>{self.value(d):.2f}</b> {self.unit} {('— ' + status) if status else ''}",
                 *self.details(d)]
        if not self.is_open(d):
            lines.append(self.closed)
        QToolTip.showText(event.globalPosition().toPoint(), "<br>".join(lines), self)

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self.hover = None
        self.update()


def writing_chart(parent=None) -> BacklogChart:
    """Report-writing load: writer-days needed per office day by the reports in their writing period."""
    status = {"OVERLOADED": "Overloaded (more than the writers can do)", "Busy": "Busy"}
    return BacklogChart(
        parent, unit="writer-days per day", color=WRITING, empty="No reports to write",
        label="Writing load", value=lambda d: d.load, is_open=lambda d: d.is_office_day,
        status=lambda d: status.get(d.status, ""),
        details=lambda d: [f"{code}: {load:.2f}" for code, load in d.reports],
        closed="Office closed (rest day or holiday)")


# --- work on hand -----------------------------------------------------------------------
class OnHandChart(_Chart):
    """Writer-days on hand through each day (``OnHandDay``): being written (goes down 1 writer-day per office
    day per writer) and waiting to start, the total as a line, report deadlines with the writer-days not
    written by then, and a strip with the worst status of the reports on hand each day."""

    STRIP_H = 18

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.days: list[Any] = []
        self.rows: list[Any] = []  # WritingRow, queue order
        self.today: dt.date | None = None
        self.hover: int | None = None
        self.unit = "writer-days"
        self.setFixedHeight(310)

    def set_data(self, days: Sequence[Any], rows: Sequence[Any], today: dt.date | None) -> None:
        self.days, self.rows, self.today = list(days), list(rows), today
        self.hover = None
        self.update()

    def _plot(self) -> QRectF:
        return QRectF(52, 30, self.width() - 52 - 64, self.height() - 30 - 104)

    def _slot(self) -> float:
        return self._plot().width() / max(1, len(self.days))

    def _shortfalls(self) -> list[tuple[int, Any, float, float]]:
        """(day index, row, bottom, writer-days short) for reports not written by their deadline."""
        index = {d.day: i for i, d in enumerate(self.days)}
        out = []
        for r in self.rows:
            i = index.get(r.deadline)
            if i is None or r.writer_days_short <= 0:
                continue
            bottom = 0.0
            for code, left in self.days[i].end_left:  # queue order: reports ahead of it are below it
                if code == r.code:
                    break
                bottom += left
            out.append((i, r, bottom, r.writer_days_short))
        return out

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._frame(p)
        plot = self._plot()
        p.setFont(self.small)
        fm = QFontMetrics(self.small)
        if not self.days:
            p.setPen(QColor(INK2))
            p.drawText(self.rect(), Qt.AlignCenter, "No reports to write")
            return
        shortfalls = self._shortfalls()
        top_val = max([max(d.on_hand, d.end) for d in self.days] + [b + s for _i, _r, b, s in shortfalls] + [1.0])
        top_val *= 1.15
        step = nice_step(top_val)
        ymax = math.ceil(top_val / step) * step
        slot = self._slot()

        def x_of(i: float) -> float:
            return plot.left() + i * slot

        def y_of(v: float) -> float:
            return plot.bottom() - v / ymax * plot.height()

        # closed days, hovered day
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#f4f4f4"))
        for i, d in enumerate(self.days):
            if not d.is_office_day:
                p.drawRect(QRectF(x_of(i), plot.top(), slot, plot.height()))
        if self.hover is not None:
            p.setBrush(QColor(0, 0, 0, 14))
            p.drawRect(QRectF(x_of(self.hover), plot.top(), slot, plot.height()))
        # gridlines + y labels
        v = 0.0
        while v <= ymax + 1e-9:
            y = y_of(v)
            p.setPen(QPen(QColor(GRID), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(INK2))
            p.drawText(QRectF(0, y - 8, plot.left() - 8, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v:g}")
            v += step
        # areas: being written (bottom) and waiting to start (on top); the total as a line
        pts = [(x_of(i + f), total, wait) for i, d in enumerate(self.days) for f, total, wait in d.points]
        written = QPolygonF([QPointF(pts[0][0], plot.bottom())]
                            + [QPointF(x, y_of(t - w)) for x, t, w in pts]
                            + [QPointF(pts[-1][0], plot.bottom())])
        waiting = QPolygonF([QPointF(x, y_of(t)) for x, t, _w in pts]
                            + [QPointF(x, y_of(t - w)) for x, t, w in reversed(pts)])
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(WRITING))
        p.drawPolygon(written)
        p.setBrush(QColor(WRITING_LIGHT))
        p.drawPolygon(waiting)
        p.setBrush(Qt.NoBrush)
        pen = QPen(QColor(WRITING_DARK), 2)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.drawPolyline(QPolygonF([QPointF(x, y_of(t)) for x, t, _w in pts]))
        # baseline
        p.setPen(QPen(QColor(AXIS), 1))
        p.drawLine(QPointF(plot.left(), plot.bottom()), QPointF(plot.right(), plot.bottom()))
        # new reports: +writer-days above the jump
        bold = QFont(self.small)
        bold.setBold(True)
        p.setFont(bold)
        p.setPen(QColor(INK))
        for i, d in enumerate(self.days):
            if d.arrived:
                label = "+" + writer_days_text(sum(w for _c, w in d.arrived))
                p.drawText(QRectF(x_of(i) - 70, y_of(d.on_hand) - 18, 67, 14), Qt.AlignRight | Qt.AlignVCenter, label)
        # deadlines on the baseline; writer-days not written by then as a red bar on the report's part
        for r in self.rows:
            i = next((n for n, d in enumerate(self.days) if d.day == r.deadline), None)
            if i is not None:
                GanttChart._marker(p, "diamond", x_of(i + 1), plot.bottom(), INK)
        red = QColor(STATUS_INK["critical"])
        for i, r, bottom, short in shortfalls:
            x = x_of(i + 1) + 6
            y0, y1 = y_of(bottom), y_of(bottom + short)
            p.setPen(QPen(red, 3, Qt.SolidLine, Qt.FlatCap))
            p.drawLine(QPointF(x, y0), QPointF(x, y1))
            p.setPen(QPen(red, 2))
            for y in (y0, y1):
                p.drawLine(QPointF(x - 4, y), QPointF(x + 4, y))
            label = f"✕ {writer_days_text(short)} short"
            w = QFontMetrics(bold).horizontalAdvance(label) + 8
            box = QRectF(x + 6, (y0 + y1) / 2 - 8, w, 16)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 225))
            p.drawRoundedRect(box, 3, 3)
            p.setPen(QColor(INK))
            p.drawText(box, Qt.AlignCenter, label)
        p.setFont(self.small)
        # today
        first = self.days[0].day
        if self.today and first <= self.today <= self.days[-1].day:
            x = x_of((self.today - first).days + 0.5)
            p.setPen(QPen(QColor(INK), 1, Qt.DashLine))
            p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            p.setPen(QColor(INK))
            p.drawText(QRectF(x - 30, 12, 60, 14), Qt.AlignCenter, "Today")
        # x labels on Mondays, thinned to fit
        mondays = [i for i, d in enumerate(self.days) if d.day.isoweekday() == 1]
        every = max(1, math.ceil((fm.horizontalAdvance("00-Mmm") + 16) / (7 * slot)))
        for n, i in enumerate(mondays):
            if n % every:
                continue
            p.setPen(QPen(QColor(AXIS), 1))
            p.drawLine(QPointF(x_of(i), plot.bottom()), QPointF(x_of(i), plot.bottom() + 4))
            p.setPen(QColor(INK2))
            p.drawText(QRectF(x_of(i) - 40, plot.bottom() + 6, 80, 16), Qt.AlignCenter,
                       self.days[i].day.strftime("%d-%b"))
        # check strip: the worst status of the reports on hand each day
        sy = plot.bottom() + 28
        p.setPen(QColor(INK2))
        p.drawText(QRectF(0, sy, plot.left() - 8, self.STRIP_H), Qt.AlignRight | Qt.AlignVCenter, "Check")
        p.setPen(QPen(QColor(GRID), 1))
        p.setBrush(QColor("#fafafa"))
        p.drawRect(QRectF(plot.left(), sy, plot.width(), self.STRIP_H))
        i = 0
        while i < len(self.days):
            status = self.days[i].status
            j = i
            while j + 1 < len(self.days) and self.days[j + 1].status == status:
                j += 1
            if status:
                rect = QRectF(x_of(i), sy, x_of(j + 1) - x_of(i), self.STRIP_H)
                p.fillRect(rect, QColor(STATUS_TINT[status]))
                label = status_text(status)
                if rect.width() > fm.horizontalAdvance(label) + 10:
                    p.setPen(QColor(INK))
                    p.drawText(rect.adjusted(5, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, label)
            i = j + 1
        # legend
        lx, ly = plot.left(), sy + self.STRIP_H + 12
        for kind, color, label in (("line", WRITING_DARK, "Total work on hand"), ("bar", WRITING, "Being written"),
                                   ("bar", WRITING_LIGHT, "Waiting to start"), ("diamond", INK, "Report deadline"),
                                   ("short", STATUS_INK["critical"], "Writer-days short at the deadline")):
            if kind == "line":
                p.setPen(QPen(QColor(color), 2))
                p.drawLine(QPointF(lx, ly + 8), QPointF(lx + 18, ly + 8))
            elif kind == "bar":
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(color))
                p.drawRoundedRect(QRectF(lx, ly + 3, 18, 10), 3, 3)
            elif kind == "diamond":
                GanttChart._marker(p, "diamond", lx + 9, ly + 8, color)
            else:
                p.setPen(QPen(QColor(color), 3, Qt.SolidLine, Qt.FlatCap))
                p.drawLine(QPointF(lx + 9, ly + 1), QPointF(lx + 9, ly + 15))
            p.setPen(QColor(INK2))
            w = fm.horizontalAdvance(label)
            p.drawText(QRectF(lx + 24, ly, w + 4, 16), Qt.AlignLeft | Qt.AlignVCenter, label)
            lx += 24 + w + 20
        p.setPen(QColor(INK2))
        p.drawText(QRectF(8, 8, 200, 14), Qt.AlignLeft, self.unit)

    def _index_at(self, x: float) -> int | None:
        plot = self._plot()
        if not self.days or not plot.left() <= x <= plot.right():
            return None
        return min(len(self.days) - 1, int((x - plot.left()) / self._slot()))

    def tooltip(self, i: int) -> str:
        d = self.days[i]
        by_code = {r.code: r for r in self.rows}
        lines = [f"<b>{d.day:%a} {fmt_date(d.day)}</b>",
                 f"Work on hand: <b>{writer_days_text(d.on_hand)}</b> writer-days at the start of the day, "
                 f"{writer_days_text(d.end)} at the end"]
        if d.arrived:
            lines.append("New: " + ", ".join(f"{c} +{writer_days_text(w)}" for c, w in d.arrived))
        if d.start_left:
            left = list(d.start_left)
            if d.on_hand - d.waiting > 1e-9:  # the first in the queue is being written
                code, v = left.pop(0)
                lines.append(f"Being written: {code} ({writer_days_text(v)} left)")
            if left:
                lines.append("Waiting: " + ", ".join(f"{c} {writer_days_text(v)}" for c, v in left))
        if d.status:
            worst = [c for c in d.reports if by_code[c].status == d.status]
            text = {"LATE": "can't be written by the deadline", "TIGHT": "ready just before the deadline",
                    "OK": "ready in time"}[d.status]
            lines.append(f"Check: {status_text(d.status)} ({', '.join(worst)} {text})")
        for r in self.rows:
            if r.deadline == d.day:
                if r.writer_days_short > 0:
                    lines.append(f"Deadline {r.code}: ✕ {writer_days_text(r.writer_days_short)} writer-days "
                                 f"not written (ready {fmt_date(r.report_ready)})")
                else:
                    lines.append(f"Deadline {r.code}: ✓ written (ready {fmt_date(r.report_ready)})")
        if not d.is_office_day:
            lines.append("Office closed (rest day or holiday): nothing written")
        return "<br>".join(lines)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        i = self._index_at(event.position().x())
        if i != self.hover:
            self.hover = i
            self.update()
        if i is None:
            QToolTip.hideText()
            return
        QToolTip.showText(event.globalPosition().toPoint(), self.tooltip(i), self)

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self.hover = None
        self.update()


# --- Gantt ------------------------------------------------------------------------------
@dataclass
class GBar:
    start: dt.date
    end: dt.date  # inclusive
    color: str
    tip: str
    lane: int = 0


@dataclass
class GMarker:
    day: dt.date
    color: str
    tip: str
    shape: str = "diamond"  # diamond | triangle
    lane: int | None = None  # None = centred in the row


@dataclass
class GRow:
    label: str
    bars: list[GBar] = field(default_factory=list)
    markers: list[GMarker] = field(default_factory=list)
    bold: bool = False

    @property
    def lanes(self) -> int:
        return 1 + max([b.lane for b in self.bars] + [m.lane or 0 for m in self.markers] + [0])


@dataclass
class LegendItem:
    color: str
    label: str
    shape: str = "bar"  # bar | diamond | triangle | dash


class GanttChart(_Chart):
    ROW_H = 30
    HEADER_H = 38
    LEGEND_H = 30
    LABEL_W = 160

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.rows: list[GRow] = []
        self.legend: list[LegendItem] = []
        self.today: dt.date | None = None
        self._hits: list[tuple[QRectF, str]] = []
        self.empty_text = "Nothing to show"
        self._resize()

    def set_rows(self, rows: list[GRow], legend: list[LegendItem], today: dt.date | None) -> None:
        self.rows, self.legend, self.today = rows, legend, today
        self._resize()
        self.update()

    def _resize(self) -> None:
        self.setFixedHeight(self.HEADER_H + max(1, len(self.rows)) * self.ROW_H + self.LEGEND_H + 8)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(800, self.height())

    def _range(self) -> tuple[dt.date, dt.date]:
        days = [b.start for r in self.rows for b in r.bars] + [b.end for r in self.rows for b in r.bars]
        days += [m.day for r in self.rows for m in r.markers]
        return min(days) - ONE_DAY, max(days) + 2 * ONE_DAY

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self._frame(p)
        self._hits = []
        if not any(r.bars or r.markers for r in self.rows):
            p.setPen(QColor(INK2))
            p.drawText(self.rect(), Qt.AlignCenter, self.empty_text)
            return
        d0, d1 = self._range()
        left, right = self.LABEL_W, self.width() - 14
        top = self.HEADER_H
        bottom = top + len(self.rows) * self.ROW_H
        ppd = (right - left) / ((d1 - d0).days + 1)

        def x_of(d: dt.date) -> float:
            return left + (d - d0).days * ppd

        p.setFont(self.small)
        fm = QFontMetrics(self.small)
        # Sundays shaded, Monday gridlines, header labels
        day = d0
        week_label_every = max(1, math.ceil(24 / (7 * ppd)))
        week_n = 0
        while day <= d1:
            x = x_of(day)
            if day.isoweekday() == 7 and ppd >= 3:
                p.fillRect(QRectF(x, top, ppd, bottom - top), QColor("#f4f4f4"))
            if day.isoweekday() == 1:
                p.setPen(QPen(QColor(GRID), 1))
                p.drawLine(QPointF(x, top), QPointF(x, bottom))
                if week_n % week_label_every == 0:
                    p.setPen(QColor(INK2))
                    p.drawText(QRectF(x + 2, 20, 40, 14), Qt.AlignLeft | Qt.AlignVCenter, f"{day.day}")
                week_n += 1
            if day.day == 1 or day == d0:
                p.setPen(QColor(INK))
                label = day.strftime("%b %Y")
                if x_of(min(d1, (day.replace(day=28) + 4 * ONE_DAY).replace(day=1))) - x > fm.horizontalAdvance(label) + 6:
                    p.drawText(QRectF(x + 2, 4, 120, 14), Qt.AlignLeft | Qt.AlignVCenter, label)
                if day.day == 1:
                    p.setPen(QPen(QColor(AXIS), 1))
                    p.drawLine(QPointF(x, 4), QPointF(x, bottom))
            day += ONE_DAY
        # rows
        for i, row in enumerate(self.rows):
            y = top + i * self.ROW_H
            p.setPen(QPen(QColor(GRID), 1))
            p.drawLine(QPointF(8, y + self.ROW_H), QPointF(right, y + self.ROW_H))
            f = QFont(self.font())
            f.setBold(row.bold)
            p.setFont(f)
            p.setPen(QColor(INK))
            label = QFontMetrics(f).elidedText(row.label, Qt.ElideRight, self.LABEL_W - 18)
            p.drawText(QRectF(12, y, self.LABEL_W - 16, self.ROW_H), Qt.AlignLeft | Qt.AlignVCenter, label)
            lanes = row.lanes
            lane_h = (self.ROW_H - 10) / lanes
            bar_h = min(14.0, lane_h - 2)
            for b in row.bars:
                cy = y + 5 + lane_h * (b.lane + 0.5)
                rect = QRectF(x_of(b.start) + 1, cy - bar_h / 2, max(2.0, x_of(b.end + ONE_DAY) - x_of(b.start) - 2), bar_h)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(b.color))
                p.drawPath(_bar_path(rect, 4, top_only=False))
                self._hits.append((rect.adjusted(-2, -3, 2, 3), b.tip))
            for m in row.markers:
                cx = x_of(m.day) + ppd / 2
                cy = y + self.ROW_H / 2 if m.lane is None else y + 5 + lane_h * (m.lane + 0.5)
                self._marker(p, m.shape, cx, cy, m.color)
                self._hits.append((QRectF(cx - 7, cy - 7, 14, 14), m.tip))
        # today line
        if self.today and d0 <= self.today <= d1:
            x = x_of(self.today) + ppd / 2
            p.setPen(QPen(QColor(INK), 1, Qt.DashLine))
            p.drawLine(QPointF(x, top), QPointF(x, bottom))
        # legend
        p.setFont(self.small)
        x = 12.0
        ly = bottom + 10
        legend = list(self.legend)
        if self.today and d0 <= self.today <= d1:
            legend.append(LegendItem(INK, f"Today ({fmt_date(self.today)})", "dash"))
        for item in legend:
            if item.shape == "dash":
                p.setPen(QPen(QColor(item.color), 1, Qt.DashLine))
                p.drawLine(QPointF(x + 9, ly + 1), QPointF(x + 9, ly + 15))
            elif item.shape == "bar":
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(item.color))
                p.drawRoundedRect(QRectF(x, ly + 3, 18, 10), 3, 3)
            else:
                self._marker(p, item.shape, x + 9, ly + 8, item.color)
            p.setPen(QColor(INK2))
            w = fm.horizontalAdvance(item.label)
            p.drawText(QRectF(x + 24, ly, w + 4, 16), Qt.AlignLeft | Qt.AlignVCenter, item.label)
            x += 24 + w + 20

    @staticmethod
    def _marker(p: QPainter, shape: str, cx: float, cy: float, color: str) -> None:
        p.setPen(QPen(QColor(SURFACE), 2))  # surface ring where marks overlap
        p.setBrush(QColor(color))
        s = 6.5
        if shape == "triangle":
            poly = QPolygonF([QPointF(cx, cy - s), QPointF(cx + s, cy + s * 0.8), QPointF(cx - s, cy + s * 0.8)])
        else:
            poly = QPolygonF([QPointF(cx, cy - s), QPointF(cx + s, cy), QPointF(cx, cy + s), QPointF(cx - s, cy)])
        p.drawPolygon(poly)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        for rect, tip in reversed(self._hits):  # markers are drawn last, so test them first
            if rect.contains(pos):
                QToolTip.showText(event.globalPosition().toPoint(), tip, self)
                return
        QToolTip.hideText()
