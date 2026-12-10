"""Report writing (spec section 8): writer-days, writing period load, daily writing load and the
first-come-first-served writing queue."""

from __future__ import annotations

import pytest

from conftest import D
from geosched import (
    MasterSettings,
    ReportJob,
    TrackerEntry,
    estimate_project,
    group_calendar,
    run_lab_master,
    run_writing_queue,
    writer_days,
)
from geosched.examples import example_a
from geosched.models import DEFAULT_EXCEPTIONS
from geosched.status import load_status
from geosched.writing import daily_writing_load, load_levels, period_days


def office(start=D(14, "Dec", 2026), days_per_week=6):
    return group_calendar(start, days_per_week, DEFAULT_EXCEPTIONS, "Lab/Office")


def test_writer_days_is_a_fixed_amount_plus_an_amount_per_borehole():
    s = MasterSettings()
    assert (s.report_base_days, s.report_days_per_borehole, s.report_writers) == (3.0, 0.5, 1.0)
    assert writer_days(6, s) == 6.0
    assert writer_days(0, s) == 3.0
    assert writer_days(4, MasterSettings(report_base_days=2, report_days_per_borehole=1.25)) == 7.0


def test_writing_period_counts_office_days_from_lab_complete_to_the_deadline():
    cal = office()
    # Sat 19 Dec .. Fri 8 Jan: Sundays and 25, 30 Dec and 1 Jan are not office days
    assert period_days(D(19, "Dec", 2026), D(8, "Jan", 2027), cal) == 15
    assert period_days(D(17, "Dec", 2026), D(17, "Dec", 2026), cal) == 1  # the same day counts
    assert period_days(D(17, "Dec", 2026), D(16, "Dec", 2026), cal) == 0  # lab finishes after the deadline


def test_load_levels_are_a_share_of_the_writers_capacity():
    assert load_levels(MasterSettings()) == (0.8, 1.0)
    assert load_levels(MasterSettings(report_writers=2, report_busy_pct=0.75)) == (1.5, 2.0)


@pytest.mark.parametrize(
    "load, status",
    [(0, ""), (0.5, "OK"), (0.8, "Busy"), (1.0, "Busy"), (1.0000000001, "Busy"), (1.01, "OVERLOADED"),
     (2.0, "OVERLOADED")],
)
def test_load_status_overloaded_only_above_what_the_writers_can_do(load, status):
    assert load_status(load, 0.8, 1.0) == status


def test_the_users_example_6_writer_days_in_3_office_days_is_overloaded():
    cal = office()
    # lab complete Mon 21 Dec, deadline Wed 23 Dec: 3 office days for 3 + 0.5 x 6 = 6 writer-days
    (r,) = run_writing_queue([ReportJob("P", D(21, "Dec", 2026), 6, D(23, "Dec", 2026))], MasterSettings(), cal)
    assert (r.period_days, r.writer_days, r.load, r.load_status) == (3, 6.0, 2.0, "OVERLOADED")
    # two writers can do 2 writer-days a day: fully booked, not overloaded
    (r2,) = run_writing_queue([ReportJob("P", D(21, "Dec", 2026), 6, D(23, "Dec", 2026))],
                              MasterSettings(report_writers=2), cal)
    assert (r2.load, r2.load_status) == (2.0, "Busy")


def test_no_office_day_left_before_the_deadline_is_overloaded():
    cal = office()
    (r,) = run_writing_queue([ReportJob("P", D(18, "Dec", 2026), 2, D(17, "Dec", 2026))], MasterSettings(), cal)
    assert (r.period_days, r.load, r.load_status, r.status) == (0, None, "OVERLOADED", "LATE")


def test_example_a_alone_writing_starts_the_day_the_lab_completes():
    m = run_lab_master(estimate_project(example_a()).lab_export())
    (w,) = m.writing
    assert w.lab_complete == w.writing_start == D(17, "Dec", 2026)  # user decision 10-Dec-26: same day
    assert (w.n_boreholes, w.writer_days) == (6, 6.0)
    assert w.report_ready == D(23, "Dec", 2026)  # 17, 18, 19, 21, 22, 23 Dec (Sun 20 off)
    assert (w.deadline, w.margin_days, w.status) == (D(8, "Jan", 2027), 16, "OK")
    assert (w.period_days, round(w.load, 4), w.load_status) == (17, round(6 / 17, 4), "OK")


