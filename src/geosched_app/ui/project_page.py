"""One project: inputs, borehole table, schedule Gantt, settings, calendar exceptions, milestones."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from geosched import BoreholeInput, CalendarException
from geosched.master import MILESTONE_LABELS

from .charts import GanttChart, GBar, GMarker, GRow, LegendItem
from .common import (
    FIELD,
    FIELD_LIGHT,
    INK,
    LAB,
    QT_DATE_FMT,
    STATUS_TINT,
    WRITING,
    WRITING_LIGHT,
    Col,
    KpiTile,
    RowsModel,
    error_text,
    fit_height,
    fmt_date,
    from_qdate,
    make_table,
    parse_date,
    status_text,
    writer_days_text,
    to_qdate,
    updated,
)
from .notes import NotesBox
from .pages import exception_columns, next_free_day, scroll_page, settings_columns, signed

if TYPE_CHECKING:
    from .main_window import MainWindow

# Milestone row -> key of ProjectRecord.actual
ACTUAL_KEY = {"lab_complete_shared": "lab_complete", "lab_complete_alone": "lab_complete",
              "report": "report_submitted"}


def _opt_factor(text: str) -> float | None:
    text = str(text).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"'{text}' is not a number") from None


class ProjectPage(QWidget):
    def __init__(self, app: MainWindow) -> None:
        super().__init__()
        self.app = app
        self.code: str | None = None
        self.calc: dict[str, tuple] = {}
        lay = scroll_page(self)

        top = QHBoxLayout()
        back = QPushButton("◀  Projects")
        back.clicked.connect(lambda: self.app.show_page(1))
        top.addWidget(back)
        self.title = QLabel()
        self.title.setObjectName("pageTitle")
        top.addWidget(self.title, 1)
        lay.addLayout(top)

        ident = QHBoxLayout()
        self.e_code = QLineEdit()
        self.e_code.setMaximumWidth(160)
        self.e_name = QLineEdit()
        self.e_start = QDateEdit()
        self.e_start.setCalendarPopup(True)
        self.e_start.setDisplayFormat(QT_DATE_FMT)
        self.e_status = QComboBox()
        self.e_status.addItems(["In progress", "Done"])
        for label, w in (("Code", self.e_code), ("Name", self.e_name), ("Start date", self.e_start),
                         ("Status", self.e_status)):
            ident.addWidget(QLabel(label))
            ident.addWidget(w, 1 if w is self.e_name else 0)
        lay.addLayout(ident)
        self.e_code.editingFinished.connect(self._rename)
        self.e_name.editingFinished.connect(self._set_name)
        self.e_start.dateChanged.connect(self._set_start)
        self.e_status.currentTextChanged.connect(self._set_status)

        self.banner = QLabel()
        self.banner.setObjectName("banner")
        self.banner.setWordWrap(True)
        lay.addWidget(self.banner)

        tiles = QHBoxLayout()
        self.t_field = KpiTile("Field work complete")
        self.t_shared = KpiTile("Lab complete (shared lab)")
        self.t_margin = KpiTile("Margin")
        self.t_wload = KpiTile("Writing load")
        self.t_ready = KpiTile("Report ready")
        self.t_report = KpiTile("Report deadline")
        for t in (self.t_field, self.t_shared, self.t_margin, self.t_wload, self.t_ready, self.t_report):
            tiles.addWidget(t)
        lay.addLayout(tiles)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._boreholes_tab(), "Boreholes")
        self.tabs.addTab(self._schedule_tab(), "Schedule")
        self.tabs.addTab(self._settings_tab(), "Settings")
        self.tabs.addTab(self._exceptions_tab(), "Calendar exceptions")
        self.tabs.addTab(self._milestones_tab(), "Milestones")
        self.tabs.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.tabs.currentChanged.connect(self._fit_tabs)
        self._fit_tabs(0)
        lay.addWidget(self.tabs)
        lay.addStretch(1)

    def _fit_tabs(self, current: int) -> None:
        for i in range(self.tabs.count()):
            policy = QSizePolicy.Preferred if i == current else QSizePolicy.Ignored
            self.tabs.widget(i).setSizePolicy(policy, policy)
        self.tabs.updateGeometry()

    # --- helpers ------------------------------------------------------------------------
    @property
    def rec(self):
        return self.app.ws.project(self.code)

    def open(self, code: str) -> None:
        if code != self.code:  # a sorted view keeps its sort, but not an order held for another project
            for model in (self.bh_model, self.ex_model, self.ms_model):
                model.release()
        self.code = code
        self.tabs.setCurrentIndex(0)
        self.refresh()

    # --- tabs ---------------------------------------------------------------------------
    def _boreholes_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(NotesBox("project.boreholes"))

        def num(name, **kw):
            return lambda bh, v: updated(bh, **{name: v})

        def calc(i):
            return lambda bh: self.calc[bh.bh_id][i] if bh.bh_id in self.calc else None

        self.bh_model = RowsModel([
            Col("BH ID", lambda b: b.bh_id, num("bh_id")),
            Col("Rig", lambda b: b.rig, num("rig"), kind="int", minimum=1, maximum=99),
            Col("Soil (m)", lambda b: b.soil_depth_m, num("soil_depth_m"), kind="float", maximum=1000),
            Col("Rock (m)", lambda b: b.rock_length_m, num("rock_length_m"), kind="float", maximum=1000),
            Col("UD samples", lambda b: b.n_ud, num("n_ud"), kind="int", maximum=1000),
            Col("Rock specimens", lambda b: b.n_rock_specimens, num("n_rock_specimens"), kind="int", maximum=1000),
            Col("f", lambda b: b.difficulty, lambda b, v: updated(b, difficulty=_opt_factor(v)), kind="optfloat",
                tip="Difficulty factor; blank = 1.0"),
            Col("Working days", calc(0), decimals=2),
            Col("Drill start", calc(1)),
            Col("Drill finish", calc(2)),
            Col("Samples delivered", calc(3)),
            Col("Lab-days", calc(4), decimals=2, tip="Bench workload at capacity factor 1.0"),
            Col("Lab start", calc(5), tip="Shared lab if the project is in progress, else lab alone"),
            Col("Lab complete (alone)", calc(6)),
            Col("Lab complete (shared)", calc(7)),
        ])
        self.bh_model.edited.connect(lambda _r: self._boreholes_edited())
        self.bh_model.error.connect(self.app.show_error)
        self.bh_table = make_table(self.bh_model, stretch_last=True)
        lay.addWidget(self.bh_table)
        row = QHBoxLayout()
        self.move_buttons = []
        for text, fn in (("Add borehole", self._add_bh), ("Remove selected", self._remove_bh),
                         ("Move up", lambda: self._move_bh(-1)), ("Move down", lambda: self._move_bh(1))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
            if text.startswith("Move"):
                self.move_buttons.append(b)
        self.bh_model.sorted_changed.connect(self._bh_sorted)
        row.addStretch(1)
        self.bh_totals = QLabel()
        row.addWidget(self.bh_totals)
        lay.addLayout(row)
        lay.addStretch(1)
        return w

    def _schedule_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(NotesBox("project.schedule"))
        self.gantt = GanttChart()
        lay.addWidget(self.gantt)
        self.phase_model = RowsModel([
            Col("Phase", lambda r: r[0]),
            Col("From", lambda r: r[1]),
            Col("To", lambda r: r[2]),
            Col("Working days", lambda r: r[3],
                fmt=lambda v: "" if v is None else str(v) if isinstance(v, int) else f"{v:.2f}"),
        ])
        self.phase_table = make_table(self.phase_model)
        lay.addWidget(self.phase_table)
        lay.addStretch(1)
        return w

    def _settings_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(NotesBox("project.settings"))
        self.forms = settings_columns(lay, self._set_setting, self.app.show_error)
        reset = QPushButton("Reset to defaults…")
        reset.clicked.connect(self._reset_settings)
        row = QHBoxLayout()
        row.addWidget(reset)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def _exceptions_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(NotesBox("project.exceptions"))
        self.ex_model = RowsModel(exception_columns())
        self.ex_model.edited.connect(lambda _r: self._exceptions_edited())
        self.ex_model.error.connect(self.app.show_error)
        self.ex_table = make_table(self.ex_model, stretch_last=True)
        lay.addWidget(self.ex_table)
        row = QHBoxLayout()
        b_add = QPushButton("Add date")
        b_del = QPushButton("Remove selected")
        b_add.clicked.connect(self._add_exception)
        b_del.clicked.connect(self._remove_exception)
        row.addWidget(b_add)
        row.addWidget(b_del)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return w

    def _milestones_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(NotesBox("project.milestones"))

        def set_actual(m, v):
            day = parse_date(v)
            key = ACTUAL_KEY.get(m.milestone, m.milestone)
            if day is None:
                self.rec.actual.pop(key, None)
            else:
                self.rec.actual[key] = day
            return m

        def variance(v):
            if v is None:
                return ""
            return "on time" if v == 0 else f"{v:+d} days ({'late' if v > 0 else 'early'})"

        self.ms_model = RowsModel([
            Col("Milestone", lambda m: MILESTONE_LABELS[m.milestone]),
            Col("Calculated", lambda m: m.calculated),
            Col("Actual", lambda m: m.actual, set_actual, kind="optdate", width=120),
            Col("Variance", lambda m: m.variance_days, fmt=variance,
                tint=lambda m: None if not m.variance_days else STATUS_TINT["TIGHT" if m.variance_days > 0 else "OK"]),
        ])
        self.ms_model.edited.connect(lambda _r: self.app.changed())
        self.ms_model.error.connect(self.app.show_error)
        self.ms_table = make_table(self.ms_model, stretch_last=True)
        lay.addWidget(self.ms_table)
        lay.addStretch(1)
        return w

    # --- refresh ------------------------------------------------------------------------
    def refresh(self) -> None:
        if self.code is None or not self.app.ws.has_code(self.code):
            return
        rec = self.rec
        pr = self.app.result.result(rec.code)
        est = pr.estimate if pr else None
        load = self.app.result.load(rec.code)

        self.title.setText(f"{rec.code}  ·  {rec.name}" if rec.name else rec.code)
        for w, setter in ((self.e_code, lambda: self.e_code.setText(rec.code)),
                          (self.e_name, lambda: self.e_name.setText(rec.name)),
                          (self.e_start, lambda: self.e_start.setDate(to_qdate(rec.start_date))),
                          (self.e_status, lambda: self.e_status.setCurrentText(rec.status))):
            w.blockSignals(True)
            setter()
            w.blockSignals(False)

        notes = []
        if pr and pr.error:
            notes.append(f"<b>Can't calculate this project:</b> {pr.error}")
        if rec.status == "Done":
            notes.append("This project is <b>Done</b>: it is not in the lab queue, so shared-lab dates are blank.")
        self.banner.setText("<br>".join(notes))
        self.banner.setVisible(bool(notes))

        if est:
            f = est.field
            self.t_field.set(fmt_date(f.field_complete), f"{f.field_complete:%a} · {f.total_field:.2f} working days")
            r = rec.report
            self.t_report.set(fmt_date(est.report_deadline),
                              f"{r.period_days} {'calendar' if r.mode == 'calendar' else 'working'} days after field")
        else:
            for t in (self.t_field, self.t_report):
                t.set("–")
        if load:
            self.t_shared.set(fmt_date(load.lab_complete_shared),
                              f"alone {fmt_date(est.lab_complete)} · {signed(load.delay_days)} days")
            self.t_shared.setToolTip(f"Lab alone (as if the lab had no other work): {fmt_date(est.lab_complete)}, "
                                     f"{est.lab_workload:.2f} lab-days of bench work")
            self.t_margin.set(f"{load.margin_days} days", f"for the report · {status_text(load.status)}", load.status)
            self.t_margin.setToolTip("Report deadline − shared lab complete (calendar days)")
        else:
            self.t_shared.set("–", f"lab alone {fmt_date(est.lab_complete)}" if est else "")
            self.t_margin.set("–")
        wr = self.app.result.report(rec.code)
        if wr:
            per_day = "–" if wr.load is None else f"{wr.load:.2f}"
            self.t_wload.set(per_day, f"writer-days a day · {status_text(wr.load_status)}", wr.load_status)
            self.t_wload.setToolTip(f"{wr.writer_days:g} writer-days in {wr.period_days} office days, "
                                    f"{fmt_date(wr.lab_complete)} to {fmt_date(wr.deadline)}")
            spare = (f"{writer_days_text(wr.writer_days_short)} writer-days short" if wr.writer_days_short > 0
                     else f"{wr.margin_days} days spare")
            self.t_ready.set(fmt_date(wr.report_ready), f"{spare} · {status_text(wr.status)}", wr.status)
            self.t_ready.setToolTip(f"Report writing {fmt_date(wr.writing_start)} → {fmt_date(wr.report_ready)} "
                                    "(reports written one after another, first come first served)")
        else:
            for t in (self.t_wload, self.t_ready):
                t.set("–", "not in the lab queue" if rec.status == "Done" else "")

        # borehole table
        self.calc = {}
        if est:
            for b in est.boreholes:
                s = b.schedule
                shared = self.app.result.shared_batch(rec.code, b.bh_id)
                self.calc[b.bh_id] = (s.days, s.start_date, s.finish_date, b.delivered, b.lab.workload,
                                      shared.lab_start if shared else b.lab.lab_start, b.lab.lab_complete,
                                      shared.lab_complete if shared else None)
        self.bh_model.set_rows(rec.boreholes)
        fit_height(self.bh_table)
        n_rigs = len({b.rig for b in rec.boreholes})
        soil = sum(b.soil_depth_m for b in rec.boreholes)
        rock = sum(b.rock_length_m for b in rec.boreholes)
        self.bh_totals.setText(f"{len(rec.boreholes)} boreholes · {n_rigs} rig{'s' * (n_rigs != 1)} · "
                               f"{soil:g} m soil · {rock:g} m rock")

        self._refresh_schedule(est, load)
        for key, form in self.forms.items():
            form.set_model(getattr(rec, key))
        self.ex_model.set_rows(rec.exceptions)
        fit_height(self.ex_table, max_rows=20)
        self.ms_model.set_rows(self.app.result.milestones(rec.code))
        fit_height(self.ms_table)

    def _refresh_schedule(self, est, load) -> None:
        today = self.app.today()
        if not est:
            self.gantt.set_rows([], [], today)
            self.phase_model.set_rows([])
            return
        f = est.field
        rows = [GRow("Field work", [GBar(f.mobilization_start, f.field_complete, FIELD_LIGHT,
                                         f"Field work {fmt_date(f.mobilization_start)} → {fmt_date(f.field_complete)}"
                                         f"<br>{f.total_field:.2f} working days incl. mobilization, contingency "
                                         "and demobilization")], bold=True)]
        for b in est.boreholes:
            s = b.schedule
            shared = self.app.result.shared_batch(self.code, b.bh_id)
            lab_start = shared.lab_start if shared else b.lab.lab_start
            lab_end = shared.lab_complete if shared else b.lab.lab_complete
            which = "shared lab" if shared else "lab alone"
            rows.append(GRow(f"{s.bh_id}  ·  rig {s.rig}", bars=[
                GBar(s.start_date, s.finish_date, FIELD,
                     f"<b>{s.bh_id}</b> drilling (rig {s.rig})<br>{fmt_date(s.start_date)} → "
                     f"{fmt_date(s.finish_date)}<br>{s.days:.2f} working days", lane=0),
                GBar(lab_start, lab_end, LAB,
                     f"<b>{s.bh_id}</b> lab testing ({which})<br>{fmt_date(lab_start)} → {fmt_date(lab_end)}"
                     f"<br>{b.lab.workload:.2f} lab-days of bench work", lane=1),
            ], markers=[GMarker(b.delivered, INK, f"<b>{s.bh_id}</b> samples delivered {fmt_date(b.delivered)}",
                                "triangle", lane=1)]))
        if f.contingency_days > 0:
            rows.append(GRow("Contingency", [GBar(f.contingency_start, f.contingency_end, FIELD_LIGHT,
                                                  f"Weather/standby contingency<br>{f.contingency_days:.2f} working days")]))
        rows.append(GRow("Demobilization", [GBar(f.demobilization_start, f.field_complete, FIELD_LIGHT,
                                                 f"Demobilization<br>{f.demobilization_days:.2f} working days")]))
        wr = self.app.result.report(self.code)
        if wr:
            per_day = "no office day left" if wr.load is None else f"{wr.load:.2f} writer-days a day"
            rows.append(GRow("Report writing", [
                GBar(wr.lab_complete, max(wr.deadline, wr.lab_complete), WRITING_LIGHT,
                     f"Writing period {fmt_date(wr.lab_complete)} → {fmt_date(wr.deadline)}<br>{wr.writer_days:g} "
                     f"writer-days in {wr.period_days} office days: {per_day} — {status_text(wr.load_status)}",
                     lane=0),
                GBar(wr.writing_start, wr.report_ready, WRITING,
                     f"Report writing {fmt_date(wr.writing_start)} → {fmt_date(wr.report_ready)}<br>"
                     "reports written one after another, first come first served<br>"
                     f"ready {wr.margin_days} days before the deadline — {status_text(wr.status)}", lane=1),
            ]))
        rows.append(GRow("Report deadline", markers=[GMarker(est.report_deadline, INK,
                                                             f"Report deadline {fmt_date(est.report_deadline)}")],
                         bold=True))
        legend = [LegendItem(FIELD, "Drilling"), LegendItem(FIELD_LIGHT, "Other field work"),
                  LegendItem(LAB, "Lab testing"), LegendItem(WRITING_LIGHT, "Writing period"),
                  LegendItem(WRITING, "Report writing"),
                  LegendItem(INK, "Samples delivered", "triangle"),
                  LegendItem(INK, "Report deadline", "diamond")]
        self.gantt.set_rows(rows, legend, today)

        shared_end = load.lab_complete_shared if load else None
        self.phase_model.set_rows([
            ("Mobilization", f.mobilization_start, None, f.mobilization_days),
            ("Drilling (longest rig)", f.drilling_start, f.drilling_complete, f.drilling_period),
            ("Contingency", f.contingency_start if f.contingency_days else None,
             f.contingency_end if f.contingency_days else None, f.contingency_days),
            ("Demobilization", f.demobilization_start, f.field_complete, f.demobilization_days),
            ("Total field work", f.mobilization_start, f.field_complete, f.total_field),
            ("Samples to lab", est.first_delivered, max(b.delivered for b in est.boreholes), None),
            ("Lab testing (lab alone)", min(b.lab.lab_start for b in est.boreholes), est.lab_complete, None),
            ("Lab testing (shared lab)", None, shared_end, None),
            ("Writing period (office days)", wr.lab_complete if wr else None, wr.deadline if wr else None,
             wr.period_days if wr else None),
            (f"Report writing ({wr.writer_days:g} writer-days)" if wr else "Report writing",
             wr.writing_start if wr else None, wr.report_ready if wr else None, None),
            ("Report deadline", None, est.report_deadline, None),
        ])
        fit_height(self.phase_table)

    # --- edits --------------------------------------------------------------------------
    def _rename(self) -> None:
        new = self.e_code.text()
        try:
            self.app.ws.rename_project(self.code, new)
        except ValueError as exc:
            self.app.show_error(str(exc))
            self.e_code.setText(self.code)
            return
        if new.strip() != self.code:
            self.code = new.strip()
            self.app.changed()

    def _set_name(self) -> None:
        if self.e_name.text() != self.rec.name:
            self.rec.name = self.e_name.text()
            self.app.changed()

    def _set_start(self, qdate) -> None:
        self.rec.start_date = from_qdate(qdate)
        self.app.changed()

    def _set_status(self, text: str) -> None:
        self.rec.status = text
        self.app.changed()

    def _set_setting(self, key: str, model) -> None:
        setattr(self.rec, key, model)
        self.app.changed()

    def _reset_settings(self) -> None:
        answer = QMessageBox.question(self, "Reset to defaults",
                                      "Replace this project's field, lab and report settings with the defaults "
                                      "from the Settings page?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            s = self.app.ws.settings
            self.rec.field, self.rec.lab, self.rec.report = s.field, s.lab, s.report
            self.app.changed()

    def _boreholes_edited(self) -> None:
        self.rec.boreholes = list(self.bh_model.rows)
        self.app.changed()

    def _selected_row(self, table) -> int | None:
        """Data row of the selected row (the view may be sorted)."""
        idx = table.currentIndex()
        return table.model().source_row(idx.row()) if idx.isValid() else None

    def _add_bh(self) -> None:
        bhs = self.rec.boreholes
        ids = {b.bh_id for b in bhs}
        n = len(bhs) + 1
        while f"BH-{n}" in ids:
            n += 1
        last = bhs[-1] if bhs else None
        new = BoreholeInput(bh_id=f"BH-{n}", rig=last.rig if last else 1,
                            soil_depth_m=last.soil_depth_m if last else 30.0)
        self.rec.boreholes = bhs + [new]
        self.app.changed()
        self.bh_table.selectRow(self.bh_model.view_row(len(self.rec.boreholes) - 1))

    def _remove_bh(self) -> None:
        i = self._selected_row(self.bh_table)
        if i is None:
            self.app.show_error("Select a borehole first")
            return
        bhs = list(self.rec.boreholes)
        del bhs[i]
        self.rec.boreholes = bhs
        self.app.changed()

    def _move_bh(self, step: int) -> None:
        if self.bh_model.is_sorted:  # the buttons are disabled then; moving a sorted view means nothing
            return
        i = self._selected_row(self.bh_table)
        bhs = list(self.rec.boreholes)
        if i is None or not 0 <= i + step < len(bhs):
            return
        bhs[i], bhs[i + step] = bhs[i + step], bhs[i]
        self.rec.boreholes = bhs
        self.app.changed()
        self.bh_table.selectRow(self.bh_model.view_row(i + step))

    def _bh_sorted(self, on: bool) -> None:
        for b in self.move_buttons:
            b.setEnabled(not on)
            b.setToolTip("The table is sorted by a column: click that heading until the arrow goes to move "
                         "boreholes in the drilling order" if on else "Change the drilling order on this rig")

    def _exceptions_edited(self) -> None:
        try:
            self.rec.exceptions = sorted(self.ex_model.rows, key=lambda e: e.day)
        except ValueError as exc:
            self.app.show_error(error_text(exc))
        self.app.changed()

    def _add_exception(self) -> None:
        rows = list(self.rec.exceptions)
        rows.append(CalendarException(day=next_free_day(rows, max(self.rec.start_date, self.app.today())),
                                      description="Site exception", field="Off"))
        self.rec.exceptions = sorted(rows, key=lambda e: e.day)
        self.app.changed()

    def _remove_exception(self) -> None:
        i = self._selected_row(self.ex_table)
        if i is None:
            self.app.show_error("Select a date first")
            return
        day = self.ex_model.rows[i].day
        self.rec.exceptions = [e for e in self.rec.exceptions if e.day != day]
        self.app.changed()
