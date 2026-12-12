"""Lab Master: every project's deliveries in one shared FIFO lab queue (spec section 7)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .calendars import group_calendar, monday_of
from .delivery import arrival_index
from .lab import BacklogDay, Batch, QueuedBatch, WeekLoad, daily_backlog, run_queue, weekly_load, workload
from .models import LabExportRow, MasterSettings, Milestone, TrackerEntry
from .rounding import r6
from .status import margin_status
from .writing import (
    OnHandDay,
    ReportJob,
    WritingDay,
    WritingRow,
    daily_writing_load,
    load_levels,
    run_writing_queue,
    work_on_hand,
)

#: Project-level LabExport columns; repeated on every row of a project.
_PROJECT_FIELDS = (
    "project_name",
    "field_complete",
    "report_deadline",
    "lab_complete_alone",
    "mobilization_start",
    "drilling_start",
    "drilling_complete",
    "first_delivered",
)

MILESTONE_LABELS: dict[str, str] = {
    "mobilization_start": "Mobilization start",
    "drilling_start": "Drilling start (first hole)",
    "drilling_complete": "Drilling complete (last hole)",
    "field_complete": "Field work complete",
    "first_delivered": "First samples delivered",
    "lab_complete_shared": "Lab complete (shared lab)",
    "lab_complete_alone": "Lab complete (lab alone)",
    "report": "Report deadline vs submitted",
}


@dataclass(frozen=True)
class ProjectLoad:
    code: str
    name: str
    on_tracker: bool  # False -> "No - add it" (counted as In progress)
    n_batches: int
    workload: float  # lab-days
    field_complete: dt.date
    report_deadline: dt.date
    lab_complete_alone: dt.date
    lab_complete_shared: dt.date
    delay_days: int  # shared - alone (calendar days)
    margin_days: int  # report deadline - shared (calendar days)
    status: str  # LATE / TIGHT / OK


@dataclass(frozen=True)
class MilestoneRow:
    code: str
    milestone: str  # key of MILESTONE_LABELS
    calculated: dt.date | None
    actual: dt.date | None

    @property
    def label(self) -> str:
        return MILESTONE_LABELS[self.milestone]

    @property
    def variance_days(self) -> int | None:
        """actual - calculated in calendar days (+ = late)."""
        if self.calculated is None or self.actual is None:
            return None
        return (self.actual - self.calculated).days


@dataclass(frozen=True)
class MasterResult:
    calendar_start: dt.date | None
    queue: tuple[QueuedBatch, ...]  # FIFO order; key = (project code, BH ID)
    backlog: tuple[BacklogDay, ...]
    weeks: tuple[WeekLoad, ...]
    projects: tuple[ProjectLoad, ...]  # included projects, in Data order
    milestones: tuple[MilestoneRow, ...]
    excluded_codes: tuple[str, ...]  # Done on the Tracker
    warnings: tuple[str, ...]
    overload_backlog: float
    # Report writing (spec section 8): load in each writing period, and the FIFO writing queue.
    writing: tuple[WritingRow, ...] = ()  # FIFO order
    writing_load: tuple[WritingDay, ...] = ()  # writer-days needed per day, from calendar_start
    writing_busy: float = 0.8  # writer-days per day (Busy from)
    writing_overload: float = 1.0  # writer-days per day (OVERLOADED above)
    writing_on_hand: tuple[OnHandDay, ...] = ()  # writer-days on hand per day, same days as writing_load

    @property
    def total_workload(self) -> float:
        return sum(p.workload for p in self.projects)

    @property
    def peak_backlog(self) -> tuple[float, dt.date | None]:
        """Highest end-of-day backlog and the first date it occurs."""
        best: BacklogDay | None = None
        for d in self.backlog:
            if best is None or r6(d.backlog) > r6(best.backlog):
                best = d
        return (best.backlog, best.day) if best else (0.0, None)

    @property
    def overload_days(self) -> int:
        """Calendar days whose end-of-day backlog is at or above the overload level."""
        return sum(1 for d in self.backlog if r6(d.backlog) >= self.overload_backlog)

    @property
    def busiest_week(self) -> WeekLoad | None:
        loaded = [w for w in self.weeks if w.load is not None]
        return max(loaded, key=lambda w: r6(w.load), default=None)  # first wins on ties

    @property
    def total_writer_days(self) -> float:
        return sum(w.writer_days for w in self.writing)

    @property
    def writing_peak(self) -> tuple[float, dt.date | None]:
        """Highest daily writing load (writer-days per day) and the first date it occurs."""
        best: WritingDay | None = None
        for d in self.writing_load:
            if best is None or r6(d.load) > r6(best.load):
                best = d
        return (best.load, best.day) if best and r6(best.load) > 0 else (0.0, None)

    @property
    def writing_overload_days(self) -> int:
        """Office days whose writing load is more than the writers can do (OVERLOADED)."""
        return sum(1 for d in self.writing_load if d.status == "OVERLOADED")

    @property
    def on_hand_peak(self) -> tuple[float, dt.date | None]:
        """Most writer-days on hand at the start of a day, and the first date it occurs."""
        best: OnHandDay | None = None
        for d in self.writing_on_hand:
            if best is None or r6(d.on_hand) > r6(best.on_hand):
                best = d
        return (best.on_hand, best.day) if best and r6(best.on_hand) > 0 else (0.0, None)

    @property
    def writer_days_short(self) -> float:
        """Writer-days not written by the reports' deadlines (LATE reports), all reports together."""
        return r6(sum(w.writer_days_short for w in self.writing))

    def on_hand(self, day: dt.date) -> OnHandDay | None:
        for d in self.writing_on_hand:
            if d.day == day:
                return d
        return None

    def report(self, code: str) -> WritingRow:
        for w in self.writing:
            if w.code == code:
                return w
        raise KeyError(code)

    def project(self, code: str) -> ProjectLoad:
        for p in self.projects:
            if p.code == code:
                return p
        raise KeyError(code)

    def batch(self, code: str, bh_id: str) -> QueuedBatch:
        for q in self.queue:
            if q.key == (code, bh_id):
                return q
        raise KeyError((code, bh_id))


