"""One test per calculation rule (spec sections 1-7) beyond the golden cases."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from conftest import D, with_updates
from geosched import (
    BoreholeInput,
    CalendarException,
    LabRates,
    MasterSettings,
    ProjectLabSettings,
    TrackerEntry,
    WorkCalendar,
    estimate_project,
    run_lab_master,
)
from geosched.delivery import arrival_index, delivery_date
from geosched.drilling import borehole_duration
from geosched.lab import Batch, run_queue
from geosched.models import FieldSettings, ReportSettings
from geosched.report import calendar_day_deadline
from geosched.rounding import excel_round, r6, xl_int, xl_roundup
from geosched.status import margin_status, week_status
from geosched.examples import example_a


# --- rounding ---------------------------------------------------------------------------
def test_round6_strips_float_noise_before_int_and_roundup():
    assert xl_roundup(12.000000000000002) == 12
    assert xl_int(12.999999999999998) == 13
    assert xl_int(5.3875) == 5 and xl_roundup(5.3875) == 6
    assert r6(0.1 + 0.2) == 0.3


def test_excel_round_halves_away_from_zero():
    assert excel_round(6.5) == 7  # Python's round() gives 6
    assert excel_round(2.5) == 3
    assert excel_round(-2.5) == -3
    assert excel_round(1.0000005, 6) == 1.000001


# --- calendars --------------------------------------------------------------------------
def test_calendar_days_per_week_and_exceptions():
    sun = D(22, "Nov", 2026)
    cal = WorkCalendar(D(16, "Nov", 2026), 6, off=[D(18, "Nov", 2026)], work=[sun])
    days = [cal.date_of(k) for k in range(1, 8)]
    assert days == [D(16, "Nov", 2026), D(17, "Nov", 2026), D(19, "Nov", 2026), D(20, "Nov", 2026),
                    D(21, "Nov", 2026), sun, D(23, "Nov", 2026)]
    assert cal.days_through(sun) == 6 and cal.days_before(sun) == 5
    assert cal.days_through(D(18, "Nov", 2026)) == 2 == cal.days_before(D(18, "Nov", 2026))


def test_calendar_five_and_seven_day_weeks():
    start = D(16, "Nov", 2026)  # Monday
    assert WorkCalendar(start, 5).date_of(6) == D(23, "Nov", 2026)
    assert WorkCalendar(start, 7).date_of(7) == D(22, "Nov", 2026)


def test_calendar_origin_on_rest_day():
    cal = WorkCalendar(D(22, "Nov", 2026), 6)  # Sunday
    assert cal.date_of(1) == D(23, "Nov", 2026)


def test_calendar_rejects_bad_input():
    with pytest.raises(ValueError):
        WorkCalendar(D(16, "Nov", 2026), 0)
    with pytest.raises(ValueError):
        WorkCalendar(D(16, "Nov", 2026), 6, off=[D(17, "Nov", 2026)], work=[D(17, "Nov", 2026)])
    with pytest.raises(ValueError):
        WorkCalendar(D(16, "Nov", 2026), 6).date_of(0)


def test_exception_marks_are_normalised():
    ex = CalendarException(day=D(1, "Jan", 2027), field=" off ", lab="")
    assert (ex.field, ex.lab) == ("Off", None)


# --- drilling ---------------------------------------------------------------------------
def test_difficulty_factor_scales_everything_but_fixed_hours():
    fs = FieldSettings()
    base = borehole_duration(BoreholeInput(bh_id="X", rig=1, soil_depth_m=20, rock_length_m=10, n_ud=1), fs)
    hard = borehole_duration(
        BoreholeInput(bh_id="X", rig=1, soil_depth_m=20, rock_length_m=10, n_ud=1, difficulty=2.0), fs
    )
    assert hard.soil_hr == 2 * base.soil_hr and hard.spt_hr == 2 * base.spt_hr
    assert hard.rock_hr == 2 * base.rock_hr and hard.fixed_hr == base.fixed_hr == 7


def test_blank_difficulty_is_one():
    assert BoreholeInput(bh_id="X", rig=1, soil_depth_m=1).factor == 1.0


def test_same_rig_boreholes_run_in_listed_order():
    est = estimate_project(example_a())
    bh1, bh2, bh3 = (est.borehole(b).schedule for b in ("BH-1", "BH-2", "BH-3"))
    assert bh1.start_idx == 2.0  # mobilization
    assert bh2.start_idx == bh1.finish_idx and bh3.start_idx == bh2.finish_idx


def test_longest_rig_governs_drilling_period():
    est = estimate_project(example_a())
    rig2_end = est.borehole("BH-6").schedule.finish_idx
    assert est.field.drilling_period == pytest.approx(rig2_end - 2.0)


def test_holidays_shift_dates_but_not_totals():
    no_holidays = with_updates(example_a(), exceptions=())
    a, b = estimate_project(example_a()), estimate_project(no_holidays)
    assert a.field.total_field == b.field.total_field
    assert a.lab_workload == b.lab_workload
    assert b.field.field_complete < a.field.field_complete


# --- delivery ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "finish, lag, expected",
    [
        (D(21, "Nov", 2026), 0, D(21, "Nov", 2026)),  # Sat lab day, same day
        (D(21, "Nov", 2026), 1, D(23, "Nov", 2026)),
        (D(22, "Nov", 2026), 0, D(23, "Nov", 2026)),  # Sunday finish: never before the next lab day
        (D(22, "Nov", 2026), 1, D(23, "Nov", 2026)),
        (D(22, "Nov", 2026), 2, D(24, "Nov", 2026)),
        (D(29, "Nov", 2026), 1, D(1, "Dec", 2026)),  # Sun, then Mon 30 Nov Off
    ],
)
def test_delivery_rule(finish, lag, expected):
    cal = WorkCalendar(D(16, "Nov", 2026), 6, off=[D(30, "Nov", 2026)])
    assert delivery_date(finish, lag, cal) == expected


def test_arrival_index_counts_lab_days_before_delivery():
    cal = WorkCalendar(D(16, "Nov", 2026), 6)
    assert arrival_index(D(16, "Nov", 2026), cal) == 0
    assert arrival_index(D(23, "Nov", 2026), cal) == 6


def test_rest_day_delivery_starts_bench_work_next_lab_day():
    # 5-day lab, delivery on Sat 21 Nov: 5 lab days (Mon-Fri) have elapsed, bench work starts
    # Mon 23 Nov, never Fri 20 Nov (the literal lab_days_through - 1 would give 4).
    cal = WorkCalendar(D(16, "Nov", 2026), 5)
    assert arrival_index(D(21, "Nov", 2026), cal) == 5
    assert arrival_index(D(22, "Nov", 2026), cal) == 5
    (b,) = run_queue([Batch("x", D(21, "Nov", 2026), arrival_index(D(21, "Nov", 2026), cal), 1.0)],
                     LabRates(days_per_week=5, test_cycle_days=0), cal)
    assert (b.lab_start, b.lab_complete) == (D(23, "Nov", 2026), D(23, "Nov", 2026))


# --- lab queue --------------------------------------------------------------------------
def test_queue_ties_keep_listed_order_and_factor_scales_bench_time():
    cal = WorkCalendar(D(16, "Nov", 2026), 6)
    rates = LabRates(capacity_factor=2.0, test_cycle_days=0)
    q = run_queue(
        [Batch("late", D(18, "Nov", 2026), 2, 1.0),
         Batch("first", D(16, "Nov", 2026), 0, 2.0),
         Batch("second", D(16, "Nov", 2026), 0, 2.0)],
        rates, cal,
    )
    assert [b.key for b in q] == ["first", "second", "late"]
    assert [b.bench_finish for b in q] == [1.0, 2.0, 2.5]


def test_lab_complete_never_before_lab_start():
    cal = WorkCalendar(D(16, "Nov", 2026), 6)
    (b,) = run_queue([Batch("x", D(17, "Nov", 2026), 1, 0.0)], LabRates(test_cycle_days=0), cal)
    assert b.results == 1.0
    assert b.lab_start == b.lab_complete == D(17, "Nov", 2026)


def test_drilling_sheet_uses_unrounded_spt_but_export_rounds_half_up():
    p = with_updates(example_a(), lab=ProjectLabSettings(spt_tested_pct=0.5))
    est = estimate_project(p)
    bh4 = est.borehole("BH-4")  # nSPT = 13 -> 6.5 samples
    assert bh4.spt_tested == 6.5
    assert bh4.lab.workload == pytest.approx(6.5 / 10 + 3 / 4)
    export = {r.bh_id: r for r in est.lab_export()}
    assert export["BH-4"].spt_to_test == 7


# --- report deadline --------------------------------------------------------------------
def test_calendar_deadline_extension_is_iterative():
    # 5 days from Mon 21 Dec would be Sat 26 Dec. 25 Dec Off pushes it to 27 Dec, which is
    # itself Off (a Sunday marked Off still counts), so the extension pulls in a second day.
    cal = WorkCalendar(D(16, "Nov", 2026), 6, off=[D(25, "Dec", 2026), D(27, "Dec", 2026)])
    assert calendar_day_deadline(D(21, "Dec", 2026), 5, cal) == D(28, "Dec", 2026)


def test_calendar_deadline_saturday_stays_and_zero_days_is_field_complete():
    cal = WorkCalendar(D(16, "Nov", 2026), 6)
    assert calendar_day_deadline(D(16, "Nov", 2026), 5, cal) == D(21, "Nov", 2026)
    assert calendar_day_deadline(D(16, "Nov", 2026), 0, cal) == D(16, "Nov", 2026)


@pytest.mark.parametrize(
    "cal",
    [WorkCalendar(D(16, "Nov", 2026), 7),  # Lab/Office works every day
     WorkCalendar(D(16, "Nov", 2026), 6, work=[D(22, "Nov", 2026)])],  # this Sunday marked Work
    ids=["7-day week", "Sunday = Work"],
)
def test_sunday_deadline_moves_even_when_sunday_is_a_working_day(cal):
    assert calendar_day_deadline(D(21, "Nov", 2026), 1, cal) == D(23, "Nov", 2026)


def test_working_days_deadline_uses_lab_office_calendar():
    p = with_updates(
        example_a(),
        report=ReportSettings(mode="working", period_days=1),
        lab=ProjectLabSettings(days_per_week=5),
    )
    # Field complete Sat 5 Dec; next 5-day Lab/Office working day is Mon 7 Dec.
    assert estimate_project(p).report_deadline == D(7, "Dec", 2026)


# --- status flags -----------------------------------------------------------------------
@pytest.mark.parametrize("margin, status", [(-1, "LATE"), (0, "TIGHT"), (6, "TIGHT"), (7, "OK")])
def test_margin_status(margin, status):
    assert margin_status(margin, 7) == status


@pytest.mark.parametrize(
    "backlog, active, status",
    [(10.0, True, "OVERLOADED"), (9.9999999, True, "OVERLOADED"), (5.0, True, "Busy"),
     (4.99, True, "OK"), (0.0, False, "")],
)
def test_week_status(backlog, active, status):
    assert week_status(backlog, active, 5, 10) == status


# --- Lab Master -------------------------------------------------------------------------
def test_done_switch_excludes_project(abc_rows):
    m = run_lab_master(abc_rows, [TrackerEntry(code="GEO-26-102", status="Done")])
    assert m.excluded_codes == ("GEO-26-102",)
    assert [p.code for p in m.projects] == ["GEO-26-101", "GEO-26-103"]
    assert all(q.key[0] != "GEO-26-102" for q in m.queue)
    assert round(m.total_workload, 2) == round(43.45 - 13.2, 2)
    assert m.project("GEO-26-101").delay_days == 0  # A no longer waits behind B


def test_projects_missing_from_tracker_count_as_in_progress(abc_rows):
    m = run_lab_master(abc_rows, [TrackerEntry(code="GEO-26-101")])
    assert {p.code: p.on_tracker for p in m.projects} == {
        "GEO-26-101": True, "GEO-26-102": False, "GEO-26-103": False}


def test_paste_order_breaks_arrival_ties(abc_rows):
    # A BH-6 and B BH-1 are both delivered Thu 3 Dec 2026.
    def order(rows):
        keys = [q.key for q in run_lab_master(rows).queue]
        return keys.index(("GEO-26-101", "BH-6")) < keys.index(("GEO-26-102", "BH-1"))

    b_first = [r for r in abc_rows if r.project_code == "GEO-26-102"] + [
        r for r in abc_rows if r.project_code != "GEO-26-102"]
    assert order(abc_rows) is True
    assert order(b_first) is False


def test_chart_start_moves_calendar_start_earlier(abc_rows):
    m = run_lab_master(abc_rows, settings=MasterSettings(chart_start=D(11, "Nov", 2026)))
    assert m.calendar_start == D(9, "Nov", 2026)
    assert m.project("GEO-26-102").lab_complete_shared == D(5, "Jan", 2027)


def test_milestone_variance_is_actual_minus_calculated(abc_rows):
    tracker = [TrackerEntry(code="GEO-26-101", actual={
        "field_complete": D(8, "Dec", 2026), "lab_complete": D(18, "Dec", 2026)})]
    rows = {(r.code, r.milestone): r for r in run_lab_master(abc_rows, tracker).milestones}
    assert rows[("GEO-26-101", "field_complete")].variance_days == 3
    assert rows[("GEO-26-101", "lab_complete_shared")].variance_days == -1
    assert rows[("GEO-26-101", "lab_complete_alone")].variance_days == 1
    assert rows[("GEO-26-102", "report")].variance_days is None


def test_rest_day_delivery_is_flagged(abc_rows):
    # A Lab Master with a 5-day week cannot take the Saturday deliveries the 6-day sheets made.
    m = run_lab_master(abc_rows, settings=MasterSettings(days_per_week=5))
    assert any("not a Lab Master working day" in w for w in m.warnings)
    # A BH-5 was delivered Sat 28 Nov; its bench work can't start before Tue 1 Dec (30 Nov Off).
    assert m.batch("GEO-26-101", "BH-5").lab_start >= D(1, "Dec", 2026)
    assert all(q.lab_start >= q.delivered for q in m.queue)


def test_input_validation():
    with pytest.raises(ValidationError):
        with_updates(example_a(), boreholes=example_a().boreholes + (example_a().boreholes[0],))
    with pytest.raises(ValidationError):
        BoreholeInput(bh_id="X", rig=0, soil_depth_m=10)
    with pytest.raises(ValidationError):
        ProjectLabSettings(spt_tested_pct=1.5)


@pytest.mark.parametrize("code, expected", [("", "Example A"), ("[Job No.]", "Example A"), ("J-1", "J-1")])
def test_export_code_falls_back_to_project_name(code, expected):
    p = with_updates(example_a(), code=code)
    assert {r.project_code for r in estimate_project(p).lab_export()} == {expected}
