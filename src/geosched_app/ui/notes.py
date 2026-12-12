"""On-screen guidance, like the notes in the Excel workbooks.

* ``PAGE_NOTES``: a "Notes" panel at the top of each page and project tab (how to use it).
* ``INPUT_NOTES``: a note beside each setting, like the workbooks' Notes column next to the inputs.
* ``GUIDE_HTML``: the full user guide (Help ▸ User guide, F1).

All wording lives here so it can be reviewed and changed in one place. Help ▸ Show notes turns the
panels and input notes on and off (remembered between sessions).
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout

# --- page notes -------------------------------------------------------------------------
PAGE_NOTES: dict[str, list[str]] = {
    "dashboard": [
        "Every project with status <b>In progress</b> goes into one shared lab queue, first come, first "
        "served by delivery date. Projects set to <b>Done</b> are left out.",
        "<b>Backlog</b> = bench work delivered to the lab but not yet done, in lab-days (one lab-day = one "
        "day of the lab's normal output). Each lab working day clears one lab-day.",
        "<b>▲ Busy</b> from the busy level and <b>✕ OVERLOADED</b> from the overload level (Settings ▸ Lab "
        "queue; 5 and 10 lab-days to start with).",
        "<b>Report deadlines</b>: Margin = report deadline − shared lab complete. <b>✕ LATE</b> if the lab "
        "finishes after the deadline, <b>▲ TIGHT</b> if fewer than 7 days are left, otherwise ✓ OK. "
        "Delay = how much later the shared lab finishes than the lab would on its own.",
        "<b>Weekly lab load</b> = lab-days delivered in the week ÷ the lab's capacity that week. Over 100% "
        "means the backlog grows.",
        "<b>Report writing</b>: each report has a <b>writing period</b> from the day the shared lab finishes "
        "the project's last batch to its report deadline, and a total work of fixed writer-days plus some "
        "per borehole (Settings ▸ Report writing). <b>Writing load</b> = writer-days ÷ office days in the "
        "period, added up for the reports being written on a day. One writer can do 1 writer-day a day: "
        "more than the writers can do is ✕ OVERLOADED, from 80% of it ▲ Busy.",
        "<b>Report ready</b>: the reports written one after another, first come, first served, from the "
        "day the lab finishes; ✕ LATE if ready after the deadline, ▲ TIGHT if fewer than 2 days before.",
        "<b>Work on hand</b>: the writer-days still to write each day, with the reports written one at a "
        "time in that order at 1 writer-day per office day per writer. A report is added the day its lab "
        "finishes and waits at its full writer-days until its turn. ◆ = report deadline; a red bar = "
        "writer-days not written by then. The <b>Check</b> strip shows the worst report on hand that day.",
        "Hover over a bar for its dates. Double-click a project row to open it. A yellow <b>Check</b> box "
        "lists anything that needs a look, e.g. samples delivered on a day the lab is closed.",
        "Click a column heading to <b>sort</b> a table (again for the reverse order, a third time for "
        "the original order). Sorting only changes the view.",
    ],
    "projects": [
        "<b>New project…</b> asks for the project code, name, start date (first day of mobilization), and "
        "the number of boreholes and rigs. Then fill in the boreholes on the project page.",
        "Everything is matched by <b>project code</b>, so each project needs its own code (e.g. GEO-27-001).",
        "When a project's lab work is finished, set <b>Status</b> to <b>Done</b>: it leaves the lab queue, "
        "backlog and dashboard, and its data is kept. Delete only projects entered by mistake.",
        "<b>Duplicate</b> copies a project (boreholes, settings and exceptions, but not its actual dates) as "
        "a start for a similar job.",
        "When samples from two projects arrive on the same day, the project higher in this list is tested "
        "first (the list order, not a sorted view).",
        "Click a column heading to <b>sort</b> a table (again for the reverse order, a third time for "
        "the original order). Sorting only changes the view. "
        "Edit a cell by typing over it; <b>Enter</b> saves it and moves down.",
    ],
    "queue": [
        "Every sample delivery (all samples from one borehole) of the projects in progress, in the order "
        "the lab works on them: by delivery date, first come, first served.",
        "<b>Bench time</b> = the batch's workload ÷ the capacity factor, in lab-days. A batch starts when "
        "the one before it is finished, so it may wait after delivery (<b>Waiting</b>).",
        "<b>Lab complete</b> = end of bench work + test cycle time (drying, soaking, curing).",
        "Use <b>Show</b> to list one project. Double-click a row to open its project.",
        "Click a column heading to <b>sort</b> a table (again for the reverse order, a third time for "
        "the original order). Sorting only changes the view.",
    ],
    "settings": [
        "<b>Holidays and exceptions</b> apply to every project and to the lab queue. Re-check them against "
        "each year's proclamation and add special non-working days by hand. They only move dates; they "
        "never change working-day totals.",
        "<b>Lab queue</b> settings are for the shared lab. Keep its Lab/Office days per week the same as "
        "the projects' setting.",
        "<b>Report writing</b> settings: how many writers, writer-days per report (its total work) = fixed "
        "writer-days + writer-days per borehole × boreholes, and the Busy / OVERLOADED levels of the writing "
        "load as a share of what the writers can do. Writing uses the Lab/Office calendar.",
        "<b>Defaults for new projects</b>: each new project gets its own copy. Changing a default does not "
        "change existing projects; use <b>Reset to defaults…</b> on a project's Settings tab for that.",
        "The production and lab rates are starting values, not site data. Calibrate them from finished "
        "projects by comparing actual and calculated dates on the Milestones tab.",
    ],
    "project.boreholes": [
        "One row per borehole. Cells with <b>blue text on yellow</b> are inputs: select one and type (or "
        "double-click) to edit. "
        "The other columns are calculated.",
        "Boreholes on the same <b>rig</b> are drilled one after another, in the listed order (use Move up / "
        "Move down). The rig that takes longest sets the drilling period.",
        "<b>Soil (m)</b>: depth drilled in soil. One SPT is taken every SPT interval (1.5 m to start with), "
        "so 30 m gives 20 SPT samples. <b>Rock (m)</b>: length of rock coring.",
        "<b>UD samples</b>: undisturbed (Shelby tube) samples. <b>Rock specimens</b>: core specimens sent "
        "for testing.",
        "<b>f</b> = difficulty factor for hard ground, access or depth (1.2 = 20% slower). It scales the "
        "soil, SPT/UD and rock time, not setup, move and completion. Blank = 1.0.",
        "<b>Working days</b> = (soil + SPT/UD + rock time) × f + setup + move + completion, ÷ working hours "
        "per day. Samples go to the lab the delivery lag after the hole is finished.",
        "To fill a column quickly: select a cell, type the value and press <b>Enter</b> to save it and move to "
        "the next row (Shift+Enter moves up, Tab moves right, Esc cancels). Click a column heading to sort "
        "the view; the drilling order stays as listed, and Move up / Move down work when the table is not "
        "sorted (click the heading until the arrow goes).",
        "<b>Lab-days</b> = bench work for the hole's samples. Lab complete is shown twice: <b>alone</b> (as if "
        "the lab had no other work) and <b>shared</b> (in the queue with the other projects in progress).",
    ],
    "project.schedule": [
        "The chart shows the field work, each borehole on its rig, sample deliveries (▲), lab testing and "
        "the report deadline (◆). Hover over a bar for its dates.",
        "Field work = mobilization + drilling period (longest rig) + contingency (a % of the drilling period "
        "for weather and standby) + demobilization. <b>Field work complete</b> is the end of demobilization.",
        "Dates fall on Field working days: Field days per week, the holiday list and this project's "
        "exceptions. Holidays move dates later; the working-day totals in the table stay the same.",
        "The <b>report deadline</b> counts from field work complete: the report period in calendar days, "
        "plus one day for each Lab/Office holiday in between, moved to the next Lab/Office working day if "
        "it falls on a Sunday. (Or the report period in Lab/Office working days, if set.)",
        "<b>Writing period</b> (light green): from the day the shared lab completes the last batch to the "
        "report deadline. <b>Writing load</b> = the report's writer-days ÷ the office days in it; above what "
        "the writers can do (1 writer-day a day per writer) it is ✕ OVERLOADED.",
        "<b>Report writing</b> (green): the report written at full speed from the day the lab completes, "
        "or later if the writers are still on an earlier report, until it is ready.",
    ],
    "project.settings": [
        "This project's own copy of the settings, taken from the defaults (Settings page) when the project "
        "was created. Changes here affect this project only.",
        "<b>Reset to defaults…</b> copies the current defaults back in.",
        "The lab outputs, capacity factor and test cycle time here give the <b>lab alone</b> dates (as if "
        "the lab had no other work). The shared lab queue uses the Lab queue settings on the Settings page "
        "for those. Delivery lag and SPT samples tested always come from here.",
    ],
    "project.exceptions": [
        "Dates for this project only, e.g. a Sunday worked on site (Field = Work) or a site-only stoppage "
        "(Field = Off).",
        "The holiday list on the Settings page applies automatically. A row here on the same date replaces "
        "the holiday row for this project.",
        "<b>Field</b> = drilling days. <b>Lab/Office</b> = this project's delivery, lab-alone and report "
        "deadline dates (the shared lab queue uses the holiday list only). Off = non-working day, Work = "
        "working day on a normal rest day, blank = normal week.",
        "Exceptions only move dates; working-day totals stay the same.",
    ],
    "project.milestones": [
        "Enter actual dates as they happen: type dd-mmm-yy (e.g. 05-Dec-26); clear the cell to remove one.",
        "Variance = actual − calculated, in calendar days: + = late, − = early.",
        "Actual dates are kept for comparison; the forecasts don't use them yet. The variances of finished "
        "projects show which rates on the Settings tab need adjusting.",
    ],
}

# --- input notes ("Notes" column beside each setting) -----------------------------------
INPUT_NOTES: dict[str, str] = {
    "field.days_per_week": "Days the rigs work each week; holidays and exceptions apply on top. Default 6 (Mon–Sat).",
    "field.hours_per_day": "Drilling hours in a working day. Default 8.",
    "field.mobilization_days": "Working days before the first hole starts (travel, site set-up). Default 2.",
    "field.demobilization_days": "Working days to clear the site after contingency. Field work is complete "
                                 "at the end of it. Default 1.",
    "field.spt_interval_m": "One SPT every this many metres of soil: SPTs = soil depth ÷ interval, rounded "
                            "down. Default 1.5 m.",
    "field.soil_advance_m_per_hr": "Drilling speed in soil, not counting SPT and UD sampling time. Default 2.5 m/hr.",
    "field.hr_per_spt": "Time for one SPT. Default 0.33 hr.",
    "field.hr_per_ud": "Time for one UD (Shelby tube) sample. Default 0.75 hr.",
    "field.rock_coring_m_per_hr": "Coring speed in rock. Default 0.75 m/hr.",
    "field.setup_hr": "Per borehole; not scaled by the difficulty factor f. Default 3 hr.",
    "field.move_hr": "Moving the rig to the next hole; not scaled by f. Default 2 hr.",
    "field.completion_hr": "Finishing and closing the hole; not scaled by f. Default 2 hr.",
    "field.contingency_pct": "Weather and standby allowance, as a % of the drilling period (longest rig). "
                             "Default 15%.",
    "lab.days_per_week": "Days the lab and office work each week (one combined calendar). Default 6 (Mon–Sat).",
    "lab.spt_per_day": "SPT samples tested per lab-day at capacity factor 1.0. Default 10.",
    "lab.ud_per_day": "UD samples tested per lab-day. Default 2.",
    "lab.rock_per_day": "Rock core specimens tested per lab-day. Default 4.",
    "lab.capacity_factor": "Scales all three outputs: 1.0 = normal staffing, 1.5 = 50% more (overtime, extra "
                           "technician), 0.75 = short-staffed. Bench time = workload ÷ factor.",
    "lab.test_cycle_days": "Drying, soaking or curing after bench work, in lab working days; delays results but "
                           "uses no lab capacity. Default 3; 10–14 with consolidation tests.",
    "lab.spt_tested_pct": "Share of the SPT samples sent for testing. Default 100%.",
    "lab.delivery_lag_days": "Lab working days from finishing a hole to its samples reaching the lab; 0 = same "
                             "day. Default 1.",
    "report.mode": "Calendar days: one day later for each Lab/Office holiday in the period, and a Sunday "
                   "deadline moves to the next working day. Working days: counts Lab/Office working days.",
    "report.period_days": "Days allowed for the report after field work is complete. Default 30.",
    "master.days_per_week": "For the shared lab queue. Keep it the same as the projects' setting, or samples "
                            "can be delivered on days the lab is closed.",
    "master.busy_backlog": "The backlog shows ▲ Busy from this level. Default 5 lab-days.",
    "master.overload_backlog": "✕ OVERLOADED from this level; counted in Days at overload. Default 10 lab-days.",
    "master.tight_margin_days": "A project is ▲ TIGHT when its lab work finishes fewer than this many days "
                                "before the report deadline. Default 7.",
    "master.report_writers": "People writing reports; together they can do this many writer-days each office "
                             "working day. Default 1.",
    "master.report_base_days": "Writer-days every report needs whatever its size (set-up, text, review). "
                               "Placeholder 3; calibrate from finished reports.",
    "master.report_days_per_borehole": "Extra writer-days per borehole (logs, lab results, profiles). "
                                       "Placeholder 0.5: a 6-borehole report = 3 + 0.5 × 6 = 6 writer-days.",
    "master.report_busy_pct": "The writing load shows ▲ Busy from this share of what the writers can do. "
                              "Default 80% (0.8 writer-days a day with 1 writer).",
    "master.report_overload_pct": "✕ OVERLOADED above this share: more writing per day than the writers can do. "
                                  "Default 100% (e.g. 6 writer-days in 3 office days = 200%).",
    "master.report_tight_days": "A report is ▲ TIGHT when it is ready fewer than this many days before its "
                                "deadline, ✕ LATE when ready after it. Default 2.",
}


def input_note(prefix: str | None, name: str) -> str:
    """Note for a setting; the Lab queue form falls back to the lab notes for the shared fields."""
    if not prefix:
        return ""
    note = INPUT_NOTES.get(f"{prefix}.{name}")
    if note is None and prefix == "master":
        note = INPUT_NOTES.get(f"lab.{name}")
    return note or ""


# --- show / hide ------------------------------------------------------------------------
class NotesSwitch(QObject):
    """One switch for every notes panel and input note (Help ▸ Show notes)."""

    changed = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.visible = True

    def set(self, visible: bool) -> None:
        if visible != self.visible:
            self.visible = visible
            self.changed.emit(visible)


_SWITCH: NotesSwitch | None = None


def notes_switch() -> NotesSwitch:
    global _SWITCH
    if _SWITCH is None:
        _SWITCH = NotesSwitch()
    return _SWITCH


def follow_switch(widget) -> None:
    """Show ``widget`` only while notes are switched on."""
    widget.setVisible(notes_switch().visible)
    notes_switch().changed.connect(widget.setVisible)


class NotesBox(QFrame):
    """The "Notes" panel at the top of a page: numbered points from ``PAGE_NOTES[key]``."""

    def __init__(self, key: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("notes")
        self.key = key
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 10)
        lay.setSpacing(2)
        head = QHBoxLayout()
        title = QLabel("Notes")
        title.setObjectName("notesTitle")
        head.addWidget(title)
        head.addStretch(1)
        hide = QPushButton("Hide notes")
        hide.setObjectName("notesHide")
        hide.setFlat(True)
        hide.setCursor(Qt.PointingHandCursor)
        hide.setToolTip("Hide the notes on every page. Help ▸ Show notes brings them back.")
        hide.clicked.connect(lambda: notes_switch().set(False))
        head.addWidget(hide)
        lay.addLayout(head)
        items = "".join(f"<li>{text}</li>" for text in PAGE_NOTES[key])
        self.body = QLabel(f"<ol style='margin-left:-18px'>{items}</ol>")
        self.body.setObjectName("notesBody")
        self.body.setWordWrap(True)
        self.body.setTextFormat(Qt.RichText)
        lay.addWidget(self.body)
        follow_switch(self)


NOTES_STYLE = """
QFrame#notes { background: #eef5ff; border: 1px solid #c9dcf5; border-left: 4px solid #257de0;
               border-radius: 6px; }