@pytest.fixture(scope="module")
def master(abc_rows):
    return run_lab_master(abc_rows)


@pytest.mark.parametrize(
    "code, days, load, start, ready, margin, status",
    [
        # Shared lab done Sat 19 Dec; deadline Fri 8 Jan: 15 office days for 6 writer-days.
        ("GEO-26-101", 15, 0.40, D(19, "Dec", 2026), D(26, "Dec", 2026), 13, "OK"),
        # Shared lab done 5 Jan; deadline Sat 16 Jan: 11 office days for 5.5 writer-days.
        ("GEO-26-102", 11, 0.50, D(5, "Jan", 2027), D(11, "Jan", 2027), 5, "OK"),
        # Shared lab done 5 Feb; deadline Sat 13 Feb: 8 office days; ready 2 days before the deadline.
        ("GEO-26-103", 8, 0.75, D(5, "Feb", 2027), D(11, "Feb", 2027), 2, "OK"),
    ],
)
def test_abc_report_writing(master, code, days, load, start, ready, margin, status):
    w = master.report(code)
    assert (w.period_days, round(w.load, 2), w.load_status) == (days, load, "OK")
    assert (w.writing_start, w.report_ready, w.margin_days, w.status) == (start, ready, margin, status)


def test_abc_daily_writing_load(master):
    assert [w.code for w in master.writing] == ["GEO-26-101", "GEO-26-102", "GEO-26-103"]
    assert master.total_writer_days == 17.5
    by_day = {d.day: d for d in master.writing_load}
    assert round(by_day[D(21, "Dec", 2026)].load, 2) == 0.40
    assert by_day[D(25, "Dec", 2026)].load == 0 and not by_day[D(25, "Dec", 2026)].is_office_day
    # A and B overlap from 5 to 8 Jan: 0.40 + 0.50 = 0.90 writer-days a day -> Busy
    assert [(d.day, round(d.load, 2), d.status) for d in master.writing_load
            if D(4, "Jan", 2027) <= d.day <= D(9, "Jan", 2027)] == [
        (D(4, "Jan", 2027), 0.40, "OK"), (D(5, "Jan", 2027), 0.90, "Busy"), (D(6, "Jan", 2027), 0.90, "Busy"),
        (D(7, "Jan", 2027), 0.90, "Busy"), (D(8, "Jan", 2027), 0.90, "Busy"), (D(9, "Jan", 2027), 0.50, "OK")]
    assert [c for c, _x in by_day[D(5, "Jan", 2027)].reports] == ["GEO-26-101", "GEO-26-102"]
    peak, day = master.writing_peak
    assert (round(peak, 2), day) == (0.90, D(5, "Jan", 2027))
    assert master.writing_overload_days == 0
    # from the lab calendar start to the Sunday after the last deadline
    assert master.writing_load[0].day == master.calendar_start
    assert master.writing_load[-1].day == D(14, "Feb", 2027)


def test_more_work_per_borehole_overloads_the_overlap(abc_rows):
    m = run_lab_master(abc_rows, settings=MasterSettings(report_days_per_borehole=2.0))
    a, b, c = (m.report(code) for code in ("GEO-26-101", "GEO-26-102", "GEO-26-103"))
    assert (a.writer_days, a.load, a.load_status) == (15.0, 1.0, "Busy")  # 15 in 15 days: fully booked
    assert (b.writer_days, round(b.load, 2), b.load_status) == (13.0, 1.18, "OVERLOADED")
    assert (c.writer_days, c.load, c.load_status) == (15.0, 1.875, "OVERLOADED")
    over = [d.day for d in m.writing_load if d.status == "OVERLOADED"]
    assert over[0] == D(5, "Jan", 2027)
    assert m.writing_overload_days == len(over) == 11 + 8  # every office day of B's and C's periods
    assert a.report_ready == D(8, "Jan", 2027) and a.status == "TIGHT"  # 15 writer-days from 19 Dec


