"""Per-project drilling completion-time estimate (the drilling workbook, "lab alone")."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .calendars import group_calendar
from .delivery import arrival_index, delivery_date
from .drilling import BoreholeSchedule, FieldSummary, field_summary, schedule_boreholes
from .lab import Batch, QueuedBatch, run_queue, workload
from .models import LabExportRow, ProjectInput
from .report import report_deadline
from .rounding import excel_round


@dataclass(frozen=True)
class BoreholeRow:
    """Everything calculated for one borehole (drilling, delivery, lab-alone queue)."""

    schedule: BoreholeSchedule
    delivered: dt.date
    arrival: int  # lab days elapsed before the delivery day
    spt_tested: float  # nSPT * pct, un-rounded (the drilling sheet does not round it)
    lab: QueuedBatch

    @property
    def bh_id(self) -> str:
        return self.schedule.bh_id


@dataclass(frozen=True)
class ProjectEstimate:
    project: ProjectInput
    field: FieldSummary
    boreholes: tuple[BoreholeRow, ...]  # listed order
    lab_queue: tuple[QueuedBatch, ...]  # queue (FIFO) order; key = bh_id
    lab_workload: float  # lab-days
    lab_complete: dt.date  # lab alone: latest batch result
    first_delivered: dt.date
    report_deadline: dt.date

    def borehole(self, bh_id: str) -> BoreholeRow:
        for row in self.boreholes:
            if row.bh_id == bh_id:
                return row
        raise KeyError(bh_id)

    def lab_export(self) -> list[LabExportRow]:
        """LabExport rows (columns A-N) for pasting into the Lab Master ``Data`` tab."""
        p = self.project
        bh_by_id = {bh.bh_id: bh for bh in p.boreholes}
        return [
            LabExportRow(
                project_code=p.export_code,
                project_name=p.name,
                field_complete=self.field.field_complete,
                report_deadline=self.report_deadline,
                lab_complete_alone=self.lab_complete,
                bh_id=row.bh_id,
                delivered=row.delivered,
                spt_to_test=int(excel_round(row.spt_tested, 0)),
                n_ud=bh_by_id[row.bh_id].n_ud,
                n_rock_specimens=bh_by_id[row.bh_id].n_rock_specimens,
                mobilization_start=self.field.mobilization_start,
                drilling_start=self.field.drilling_start,
                drilling_complete=self.field.drilling_complete,
                first_delivered=self.first_delivered,
            )
            for row in self.boreholes
        ]


def estimate_project(p: ProjectInput) -> ProjectEstimate:
    field_cal = group_calendar(p.start_date, p.field.days_per_week, p.exceptions, "Field")
    lab_cal = group_calendar(p.start_date, p.lab.days_per_week, p.exceptions, "Lab/Office")

    schedules = schedule_boreholes(p.boreholes, p.field, field_cal)
    summary = field_summary(schedules, p.field, field_cal)

    batches: list[Batch] = []
    staged: list[tuple[BoreholeSchedule, dt.date, int, float]] = []
    for bh, s in zip(p.boreholes, schedules, strict=True):
        delivered = delivery_date(s.finish_date, p.lab.delivery_lag_days, lab_cal)
        arrival = arrival_index(delivered, lab_cal)
        spt_tested = s.duration.n_spt * p.lab.spt_tested_pct
        wl = workload(spt_tested, bh.n_ud, bh.n_rock_specimens, p.lab)
        batches.append(Batch(key=bh.bh_id, delivered=delivered, arrival=arrival, workload=wl))
        staged.append((s, delivered, arrival, spt_tested))

    queue = run_queue(batches, p.lab, lab_cal)
    by_key = {q.key: q for q in queue}
    rows = tuple(
        BoreholeRow(schedule=s, delivered=d, arrival=a, spt_tested=st, lab=by_key[s.bh_id])
        for s, d, a, st in staged
    )
    return ProjectEstimate(
        project=p,
        field=summary,
        boreholes=rows,
        lab_queue=tuple(queue),
        lab_workload=sum(b.workload for b in batches),
        lab_complete=max(q.lab_complete for q in queue),
        first_delivered=min(r.delivered for r in rows),
        report_deadline=report_deadline(summary.field_complete, p.report, lab_cal),
    )