QLabel#notesTitle { font-weight: 600; color: #1c5fae; }
QLabel#notesBody { color: #2b2b2b; }
QPushButton#notesHide { color: #1c5fae; padding: 0 4px; border: none; text-decoration: underline; }
QLabel#inputNote { color: #666666; }
"""

# --- user guide -------------------------------------------------------------------------
GUIDE_HTML = """
<h2>GeoSched user guide</h2>
<p>GeoSched works out drilling completion dates for each project and puts every project's samples into
one shared lab queue, to show the lab backlog and which report deadlines are at risk. It replaces the
<i>Drilling Completion Time Estimate</i> and <i>Lab Master Sheet</i> workbooks and follows the same rules.</p>

<h3>1. Getting started</h3>
<ol>
<li><b>Settings</b>: check the holiday list for the year, and the default rates for new projects.</li>
<li><b>Projects ▸ New project…</b>: enter the project code, name, start date (first day of mobilization)
and the number of boreholes and rigs.</li>
<li><b>Boreholes</b> tab: for each hole enter the rig, soil depth, rock length, UD samples, rock specimens
and difficulty factor.</li>
<li>Check the <b>Schedule</b> tab, then the <b>Lab dashboard</b> for the backlog and report deadlines.</li>
<li>As the work happens, enter actual dates on the <b>Milestones</b> tab.</li>
<li>When the project's lab work is finished, set its status to <b>Done</b>.</li>
</ol>

