"""Lab dashboard, Projects, Lab queue and Settings pages."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from geosched import CalendarException

from ..workspace import ProjectRecord
from .charts import BacklogChart, GanttChart, GBar, GMarker, GRow, LegendItem, OnHandChart, writing_chart
from .common import (
    FIELD,
    FIELD_SPECS,
    INK,
    LAB,
    MASTER_SPECS,
    PROJECT_LAB_SPECS,
    QT_DATE_FMT,
    REPORT_SPECS,
    STATUS_TINT,
    WRITING,
    WRITING_SPECS,
    Col,
    KpiTile,
    error_text,
    ModelForm,
    RowsModel,
    fit_height,
    fmt_date,
    hint,
    make_table,
    section_title,
    status_rank,
    sub_title,
    writer_days_text,
    status_text,
    to_qdate,
    from_qdate,
    updated,
)
from .notes import NotesBox

if TYPE_CHECKING:
    from .main_window import MainWindow

MARK_CHOICES = ["", "Off", "Work"]


def scroll_page(parent: QWidget) -> QVBoxLayout:
    """Give ``parent`` a scrolling content column; returns the column's layout."""
    outer = QVBoxLayout(parent)
    outer.setContentsMargins(0, 0, 0, 0)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.NoFrame)
    inner = QWidget()
    scroll.setWidget(inner)
    outer.addWidget(scroll)
    lay = QVBoxLayout(inner)
    lay.setContentsMargins(24, 18, 24, 24)
    lay.setSpacing(10)
    return lay