def test_reports_ready_on_the_same_day_queue_first_come_first_served_in_list_order():
    cal = office()
    jobs = [
        ReportJob("P1", D(17, "Dec", 2026), 6, D(8, "Jan", 2027)),
        ReportJob("P2", D(17, "Dec", 2026), 2, D(4, "Jan", 2027)),
        ReportJob("P0", D(15, "Dec", 2026), 0, D(31, "Dec", 2026)),
    ]
    rows = run_writing_queue(jobs, MasterSettings(), cal)
    assert [r.code for r in rows] == ["P0", "P1", "P2"]
    p0, p1, p2 = rows
    assert (p0.writing_start, p0.report_ready) == (D(15, "Dec", 2026), D(17, "Dec", 2026))  # 3 writer-days
    assert p1.start == p0.finish == 4  # P1 could start at 3 (on 17 Dec) but waits for P0
    assert (p1.writing_start, p1.report_ready) == (D(18, "Dec", 2026), D(24, "Dec", 2026))
    assert p2.start == p1.finish == 10
    # 4 writer-days: 26, 28, 29 and 31 Dec (25 and 30 Dec are holidays)
    assert (p2.writing_start, p2.report_ready) == (D(26, "Dec", 2026), D(31, "Dec", 2026))
    assert (p2.margin_days, p2.status) == (4, "OK")


def test_more_writers_shorten_the_writing():
    cal = office()
    jobs = [ReportJob("P1", D(17, "Dec", 2026), 6, D(8, "Jan", 2027))]
    (one,) = run_writing_queue(jobs, MasterSettings(), cal)
    (two,) = run_writing_queue(jobs, MasterSettings(report_writers=2), cal)
    assert (one.finish - one.start, two.finish - two.start) == (6, 3)
    assert two.report_ready == D(19, "Dec", 2026)  # 17, 18, 19 Dec
    assert one.load == two.load  # writer-days per day needed does not depend on the writers...
    assert (one.load_status, two.load_status) == ("OK", "OK")  # ...but the overload level does


def test_report_late_when_ready_after_the_deadline():
    cal = office()
    (r,) = run_writing_queue([ReportJob("P", D(17, "Dec", 2026), 4, D(21, "Dec", 2026))], MasterSettings(), cal)
    assert r.report_ready == D(22, "Dec", 2026)  # 5 writer-days: 17, 18, 19, 21, 22 Dec
    assert (r.margin_days, r.status) == (-1, "LATE")
    assert (r.period_days, r.load, r.load_status) == (4, 1.25, "OVERLOADED")


def test_daily_writing_load_sums_the_reports_in_their_writing_period():
    cal = office()
    rows = run_writing_queue([
        ReportJob("P1", D(17, "Dec", 2026), 2, D(21, "Dec", 2026)),  # 4 writer-days in 4 days: 1.0
        ReportJob("P2", D(19, "Dec", 2026), 0, D(23, "Dec", 2026)),  # 3 in 4 days: 0.75
    ], MasterSettings(), cal)
    days = daily_writing_load(rows, cal, D(16, "Dec", 2026), D(24, "Dec", 2026), 0.8, 1.0)
    assert [(d.day.day, d.load, d.status) for d in days] == [
        (16, 0, ""), (17, 1.0, "Busy"), (18, 1.0, "Busy"), (19, 1.75, "OVERLOADED"), (20, 0, ""),
        (21, 1.75, "OVERLOADED"), (22, 0.75, "OK"), (23, 0.75, "OK"), (24, 0, "")]


def test_done_projects_are_left_out_of_report_writing(abc_rows):
    m = run_lab_master(abc_rows, tracker=[TrackerEntry(code="GEO-26-101", status="Done")])
    assert [w.code for w in m.writing] == ["GEO-26-102", "GEO-26-103"]
    with pytest.raises(KeyError):
        m.report("GEO-26-101")


def test_lab_golden_values_unchanged(abc_rows):
    m = run_lab_master(abc_rows)
    assert {d.capacity for d in m.backlog} == {0.0, 1.0}
    assert round(m.peak_backlog[0], 2) == 14.45