<h3>2. Colours and symbols</h3>
<ul>
<li>Cells with <span style='color:#1d4ed8; background:#fffbe6'>&nbsp;blue text on yellow&nbsp;</span> are inputs,
as in the workbooks. Everything else is calculated.</li>
<li><span style='color:#257de0'>■</span> Blue = field work; <span style='color:#f47230'>■</span> orange = lab
testing; <span style='color:#00b894'>■</span> green = report writing; ◆ = report deadline; ▲ on the schedule =
samples delivered.</li>
<li><b>Tables</b>: click a column heading to sort (again for the reverse order, a third time for the original
order); sorting only changes the view. To edit, select a cell and type; <b>Enter</b> saves and moves to the
next row in the same column (Shift+Enter moves up, Tab moves right, Esc cancels).</li>
<li>Statuses always show a symbol as well as a colour: ✓ OK, ▲ TIGHT / Busy, ✕ LATE / OVERLOADED,
– Done, ! Error.</li>
</ul>

<h3>3. How the dates are worked out</h3>
<p><b>Calendars.</b> There are two: <b>Field</b> (the rigs) and <b>Lab/Office</b> (the lab and office
together). Each has its days per week plus the holiday list and the project's own exceptions.
<i>Off</i> makes a day non-working; <i>Work</i> makes a rest day (e.g. a Sunday) a working day.
<b>Holidays and exceptions only move dates; they never change working-day totals.</b></p>