def run_lab_master(
    rows: Sequence[LabExportRow],
    tracker: Iterable[TrackerEntry] = (),
    settings: MasterSettings | None = None,
) -> MasterResult:
    """Combine pasted LabExport rows into one shared lab queue.

    Rows keep their paste order, which breaks ties between equal arrival indices.
    Projects marked ``Done`` on the Tracker are excluded (their rows stay in the data).
    """
    settings = settings or MasterSettings()
    entries = {t.code: t for t in tracker}
    warnings: list[str] = []

    codes_in_data: list[str] = []
    first_row: dict[str, LabExportRow] = {}
    seen_keys: set[tuple[str, str]] = set()
    for r in rows:
        if r.project_code not in first_row:
            codes_in_data.append(r.project_code)
            first_row[r.project_code] = r
        else:
            ref = first_row[r.project_code]
            diff = [f for f in _PROJECT_FIELDS if getattr(r, f) != getattr(ref, f)]
            if diff:
                warnings.append(
                    f"{r.project_code} {r.bh_id}: project columns differ from the first row "
                    f"({', '.join(diff)}); the first row's values are used"
                )
        key = (r.project_code, r.bh_id)
        if key in seen_keys:
            warnings.append(f"{r.project_code} {r.bh_id}: duplicate row (pasted twice?)")
        seen_keys.add(key)

    def is_done(code: str) -> bool:
        return code in entries and entries[code].status == "Done"

    included = [r for r in rows if not is_done(r.project_code)]
    excluded = tuple(c for c in codes_in_data if is_done(c))

    queue: list[QueuedBatch] = []
    backlog: list[BacklogDay] = []
    weeks: list[WeekLoad] = []
    projects: list[ProjectLoad] = []
    writing: list[WritingRow] = []
    writing_load: list[WritingDay] = []
    writing_on_hand: list[OnHandDay] = []
    calendar_start: dt.date | None = None

    if included:
        earliest = min(r.delivered for r in included)
        if settings.chart_start is not None:
            earliest = min(earliest, settings.chart_start)
        calendar_start = monday_of(earliest)
        lab_cal = group_calendar(calendar_start, settings.days_per_week, settings.exceptions, "Lab/Office")

        batches: list[Batch] = []
        for r in included:
            if not lab_cal.is_working(r.delivered):
                warnings.append(
                    f"{r.project_code} {r.bh_id}: delivered {r.delivered} is not a Lab Master "
                    "working day; bench work starts the next lab day (check that days/week and "
                    "holidays match the drilling sheet)"
                )
            batches.append(
                Batch(
                    key=(r.project_code, r.bh_id),
                    delivered=r.delivered,
                    arrival=arrival_index(r.delivered, lab_cal),
                    workload=workload(r.spt_to_test, r.n_ud, r.n_rock_specimens, settings),
                )
            )
        queue = run_queue(batches, settings, lab_cal)

        deliveries = [(b.delivered, b.workload / settings.capacity_factor) for b in batches]
        backlog = daily_backlog(deliveries, lab_cal, calendar_start)
        week_end = monday_of(backlog[-1].day) + dt.timedelta(days=6)
        if backlog[-1].day != week_end:
            backlog = daily_backlog(deliveries, lab_cal, calendar_start, end=week_end)
        weeks = weekly_load(backlog, settings.busy_backlog, settings.overload_backlog)

        for code in codes_in_data:
            if is_done(code):
                continue
            mine = [q for q in queue if q.key[0] == code]
            ref = first_row[code]
            shared = max(q.lab_complete for q in mine)
            margin = (ref.report_deadline - shared).days
            projects.append(
                ProjectLoad(
                    code=code,
                    name=ref.project_name,
                    on_tracker=code in entries,
                    n_batches=len(mine),
                    workload=sum(q.workload for q in mine),
                    field_complete=ref.field_complete,
                    report_deadline=ref.report_deadline,
                    lab_complete_alone=ref.lab_complete_alone,
                    lab_complete_shared=shared,
                    delay_days=(shared - ref.lab_complete_alone).days,
                    margin_days=margin,
                    status=margin_status(margin, settings.tight_margin_days),
                )
            )

        # Report writing (section 8): writing period = shared lab complete .. report deadline.
        jobs = [ReportJob(p.code, p.lab_complete_shared, p.n_batches, p.report_deadline) for p in projects]
        writing = run_writing_queue(jobs, settings, lab_cal)
        last = max([calendar_start] + [w.deadline for w in writing] + [w.report_ready for w in writing])
        busy, overload = load_levels(settings)
        last_day = monday_of(last) + dt.timedelta(days=6)
        writing_load = daily_writing_load(writing, lab_cal, calendar_start, last_day, busy, overload)
        writing_on_hand = work_on_hand(writing, lab_cal, calendar_start, last_day, settings.report_writers)

    shared_by_code = {p.code: p.lab_complete_shared for p in projects}
    milestones: list[MilestoneRow] = []
    for code in codes_in_data + [c for c in entries if c not in first_row]:
        ref = first_row.get(code)
        actual: dict[Milestone, dt.date] = entries[code].actual if code in entries else {}

        def calc(attr: str) -> dt.date | None:
            return getattr(ref, attr) if ref is not None else None

        for key, calculated, act in (
            ("mobilization_start", calc("mobilization_start"), actual.get("mobilization_start")),
            ("drilling_start", calc("drilling_start"), actual.get("drilling_start")),
            ("drilling_complete", calc("drilling_complete"), actual.get("drilling_complete")),
            ("field_complete", calc("field_complete"), actual.get("field_complete")),
            ("first_delivered", calc("first_delivered"), actual.get("first_delivered")),
            ("lab_complete_shared", shared_by_code.get(code), actual.get("lab_complete")),
            ("lab_complete_alone", calc("lab_complete_alone"), actual.get("lab_complete")),
            ("report", calc("report_deadline"), actual.get("report_submitted")),
        ):
            milestones.append(MilestoneRow(code, key, calculated, act))

    return MasterResult(
        calendar_start=calendar_start,
        queue=tuple(queue),
        backlog=tuple(backlog),
        weeks=tuple(weeks),
        projects=tuple(projects),
        milestones=tuple(milestones),
        excluded_codes=excluded,
        warnings=tuple(warnings),
        overload_backlog=settings.overload_backlog,
        writing=tuple(writing),
        writing_load=tuple(writing_load),
        writing_busy=load_levels(settings)[0],
        writing_overload=load_levels(settings)[1],
        writing_on_hand=tuple(writing_on_hand),
    )
