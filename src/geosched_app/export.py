"""Export results to an Excel workbook (values only)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from geosched.master import MILESTONE_LABELS

from .service import WorkspaceResult

DATE_FORMAT = "dd-mmm-yy"
HEADER_FILL = PatternFill("solid", fgColor="F3F3F3")
STATUS_FILL = {
    "OK": "E3F6E6", "TIGHT": "FFF1CC", "Busy": "FFF1CC", "LATE": "FDE2E2", "OVERLOADED": "FDE2E2",
}


def _sheet(wb: Workbook, title: str, headers: list[str], rows: list[list],
           status_col: int | tuple[int, ...] | None = None):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        ws.append(row)
    for r in ws.iter_rows(min_row=2):
        for cell in r:
            if isinstance(cell.value, dt.date):
                cell.number_format = DATE_FORMAT
            elif isinstance(cell.value, float):
                cell.number_format = "0.00"
        for col in (status_col,) if isinstance(status_col, int) else status_col or ():
            cell = r[col]
            if cell.value in STATUS_FILL:
                cell.fill = PatternFill("solid", fgColor=STATUS_FILL[cell.value])
    for i, header in enumerate(headers, start=1):
        values = [header] + [row[i - 1] for row in rows]
        width = max(len(v.strftime("%d-%b-%y")) if isinstance(v, dt.date) else len(str(v if v is not None else ""))
                    for v in values)
        ws.column_dimensions[get_column_letter(i)].width = min(48, width + 2)
    ws.freeze_panes = "A2"
    return ws


def export_workbook(result: WorkspaceResult, path: str | Path) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    m = result.master

    _sheet(wb, "Projects", [
        "Project code", "Project name", "Status", "Field work complete", "Lab complete (lab alone)",
        "Lab complete (shared lab)", "Delay (days)", "Report deadline", "Margin (days)", "Deadline status",
        "Report ready", "Writing status", "Note",
    ], [
        [pr.code, pr.record.name, pr.record.status,
         pr.estimate.field.field_complete if pr.estimate else None,
         pr.estimate.lab_complete if pr.estimate else None,
         load.lab_complete_shared if load else None,
         load.delay_days if load else None,
         pr.estimate.report_deadline if pr.estimate else None,
         load.margin_days if load else None,
         load.status if load else None,
         rep.report_ready if rep else None,
         rep.status if rep else None,
         pr.error or ""]
        for pr in result.projects
        for load, rep in [(result.load(pr.code), result.report(pr.code))]
    ], status_col=(9, 11))

    rows = []
    for pr in result.projects:
        if not pr.estimate:
            continue
        for b in pr.estimate.boreholes:
            s = b.schedule
            shared = result.shared_batch(pr.code, b.bh_id)
            rows.append([pr.code, b.bh_id, s.rig, round(s.days, 4), s.start_date, s.finish_date, b.delivered,
                         round(b.lab.workload, 4), b.lab.lab_start, b.lab.lab_complete,
                         shared.lab_start if shared else None, shared.lab_complete if shared else None])
    _sheet(wb, "Boreholes", [
        "Project code", "BH ID", "Rig", "Working days", "Drill start", "Drill finish", "Samples delivered",
        "Lab-days", "Lab start (alone)", "Lab complete (alone)", "Lab start (shared)", "Lab complete (shared)",
    ], rows)

    _sheet(wb, "Lab queue", [
        "Order", "Project code", "BH ID", "Samples delivered", "Lab-days", "Lab start", "Lab complete",
    ], [[i + 1, q.key[0], q.key[1], q.delivered, round(q.bench_time, 4), q.lab_start, q.lab_complete]
        for i, q in enumerate(m.queue)])

    _sheet(wb, "Weekly load", [
        "Week of", "Capacity (lab-days)", "Delivered (lab-days)", "Load (%)", "Backlog at week end", "Status",
    ], [[w.week_start, w.capacity, round(w.delivered, 4), round(w.load * 100, 1) if w.load is not None else None,
         round(w.backlog_end, 4), w.status] for w in m.weeks], status_col=5)

    _sheet(wb, "Daily backlog", [
        "Date", "Lab day", "Delivered (lab-days)", "Worked (lab-days)", "Backlog at end of day",
    ], [[d.day, "Yes" if d.is_lab_day else "No", round(d.delivered, 4), round(d.done, 4), round(d.backlog, 4)]
        for d in m.backlog])

    _sheet(wb, "Report writing", [
        "Order", "Project code", "Lab complete (shared lab)", "Report deadline", "Office days in writing period",
        "Boreholes", "Writer-days", "Writer-days per day", "Load status", "Writing start", "Report ready",
        "Margin (days)", "Ready status", "Writer-days short at the deadline",
    ], [[i + 1, w.code, w.lab_complete, w.deadline, w.period_days, w.n_boreholes, round(w.writer_days, 4),
         round(w.load, 4) if w.load is not None else None, w.load_status, w.writing_start, w.report_ready,
         w.margin_days, w.status, round(w.writer_days_short, 4)] for i, w in enumerate(m.writing)],
        status_col=(8, 12))

    _sheet(wb, "Writing load", [
        "Date", "Office day", "Writing load (writer-days per day)", "Reports in their writing period", "Status",
    ], [[d.day, "Yes" if d.is_office_day else "No", round(d.load, 4),
         ", ".join(f"{code} {load:.2f}" for code, load in d.reports), d.status]
        for d in m.writing_load], status_col=4)

    _sheet(wb, "Work on hand", [
        "Date", "Office day", "Work on hand at start of day (writer-days)", "Waiting to start (writer-days)",
        "Work on hand at end of day (writer-days)", "New reports (writer-days)",
        "Reports on hand at start of day (writer-days left, queue order)", "Check (worst report on hand)",
    ], [[d.day, "Yes" if d.is_office_day else "No", round(d.on_hand, 4), round(d.waiting, 4), round(d.end, 4),
         ", ".join(f"{code} {w:.2f}" for code, w in d.arrived),
         ", ".join(f"{code} {left:.2f}" for code, left in d.start_left), d.status]
        for d in m.writing_on_hand], status_col=7)

    _sheet(wb, "Milestones", ["Project code", "Milestone", "Calculated", "Actual", "Variance (days, + = late)"], [
        [r.code, MILESTONE_LABELS[r.milestone], r.calculated, r.actual, r.variance_days] for r in m.milestones
    ])

    if m.warnings:
        _sheet(wb, "Warnings", ["Warning"], [[w] for w in m.warnings])
    wb.save(path)