<p><b>Drilling time per borehole</b> (in hours, then ÷ working hours per day):</p>
<ul>
<li>SPTs = soil depth ÷ SPT interval, rounded down.</li>
<li>Soil = soil depth ÷ soil advance rate × f; SPT/UD = (SPTs × time per SPT + UD samples × time per UD) × f;
rock = rock length ÷ coring rate × f.</li>
<li>Plus setup + move + completion (not scaled by f).</li>
</ul>
<p><i>Example:</i> 30 m of soil with 2 UD samples, f = 1.0: 20 SPTs; soil 30 ÷ 2.5 = 12 hr; SPT/UD
20 × 0.33 + 2 × 0.75 = 8.1 hr; fixed 3 + 2 + 2 = 7 hr; total 27.1 hr ÷ 8 = <b>3.39 working days</b>.</p>

<p><b>Rigs and field work.</b> Boreholes on the same rig are drilled one after another in the listed
order; a hole that ends part-way through a day hands over to the next hole that same day. The rig that
takes longest sets the drilling period. Field work = mobilization + drilling period + contingency
(a % of the drilling period) + demobilization; <b>field work complete</b> is the end of demobilization.
<i>Example A:</i> 2 + 11.82 + 1.77 + 1 = 16.59 working days from Mon 16 Nov 2026 → Sat 5 Dec 2026.</p>