def page_title(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("pageTitle")
    return lab


def signed(n: int | None) -> str:
    return "" if n is None else f"{n:+d}"


def flag_of(app: MainWindow, rec: ProjectRecord) -> str:
    pr = app.result.result(rec.code)
    if pr is not None and pr.error:
        return "Error"
    if rec.status == "Done":
        return "Done"
    load = app.result.load(rec.code)
    return load.status if load else ""


def project_gantt_rows(app: MainWindow) -> list[GRow]:
    rows = []
    for load in app.result.master.projects:
        est = app.result.result(load.code).estimate
        f = est.field
        rows.append(GRow(
            label=f"{load.code}  {status_text(load.status)}",
            bars=[
                GBar(f.mobilization_start, f.field_complete, FIELD,
                     f"<b>{load.code}</b> field work<br>{fmt_date(f.mobilization_start)} → {fmt_date(f.field_complete)}"
                     f"<br>{f.total_field:.2f} working days", lane=0),
                GBar(est.first_delivered, load.lab_complete_shared, LAB,
                     f"<b>{load.code}</b> lab testing (shared lab)<br>{fmt_date(est.first_delivered)} → "
                     f"{fmt_date(load.lab_complete_shared)}<br>{signed(load.delay_days)} days vs lab alone", lane=1),
            ] + writing_bars(app, load.code, lane=0),  # lane 1 ends the day writing starts
            markers=[GMarker(load.report_deadline, INK,
                             f"<b>{load.code}</b> report deadline {fmt_date(load.report_deadline)}<br>"
                             f"margin {load.margin_days} days — {status_text(load.status)}")],
        ))
    return rows


def writing_tip(code: str, w) -> str:
    """Tooltip for a report-writing bar: the writing period, its load and the report-ready date."""
    per_day = "no office day left" if w.load is None else f"{w.load:.2f} writer-days per day"
    return (f"<b>{code}</b> report writing {fmt_date(w.writing_start)} → {fmt_date(w.report_ready)}<br>"
            f"{w.writer_days:g} writer-days in {w.period_days} office days ({fmt_date(w.lab_complete)} to "
            f"{fmt_date(w.deadline)}): {per_day} — {status_text(w.load_status)}<br>"
            f"ready {w.margin_days} days before the deadline — {status_text(w.status)}")


def writing_bars(app: MainWindow, code: str, lane: int) -> list[GBar]:
    """The report-writing bar (writing start -> report ready) of an included project."""
    w = app.result.report(code)
    if w is None:
        return []
    return [GBar(w.writing_start, w.report_ready, WRITING, writing_tip(code, w), lane=lane)]


PROJECT_LEGEND = [LegendItem(FIELD, "Field work"), LegendItem(LAB, "Lab testing (shared lab)"),
                  LegendItem(WRITING, "Report writing"), LegendItem(INK, "Report deadline", "diamond")]


# --- Lab dashboard ----------------------------------------------------------------------
class DashboardPage(QWidget):
    def __init__(self, app: MainWindow) -> None:
        super().__init__()
        self.app = app
        lay = scroll_page(self)
        lay.addWidget(page_title("Lab dashboard"))
        lay.addWidget(NotesBox("dashboard"))
        self.empty = hint("No projects yet. Add one on the Projects page, or use Help ▸ Add example projects.")
        lay.addWidget(self.empty)
        tiles = QHBoxLayout()
        self.t_today = KpiTile("Backlog today")
        self.t_peak = KpiTile("Peak backlog")
        self.t_over = KpiTile("Days at overload")
        self.t_week = KpiTile("Busiest week")
        self.t_risk = KpiTile("Report deadlines at risk")
        for t in (self.t_today, self.t_peak, self.t_over, self.t_week, self.t_risk):
            tiles.addWidget(t)
        lay.addLayout(tiles)
        self.warnings = QLabel()
        self.warnings.setObjectName("warn")
        self.warnings.setWordWrap(True)
        lay.addWidget(self.warnings)

        lay.addWidget(section_title("Lab backlog"))
        lay.addWidget(hint("Bench work waiting at the end of each day, in lab-days. Shaded days: lab closed."))
        self.backlog = BacklogChart()
        lay.addWidget(self.backlog)

        lay.addWidget(section_title("Projects"))
        self.gantt = GanttChart()
        self.gantt.empty_text = "No projects in progress"
        lay.addWidget(self.gantt)

        lay.addWidget(section_title("Report deadlines"))
        self.projects_model = RowsModel([
            Col("Project", lambda r: r.code),
            Col("Name", lambda r: r.name),
            Col("Field work complete", lambda r: r.field_complete),
            Col("Lab complete (lab alone)", lambda r: r.lab_complete_alone),
            Col("Lab complete (shared lab)", lambda r: r.lab_complete_shared),
            Col("Delay", lambda r: r.delay_days, fmt=lambda v: f"{v:+d} days",
                tip="Shared lab complete − lab alone complete (calendar days)"),
            Col("Report deadline", lambda r: r.report_deadline),
            Col("Margin", lambda r: r.margin_days, fmt=lambda v: f"{v} days",
                tip="Report deadline − shared lab complete (calendar days)"),
            Col("Status", lambda r: r.status, fmt=status_text, tint=lambda r: STATUS_TINT.get(r.status),
                sort_key=status_rank),
        ])
        self.projects_table = make_table(self.projects_model, stretch_last=True)
        self.projects_table.doubleClicked.connect(
            lambda idx: self.app.open_project(self.projects_model.row_at(idx.row()).code))
        lay.addWidget(self.projects_table)

        lay.addWidget(section_title("Weekly lab load"))
        self.weeks_model = RowsModel([
            Col("Week of", lambda w: w.week_start),
            Col("Capacity", lambda w: w.capacity, fmt=lambda v: f"{v:g} lab-days"),
            Col("Delivered", lambda w: w.delivered, fmt=lambda v: f"{v:.2f} lab-days"),
            Col("Load", lambda w: w.load, fmt=lambda v: "–" if v is None else f"{v:.0%}",
                tip="Delivered ÷ capacity"),
            Col("Backlog at week end", lambda w: w.backlog_end, fmt=lambda v: f"{v:.2f} lab-days"),
            Col("Status", lambda w: w.status, fmt=status_text, tint=lambda w: STATUS_TINT.get(w.status),
                sort_key=status_rank),
        ])
        self.weeks_table = make_table(self.weeks_model, stretch_last=True)
        lay.addWidget(self.weeks_table)

        lay.addWidget(section_title("Report writing"))
        lay.addWidget(hint(
            "Each report can be written from the day the shared lab finishes the project's last batch to its "
            "report deadline (its writing period). Its work = writer-days (Settings ▸ Report writing)."))
        lay.addWidget(sub_title("Work on hand"))
        self.on_hand_hint = hint("")
        lay.addWidget(self.on_hand_hint)
        htiles = QHBoxLayout()
        self.t_h_today = KpiTile("Work on hand today")
        self.t_h_peak = KpiTile("Peak work on hand")
        self.t_h_short = KpiTile("Writer-days short")
        for t in (self.t_h_today, self.t_h_peak, self.t_h_short):
            htiles.addWidget(t)
        lay.addLayout(htiles)
        self.on_hand_chart = OnHandChart()
        lay.addWidget(self.on_hand_chart)
        lay.addWidget(sub_title("Writing load per day"))
        self.writing_hint = hint("")
        lay.addWidget(self.writing_hint)
        wtiles = QHBoxLayout()
        self.t_w_today = KpiTile("Writing load today")
        self.t_w_peak = KpiTile("Peak writing load")
        self.t_w_over = KpiTile("Days at writing overload")
        self.t_w_risk = KpiTile("Reports at risk")
        for t in (self.t_w_today, self.t_w_peak, self.t_w_over, self.t_w_risk):
            wtiles.addWidget(t)
        lay.addLayout(wtiles)
        self.writing = writing_chart()
        lay.addWidget(self.writing)
        lay.addWidget(sub_title("Reports to write"))
        self.writing_model = RowsModel([
            Col("Project", lambda w: w.code),
            Col("Lab done", lambda w: w.lab_complete,
                tip="Shared lab complete (the project's last batch): the writing period starts this day"),
            Col("Deadline", lambda w: w.deadline, tip="Report deadline: the writing period ends this day"),
            Col("Days", lambda w: w.period_days,
                tip="Office days in the writing period (lab done to deadline, both included)"),
            Col("Writer-days", lambda w: w.writer_days, fmt=lambda v: f"{v:g}",
                tip="Total work: fixed writer-days per report + writer-days per borehole × boreholes"),
            Col("Per day", lambda w: w.load, fmt=lambda v: "no days left" if v is None else f"{v:.2f}",
                sort_key=lambda v: float("inf") if v is None else v,
                tip="Writer-days needed per office day = writer-days ÷ office days"),
            Col("Load", lambda w: w.load_status, fmt=status_text, tint=lambda w: STATUS_TINT.get(w.load_status),
                sort_key=status_rank,
                tip="✕ OVERLOADED: more per day than the writers can do; ▲ Busy: close to it"),
            Col("Start", lambda w: w.writing_start,
                tip="Writing start. Reports written one after another, first come first served: the day the lab "
                    "completes, or when the writers finish the report before"),
            Col("Report ready", lambda w: w.report_ready),
            Col("Margin", lambda w: w.margin_days, fmt=lambda v: f"{v} days",
                tip="Report deadline − report ready (calendar days)"),
            Col("Ready", lambda w: w, fmt=ready_text, tint=lambda w: STATUS_TINT.get(w.status),
                sort_key=lambda w: (status_rank(w.status), w.writer_days_short),
                tip="Report ready vs deadline: ✕ LATE after it, with the writer-days not written by then "
                    "(short); ▲ TIGHT if just before"),
        ])
        self.writing_table = make_table(self.writing_model, stretch_last=True)
        self.writing_table.doubleClicked.connect(
            lambda idx: self.app.open_project(self.writing_model.row_at(idx.row()).code))
        lay.addWidget(self.writing_table)
        lay.addStretch(1)

    def refresh(self) -> None:
        m = self.app.result.master
        today = self.app.today()
        has_any = bool(self.app.ws.projects)
        self.empty.setVisible(not has_any)

        b_today = next((d.backlog for d in m.backlog if d.day == today), None)
        if b_today is None:
            self.t_today.set("–", "today is outside the queue")
        else:
            st = ("OVERLOADED" if b_today >= m.overload_backlog - 1e-6 else
                  "Busy" if b_today >= self.app.ws.settings.master.busy_backlog - 1e-6 else "OK")
            self.t_today.set(f"{b_today:.2f}", f"lab-days · {status_text(st)}", st)
        peak, peak_day = m.peak_backlog
        self.t_peak.set(f"{peak:.2f}" if peak_day else "–", f"lab-days on {fmt_date(peak_day)}" if peak_day else "")
        self.t_over.set(str(m.overload_days), f"backlog ≥ {m.overload_backlog:g} lab-days",
                        "OVERLOADED" if m.overload_days else None)
        week = m.busiest_week
        self.t_week.set(f"{week.load:.0%}" if week else "–", f"w/c {fmt_date(week.week_start)}" if week else "")
        late = sum(p.status == "LATE" for p in m.projects)
        tight = sum(p.status == "TIGHT" for p in m.projects)
        self.t_risk.set(f"{late + tight}", f"{late} LATE · {tight} TIGHT · {len(m.projects)} in progress",
                        "LATE" if late else "TIGHT" if tight else ("OK" if m.projects else None))

        warns = list(m.warnings) + [f"{pr.code}: {pr.error}" for pr in self.app.result.projects if pr.error]
        self.warnings.setText("<b>Check:</b><br>" + "<br>".join(warns))
        self.warnings.setVisible(bool(warns))

        s = self.app.ws.settings.master
        self.backlog.set_data(m.backlog, s.busy_backlog, s.overload_backlog, today)
        self.gantt.set_rows(project_gantt_rows(self.app), PROJECT_LEGEND, today)
        self.projects_model.set_rows(m.projects)
        fit_height(self.projects_table)
        self.weeks_model.set_rows(m.weeks)
        fit_height(self.weeks_table, max_rows=60)
        self._refresh_writing(today)

    def _refresh_writing(self, today: dt.date) -> None:
        m = self.app.result.master
        s = self.app.ws.settings.master
        writers = f"{s.report_writers:g} writer{'s' if s.report_writers != 1 else ''}"
        rate = f"{s.report_writers:g} writer-day{'s' if s.report_writers != 1 else ''}"
        self.on_hand_hint.setText(
            f"Writer-days still to write, with the reports written one at a time, first come first served: "
            f"{writers} take{'s' if s.report_writers == 1 else ''} off {rate} each office day. A report adds its "
            "writer-days the day the lab finishes; until its writing starts it waits at its full amount (light "
            "green). ◆ = report deadline; a red bar = writer-days not written by then. The Check strip shows the "
            "worst report on hand each day.")
        self.writing_hint.setText(
            "Writing load = writer-days needed per office day if each report is spread evenly over its "
            f"writing period, added up for the reports being written that day. {writers} can do {rate} a day: "
            f"above {m.writing_overload:g} is ✕ OVERLOADED, from {m.writing_busy:g} ▲ Busy. Shaded days: office "
            "closed.")
        self._refresh_on_hand(today)
        day = next((d for d in m.writing_load if d.day == today), None)
        if day is None:
            self.t_w_today.set("–", "today is outside the period")
        else:
            self.t_w_today.set(f"{day.load:.2f}", f"writer-days per day · {status_text(day.status or 'OK')}",
                               day.status or "OK")
        peak, peak_day = m.writing_peak
        self.t_w_peak.set(f"{peak:.2f}" if peak_day else "–",
                          f"writer-days per day on {fmt_date(peak_day)}" if peak_day else "")
        self.t_w_over.set(str(m.writing_overload_days), f"load above {m.writing_overload:.2f} writer-days per day",
                          "OVERLOADED" if m.writing_overload_days else None)
        over = sum(w.load_status == "OVERLOADED" for w in m.writing)
        late = sum(w.status == "LATE" for w in m.writing)
        tight = sum(w.status == "TIGHT" for w in m.writing)
        risk = sum(w.load_status == "OVERLOADED" or w.status in ("LATE", "TIGHT") for w in m.writing)
        self.t_w_risk.set(str(risk), f"{over} overloaded · {late} LATE · {tight} TIGHT",
                          "LATE" if over or late else "TIGHT" if tight else ("OK" if m.writing else None))
        self.writing.set_data(m.writing_load, m.writing_busy, m.writing_overload, today)
        self.writing_model.set_rows(m.writing)
        fit_height(self.writing_table)

    def _refresh_on_hand(self, today: dt.date) -> None:
        m = self.app.result.master
        day = m.on_hand(today)
        if day is None:
            self.t_h_today.set("–", "today is outside the period")
        elif day.on_hand <= 0:
            self.t_h_today.set("0", "writer-days · nothing to write")
        else:
            done = max(m.report(c).report_ready for c in day.reports)
            self.t_h_today.set(writer_days_text(day.on_hand),
                               f"writer-days · all written {fmt_date(done)} · {status_text(day.status)}", day.status)
        peak, peak_day = m.on_hand_peak
        self.t_h_peak.set(writer_days_text(peak) if peak_day else "–",
                          f"writer-days on {fmt_date(peak_day)}" if peak_day else "")
        short = [w for w in m.writing if w.writer_days_short > 0]
        if short:
            names = ", ".join(f"{w.code} {writer_days_text(w.writer_days_short)}" for w in short[:2])
            more = f" +{len(short) - 2} more" if len(short) > 2 else ""
            self.t_h_short.set(writer_days_text(m.writer_days_short), f"✕ {names}{more}", "LATE")
        else:
            self.t_h_short.set("0", "✓ every report written by its deadline" if m.writing else "",
                               "OK" if m.writing else None)
        self.t_h_short.setToolTip("Writer-days not written by the reports' deadlines, with the reports written "
                                  "one at a time at the writers' standard rate")
        self.on_hand_chart.set_data(m.writing_on_hand, m.writing, today)


def ready_text(w) -> str:
    """Ready status of a report, with the writer-days not written by its deadline when LATE."""
    short = f" · {writer_days_text(w.writer_days_short)} short" if w.writer_days_short > 0 else ""
    return status_text(w.status) + short


# --- Projects ---------------------------------------------------------------------------
class NewProjectDialog(QDialog):
    def __init__(self, parent, today: dt.date) -> None:
        super().__init__(parent)
        self.setWindowTitle("New project")
        form = QFormLayout(self)
        self.code = QLineEdit()
        self.code.setPlaceholderText("e.g. GEO-27-001")
        self.name = QLineEdit()
        self.start = QDateEdit(to_qdate(today))
        self.start.setCalendarPopup(True)
        self.start.setDisplayFormat(QT_DATE_FMT)
        self.n_bh = QSpinBox()
        self.n_bh.setRange(1, 300)
        self.n_rigs = QSpinBox()
        self.n_rigs.setRange(1, 30)
        form.addRow("Project code", self.code)
        form.addRow("Project name", self.name)
        form.addRow("Start date", self.start)
        form.addRow("Number of boreholes", self.n_bh)
        form.addRow("Number of rigs", self.n_rigs)
        form.addRow(hint("Boreholes start at 30 m soil each, shared across the rigs in turn; edit them next."))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


class ProjectsPage(QWidget):
    def __init__(self, app: MainWindow) -> None:
        super().__init__()
        self.app = app
        lay = scroll_page(self)
        lay.addWidget(page_title("Projects"))
        lay.addWidget(NotesBox("projects"))
        bar = QHBoxLayout()
        self.b_new = QPushButton("New project…")
        self.b_open = QPushButton("Open")
        self.b_dup = QPushButton("Duplicate")
        self.b_del = QPushButton("Delete…")
        self.show_done = QCheckBox("Show Done projects")
        self.show_done.setChecked(True)
        for w in (self.b_new, self.b_open, self.b_dup, self.b_del):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.show_done)
        lay.addLayout(bar)

        def est(rec):
            pr = self.app.result.result(rec.code)
            return pr.estimate if pr else None

        def load(rec):
            return self.app.result.load(rec.code)

        def rep(rec):
            return self.app.result.report(rec.code)

        def set_status(rec, v):
            rec.status = v
            return rec

        self.model = RowsModel([
            Col("Code", lambda r: r.code),
            Col("Name", lambda r: r.name),
            Col("Status", lambda r: r.status, set_status, kind="choice", choices=["In progress", "Done"],
                tip="Done = taken out of the lab queue, backlog and dashboard"),
            Col("Start", lambda r: r.start_date),
            Col("Boreholes", lambda r: len(r.boreholes)),
            Col("Field work complete", lambda r: est(r).field.field_complete if est(r) else None),
            Col("Lab complete (lab alone)", lambda r: est(r).lab_complete if est(r) else None),
            Col("Lab complete (shared lab)", lambda r: load(r).lab_complete_shared if load(r) else None),
            Col("Report deadline", lambda r: est(r).report_deadline if est(r) else None),
            Col("Margin", lambda r: load(r).margin_days if load(r) else None,
                fmt=lambda v: "" if v is None else f"{v} days",
                tip="Report deadline − shared lab complete (calendar days)"),
            Col("Flag", lambda r: flag_of(self.app, r), fmt=status_text,
                tint=lambda r: STATUS_TINT.get(flag_of(self.app, r)), sort_key=status_rank),
            Col("Report ready", rep, fmt=lambda w: f"{fmt_date(w.report_ready)}  {status_text(w.status)}" if w else "",
                tint=lambda r: STATUS_TINT.get(rep(r).status) if rep(r) else None,
                sort_key=lambda w: w.report_ready if w else None,
                tip="Report writing finished (Settings ▸ Report writing), and its status against the deadline: "
                    "✕ LATE after it, ▲ TIGHT if only a day or two before"),
        ])
        self.model.edited.connect(lambda _r: self.app.changed())
        self.model.error.connect(self.app.show_error)
        self.table = make_table(self.model, stretch_last=True)
        self.table.doubleClicked.connect(self._double_clicked)
        lay.addWidget(self.table, 1)

        self.b_new.clicked.connect(self.new_project)
        self.b_open.clicked.connect(lambda: self._with_selected(self.app.open_project))
        self.b_dup.clicked.connect(lambda: self._with_selected(self.duplicate))
        self.b_del.clicked.connect(lambda: self._with_selected(self.delete))
        self.show_done.toggled.connect(lambda _v: self.refresh())

    def refresh(self) -> None:
        rows = [r for r in self.app.ws.projects if self.show_done.isChecked() or r.status != "Done"]
        self.model.set_rows(rows)

    def _selected(self) -> ProjectRecord | None:
        idx = self.table.currentIndex()
        return self.model.row_at(idx.row()) if idx.isValid() else None

    def _with_selected(self, fn) -> None:
        rec = self._selected()
        if rec is None:
            self.app.show_error("Select a project first")
            return
        fn(rec.code)

    def _double_clicked(self, idx) -> None:
        if not self.model.cols[idx.column()].editable:
            self.app.open_project(self.model.row_at(idx.row()).code)

    def new_project(self) -> None:
        dlg = NewProjectDialog(self, self.app.today())
        while dlg.exec() == QDialog.Accepted:
            try:
                rec = self.app.ws.new_project(dlg.code.text(), dlg.name.text(), from_qdate(dlg.start.date()),
                                              dlg.n_bh.value(), dlg.n_rigs.value())
            except ValueError as exc:
                QMessageBox.warning(self, "New project", str(exc))
                continue
            self.app.changed()
            self.app.open_project(rec.code)
            return

    def duplicate(self, code: str) -> None:
        copy = self.app.ws.duplicate_project(code)
        self.app.changed()
        self.app.open_project(copy.code)

    def delete(self, code: str) -> None:
        answer = QMessageBox.question(
            self, "Delete project",
            f"Delete {code} and all its data?\n\nTo keep the record but take it out of the lab queue, "
            "set its status to Done instead.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self.app.ws.delete_project(code)
            self.app.changed()


# --- Lab queue --------------------------------------------------------------------------
class QueuePage(QWidget):
    def __init__(self, app: MainWindow) -> None:
        super().__init__()
        self.app = app
        lay = scroll_page(self)
        lay.addWidget(page_title("Lab queue"))
        lay.addWidget(NotesBox("queue"))
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Show"))
        self.filter = QComboBox()
        self.filter.setMinimumWidth(180)
        bar.addWidget(self.filter)
        bar.addStretch(1)
        lay.addLayout(bar)

        def load(row):
            return self.app.result.load(row[1].key[0])

        self.model = RowsModel([
            Col("#", lambda r: r[0] + 1),
            Col("Project", lambda r: r[1].key[0]),
            Col("BH", lambda r: r[1].key[1]),
            Col("Samples delivered", lambda r: r[1].delivered),
            Col("Bench time", lambda r: r[1].bench_time, fmt=lambda v: f"{v:.2f} lab-days"),
            Col("Waiting", lambda r: (r[1].lab_start - r[1].delivered).days, fmt=lambda v: f"{v} days",
                tip="Calendar days from delivery to the start of bench work"),
            Col("Lab start", lambda r: r[1].lab_start),
            Col("Lab complete", lambda r: r[1].lab_complete),
            Col("Report deadline", lambda r: load(r).report_deadline if load(r) else None),
            Col("Project status", lambda r: load(r).status if load(r) else "", fmt=status_text,
                tint=lambda r: STATUS_TINT.get(load(r).status) if load(r) else None),
        ])
        self.table = make_table(self.model, stretch_last=True)
        self.table.doubleClicked.connect(lambda idx: self.app.open_project(self.model.row_at(idx.row())[1].key[0]))
        lay.addWidget(self.table, 1)
        self.filter.currentIndexChanged.connect(lambda _i: self._fill())

    def refresh(self) -> None:
        current = self.filter.currentData()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItem("All projects", None)
        for p in self.app.result.master.projects:
            self.filter.addItem(p.code, p.code)
        i = self.filter.findData(current)
        self.filter.setCurrentIndex(max(0, i))
        self.filter.blockSignals(False)
        self._fill()

    def _fill(self) -> None:
        code = self.filter.currentData()
        rows = [(i, q) for i, q in enumerate(self.app.result.master.queue) if code is None or q.key[0] == code]
        self.model.set_rows(rows)


# --- exceptions table (shared by Settings and the project page) --------------------------
def exception_columns() -> list[Col]:
    def mark(v: str) -> str | None:
        return v or None

    return [
        Col("Date", lambda e: e.day, lambda e, v: updated(e, day=v), kind="date"),
        Col("Description", lambda e: e.description, lambda e, v: updated(e, description=v)),
        Col("Field", lambda e: e.field or "", lambda e, v: updated(e, field=mark(v)), kind="choice",
            choices=MARK_CHOICES, tip="Off = no drilling that day; Work = drilling on a normal rest day"),
        Col("Lab/Office", lambda e: e.lab or "", lambda e, v: updated(e, lab=mark(v)), kind="choice",
            choices=MARK_CHOICES, tip="Off = lab/office closed; Work = lab/office open on a normal rest day"),
        Col("Day", lambda e: e.day.strftime("%A")),
    ]


def next_free_day(rows: list[CalendarException], start: dt.date) -> dt.date:
    used = {e.day for e in rows}
    day = start
    while day in used:
        day += dt.timedelta(days=1)
    return day


def settings_columns(parent_layout, on_change, on_error) -> dict[str, ModelForm]:
    """Field, Lab and Report settings, one under the other, each input with its note beside it
    (like the workbooks' Inputs sheet). Returns the forms by key."""
    forms = {}
    for key, title, specs in (("field", "Field", FIELD_SPECS), ("lab", "Lab", PROJECT_LAB_SPECS),
                              ("report", "Report", REPORT_SPECS)):
        g = QGroupBox(title)
        gl = QVBoxLayout(g)
        form = ModelForm(specs, notes=key)
        form.changed.connect(lambda m, k=key: on_change(k, m))
        form.error.connect(on_error)
        gl.addWidget(form)
        parent_layout.addWidget(g)
        forms[key] = form
    return forms


# --- Settings ---------------------------------------------------------------------------
class SettingsPage(QWidget):
    def __init__(self, app: MainWindow) -> None:
        super().__init__()
        self.app = app
        lay = scroll_page(self)
        lay.addWidget(page_title("Settings"))
        lay.addWidget(NotesBox("settings"))

        box = QGroupBox("Data file")
        bl = QVBoxLayout(box)
        self.path_label = QLabel()
        self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.path_label.setWordWrap(True)
        bl.addWidget(self.path_label)
        bl.addWidget(hint("Your projects and settings are kept in this file, not inside the program, so a newer "
                          "GeoSched.exe opens them as they are. Changes are saved straight away. Before the first "
                          "save of each session the previous file is copied into the backups folder next to it "
                          "(the newest 30 copies are kept). Keep the file somewhere that is backed up, such as a "
                          "OneDrive folder."))
        row = QHBoxLayout()
        buttons = [
            ("Show in folder", self.app.show_data_folder),
            ("Open another data file…", self.app.open_file),
            ("Save data file as…", self.app.save_as),
            ("Save a backup copy…", self.app.save_backup_copy),
        ]
        self.file_buttons = {}
        for text, slot in buttons:
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
            self.file_buttons[text] = b
        row.addStretch(1)
        bl.addLayout(row)
        lay.addWidget(box)

        box = QGroupBox("Holidays and exceptions")
        bl = QVBoxLayout(box)
        bl.addWidget(hint("Used by every project and by the lab queue. Off = non-working day, Work = working "
                          "day on a normal rest day, blank = normal week."))
        self.hol_model = RowsModel(exception_columns())
        self.hol_model.edited.connect(lambda _r: self._holidays_edited())
        self.hol_model.error.connect(self.app.show_error)
        self.hol_table = make_table(self.hol_model, stretch_last=True)
        bl.addWidget(self.hol_table)
        row = QHBoxLayout()
        b_add = QPushButton("Add date")
        b_del = QPushButton("Remove selected")
        b_add.clicked.connect(self._add_holiday)
        b_del.clicked.connect(self._remove_holiday)
        row.addWidget(b_add)
        row.addWidget(b_del)
        row.addStretch(1)
        bl.addLayout(row)
        lay.addWidget(box)

        box = QGroupBox("Lab queue (Lab Master)")
        bl = QVBoxLayout(box)
        bl.addWidget(hint("Settings of the shared lab queue. Lab/Office days per week should match the projects' "
                          "setting, or deliveries can land on days the lab is closed."))
        self.master_form = ModelForm(MASTER_SPECS, notes="master")
        self.master_form.changed.connect(lambda m: self._set_master(MASTER_SPECS, m))
        self.master_form.error.connect(self.app.show_error)
        bl.addWidget(self.master_form)
        lay.addWidget(box)

        box = QGroupBox("Report writing (all projects)")
        bl = QVBoxLayout(box)
        bl.addWidget(hint("Writer-days per report (its total work) = fixed writer-days + writer-days per borehole "
                          "× boreholes. The writing period runs from the day the shared lab completes a project's "
                          "last batch to its report deadline; writer-days ÷ office days in it = writing load per "
                          "day. The writers' capacity is one writer-day a day per writer."))
        self.writing_form = ModelForm(WRITING_SPECS, notes="master")
        self.writing_form.changed.connect(lambda m: self._set_master(WRITING_SPECS, m))
        self.writing_form.error.connect(self.app.show_error)
        bl.addWidget(self.writing_form)
        lay.addWidget(box)

        box = QGroupBox("Defaults for new projects")
        bl = QVBoxLayout(box)
        bl.addWidget(hint("Changing these does not change existing projects. To apply them to a project, open it "
                          "and use Settings ▸ Reset to defaults."))
        self.def_forms = settings_columns(bl, self._set, self.app.show_error)
        lay.addWidget(box)
        lay.addStretch(1)

    def _set(self, key: str, model) -> None:
        setattr(self.app.ws.settings, key, model)
        self.app.changed()

    def _set_master(self, specs, model) -> None:
        """Two forms edit the Lab Master settings; each changes only its own fields."""
        new = self.app.ws.settings.master.model_copy(update={sp.name: getattr(model, sp.name) for sp in specs})
        self.master_form.model = self.writing_form.model = new
        self._set("master", new)

    def refresh(self) -> None:
        self.path_label.setText(str(self.app.path) if self.app.path else
                                "Not saved to a file — use File ▸ Save data file as…")
        self.file_buttons["Show in folder"].setEnabled(self.app.path is not None)
        s = self.app.ws.settings
        self.hol_model.set_rows(s.holidays)
        fit_height(self.hol_table, max_rows=25)
        self.master_form.set_model(s.master)
        self.writing_form.set_model(s.master)
        for key, form in self.def_forms.items():
            form.set_model(getattr(s, key))

    def _holidays_edited(self) -> None:
        try:
            self.app.ws.settings.holidays = sorted(self.hol_model.rows, key=lambda e: e.day)
        except ValueError as exc:
            self.app.show_error(error_text(exc))
        self.app.changed()

    def _add_holiday(self) -> None:
        rows = list(self.app.ws.settings.holidays)
        rows.append(CalendarException(day=next_free_day(rows, self.app.today()), description="New holiday",
                                      field="Off", lab="Off"))
        self.app.ws.settings.holidays = sorted(rows, key=lambda e: e.day)
        self.app.changed()

    def _remove_holiday(self) -> None:
        idx = self.hol_table.currentIndex()
        if not idx.isValid():
            self.app.show_error("Select a date first")
            return
        day = self.hol_model.row_at(idx.row()).day
        self.app.ws.settings.holidays = [e for e in self.app.ws.settings.holidays if e.day != day]
        self.app.changed()