<p><b>Sample delivery.</b> All samples from one borehole go to the lab together, the delivery lag
(lab working days) after the hole is finished; 0 = the same day.</p>

<p><b>Lab workload</b> (lab-days) = SPT samples tested ÷ SPT per lab-day + UD samples ÷ UD per lab-day +
rock specimens ÷ rock per lab-day. <i>Example:</i> 20 SPT + 2 UD = 20 ÷ 10 + 2 ÷ 2 = 3.0 lab-days.</p>

<p><b>Lab queue</b> (first come, first served). Batches are taken in order of delivery. Each one starts
when it has arrived and the batch before it is finished. Bench time = workload ÷ capacity factor.
Lab complete = end of bench work + test cycle time (drying, soaking, curing; this uses no lab capacity).
A project's lab work is complete when its last batch is.</p>
<ul>
<li><b>Lab alone</b>: the project's lab dates as if the lab had no other work (the drilling estimate).</li>
<li><b>Shared lab</b>: the dates from the one queue of all projects in progress (the Lab Master).
<b>Delay</b> = shared − alone.</li>
</ul>

<p><b>Report deadline</b>, counted from field work complete:</p>
<ul>
<li><b>Calendar days</b> (default): the report period in calendar days, plus one day for each
Lab/Office holiday inside the period (extra days can take in more holidays). If it lands on a
<b>Sunday</b> it moves to the next Lab/Office working day; Saturday deadlines stay.</li>
<li><b>Working days</b>: the report period in Lab/Office working days.</li>
</ul>
<p><i>Example A:</i> Sat 5 Dec 2026 + 30 days + 4 holidays (8, 25 and 30 Dec, 1 Jan) → Fri 8 Jan 2027.</p>

<p><b>Report writing.</b> A report's total work is <b>writer-days = fixed writer-days + writer-days per
borehole × boreholes</b>. Its <b>writing period</b> runs from the day the shared lab finishes the
project's last batch to the report deadline (both days included, Lab/Office working days only).</p>
<ul>
<li><b>Writing load</b> = writer-days ÷ office days in the writing period: the writing needed each day.
On each day the loads of all reports in their writing period are added up. The writers can do one
writer-day a day each: more than that is <b>OVERLOADED</b> (e.g. 6 writer-days in 3 office days = 2.0 a
day for 1 writer), from 80% of it <b>Busy</b>.</li>
<li><b>Report ready</b>: the reports written one after another at full speed, first come, first served
(by lab completion; on the same day, the project higher in the Projects list first), starting the day
the lab finishes. It is compared with the report deadline.</li>
<li><b>Work on hand</b>: the writer-days still to write, day by day, with the reports written in that
order at the writers' standard rate of 1 writer-day per office day per writer. A report adds its
writer-days the day its lab finishes; until its writing starts it waits at its full amount. <b>Writer-days
short</b> = the writer-days not written by the end of the deadline day (only a LATE report has any).</li>
</ul>
<p><i>Example A with B and C:</i> shared lab complete Sat 19 Dec 2026, deadline Fri 8 Jan 2027: 15 office
days. 6 boreholes → 3 + 0.5 × 6 = 6 writer-days → 6 ÷ 15 = 0.40 writer-days a day (OK). B's writing
period (5 to 16 Jan) overlaps A's from 5 to 8 Jan: 0.40 + 0.50 = 0.90 a day (Busy). Written at full
speed, A's report is ready Sat 26 Dec 2026, 13 days before the deadline. The most work on hand is
6 writer-days, on Sat 19 Dec 2026 (A's report), and no report has to wait.</p>
<p><i>The same with 2 writer-days per borehole:</i> A = 15, B = 13 and C = 15 writer-days. On Tue 5 Jan
2027, 17 writer-days are on hand: 4 left of A, being written, and B's 13 waiting. A is finished at the
end of Fri 8 Jan and B is written from Sat 9 Jan: ready Sat 23 Jan 2027, 6 writer-days short at its
deadline Sat 16 Jan 2027 (LATE).</p>

<h3>4. Lab dashboard</h3>
<ul>
<li><b>Backlog</b>: each day, the lab-days delivered are added and one lab-day is cleared if the lab is
open. The backlog never goes below zero.</li>
<li><b>Busy</b> / <b>OVERLOADED</b>: backlog at or above the levels on the Settings page (5 and 10
lab-days to start with).</li>
<li><b>Weekly load</b> = lab-days delivered ÷ lab days open that week. A week is OVERLOADED or Busy by
its backlog at the end of the week.</li>
<li><b>Margin</b> = report deadline − shared lab complete. <b>LATE</b> below 0, <b>TIGHT</b> below the
tight margin (7 days to start with), otherwise OK.</li>
<li><b>Report writing</b>: the daily writing load (writer-days needed per office day), OVERLOADED above
what the writers can do and Busy from 80% of it, to start with. A report is LATE if it is ready after its
deadline and TIGHT if ready fewer than 2 days before it.</li>
<li><b>Work on hand</b>: dark green line = writer-days still to write; green = the report being written,
light green = reports waiting for their turn; +N = a report added the day its lab finishes. ◆ = a report
deadline; a red bar = the writer-days not written by then. The <b>Check</b> strip under the chart shows the
worst report on hand each day: LATE if one can't be written by its deadline.</li>
</ul>

<h3>5. Words used</h3>
<ul>
<li><b>Working day</b>: a day the rigs (Field) or the lab and office (Lab/Office) work.</li>
<li><b>Lab-day</b>: one day of the lab's normal output (capacity factor 1.0).</li>
<li><b>Batch / delivery</b>: all samples from one borehole, sent to the lab together.</li>
<li><b>Bench time</b>: time a batch takes up the lab. <b>Test cycle time</b>: drying, soaking or curing
after bench work; it delays results but uses no lab capacity.</li>
<li><b>Writer-day</b>: one person's day of report writing. <b>Writing period</b>: from the day the shared
lab completes a project's last batch to its report deadline.</li>
<li><b>Work on hand</b>: writer-days of reports whose lab has finished but which are not yet written.
<b>Writer-days short</b>: writer-days of a report still not written at the end of its deadline day.</li>
<li><b>Done</b>: a finished project, kept but left out of the lab queue and dashboard.</li>
</ul>

<h3>6. Your data</h3>
<p>Everything is kept in one data file (Settings ▸ Data file), saved after every change. Each session the
previous file is copied into the <i>backups</i> folder next to it. Replacing GeoSched.exe with a newer
version keeps your data.</p>
"""


class GuideDialog(QDialog):
    """Help ▸ User guide: stays open beside the main window while you work."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("GeoSched user guide")
        self.resize(820, 760)
        lay = QVBoxLayout(self)
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(False)
        self.browser.setHtml(GUIDE_HTML)
        lay.addWidget(self.browser)
