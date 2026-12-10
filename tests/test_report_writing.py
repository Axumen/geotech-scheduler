"""Report writing (spec section 8): writer-days, FIFO writing queue, writing backlog and overload."""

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
from geosched.lab import daily_backlog
from geosched.models import DEFAULT_EXCEPTIONS


def office(start=D(14, "Dec", 2026), days_per_week=6):
    return group_calendar(start, days_per_week, DEFAULT_EXCEPTIONS, "Lab/Office")


def test_writer_days_is_a_fixed_amount_plus_an_amount_per_borehole():
    s = MasterSettings()
    assert (s.report_base_days, s.report_days_per_borehole, s.report_writers) == (3.0, 0.5, 1.0)
    assert writer_days(6, s) == 6.0
    assert writer_days(0, s) == 3.0
    s2 = MasterSettings(report_base_days=2, report_days_per_borehole=1.25)
    assert writer_days(4, s2) == 7.0


def test_example_a_alone_writing_starts_the_office_day_after_the_lab_completes():
    m = run_lab_master(estimate_project(example_a()).lab_export())
    (w,) = m.writing
    assert w.lab_complete == D(17, "Dec", 2026)
    assert (w.n_boreholes, w.writer_days) == (6, 6.0)
    assert w.writing_start == D(18, "Dec", 2026)
    assert w.report_ready == D(24, "Dec", 2026)  # 18, 19, 21, 22, 23, 24 Dec (Sun 20 off)
    assert (w.deadline, w.margin_days, w.status) == (D(8, "Jan", 2027), 15, "OK")


@pytest.fixture(scope="module")
def master(abc_rows):
    return run_lab_master(abc_rows)


@pytest.mark.parametrize(
    "code, start, ready, margin, status",
    [
        # Shared lab done Sat 19 Dec -> writing from Mon 21 Dec; 6 writer-days skip Fri 25 Dec.
        ("GEO-26-101", D(21, "Dec", 2026), D(28, "Dec", 2026), 11, "OK"),
        # Shared lab done 5 Jan; 5.5 writer-days from 6 Jan -> part of the 6th day, Tue 12 Jan.
        ("GEO-26-102", D(6, "Jan", 2027), D(12, "Jan", 2027), 4, "OK"),
        # Ready one day before the deadline: TIGHT at the default 2 days.
        ("GEO-26-103", D(6, "Feb", 2027), D(12, "Feb", 2027), 1, "TIGHT"),
    ],
)
def test_abc_report_writing(master, code, start, ready, margin, status):
    w = master.report(code)
    assert (w.writing_start, w.report_ready, w.margin_days, w.status) == (start, ready, margin, status)


def test_abc_writing_backlog(master):
    assert [w.code for w in master.writing] == ["GEO-26-101", "GEO-26-102", "GEO-26-103"]
    assert master.total_writer_days == 17.5
    peak, day = master.writing_peak
    assert (peak, day) == (5.0, D(21, "Dec", 2026))
    assert master.writing_overload_days == 0
    # The writing backlog starts on the lab calendar start and ends on a Sunday after it clears.
    assert master.writing_backlog[0].day == master.calendar_start
    assert master.writing_backlog[-1].day.isoweekday() == 7
    assert master.writing_backlog[-1].backlog == 0


def test_reports_finished_on_the_same_day_queue_first_come_first_served_in_list_order():
    cal = office()
    jobs = [
        ReportJob("P1", D(17, "Dec", 2026), 6, D(8, "Jan", 2027)),
        ReportJob("P2", D(17, "Dec", 2026), 2, D(2, "Jan", 2027)),
        ReportJob("P0", D(15, "Dec", 2026), 0, D(31, "Dec", 2026)),
    ]
    rows = run_writing_queue(jobs, MasterSettings(), cal)
    assert [r.code for r in rows] == ["P0", "P1", "P2"]
    p0, p1, p2 = rows
    assert (p0.writing_start, p0.report_ready) == (D(16, "Dec", 2026), D(18, "Dec", 2026))  # 3 days
    assert p1.start == p0.finish == 5  # P1 could start at 4 (after 17 Dec) but waits for P0
    assert (p1.writing_start, p1.report_ready) == (D(19, "Dec", 2026), D(26, "Dec", 2026))
    assert p2.start == p1.finish == 11
    # 4 writer-days: 28, 29, 31 Dec and 2 Jan (30 Dec and 1 Jan are holidays)
    assert (p2.writing_start, p2.report_ready) == (D(28, "Dec", 2026), D(2, "Jan", 2027))
    assert (p2.margin_days, p2.status) == (0, "TIGHT")


def test_more_writers_shorten_the_writing_and_clear_the_backlog_faster():
    cal = office()
    jobs = [ReportJob("P1", D(17, "Dec", 2026), 6, D(8, "Jan", 2027))]
    (one,) = run_writing_queue(jobs, MasterSettings(), cal)
    (two,) = run_writing_queue(jobs, MasterSettings(report_writers=2), cal)
    assert (one.finish - one.start, two.finish - two.start) == (6, 3)
    assert two.report_ready == D(21, "Dec", 2026)  # 18, 19, 21 Dec
    arrivals = [(D(18, "Dec", 2026), 6.0)]
    b1 = daily_backlog(arrivals, cal, D(14, "Dec", 2026), capacity=1.0)
    b2 = daily_backlog(arrivals, cal, D(14, "Dec", 2026), capacity=2.0)
    assert [d.backlog for d in b2 if d.day >= D(18, "Dec", 2026)] == [4, 2, 2, 0]  # Sun 20 Dec: none done
    assert len(b1) > len(b2)


def test_report_late_when_ready_after_the_deadline():
    cal = office()
    (r,) = run_writing_queue([ReportJob("P", D(17, "Dec", 2026), 4, D(21, "Dec", 2026))], MasterSettings(), cal)
    assert r.report_ready == D(23, "Dec", 2026)
    assert (r.margin_days, r.status) == (-2, "LATE")


def test_writing_overload_days_use_the_report_writing_thresholds(abc_rows):
    m = run_lab_master(abc_rows, settings=MasterSettings(report_overload_backlog=4))
    at_overload = [d.day for d in m.writing_backlog if d.backlog >= 4]
    # A arrives Mon 21 Dec (6 - 1 = 5, then 4); B Wed 6 Jan (5.5 - 1); C Sat 6 Feb (6 - 1 = 5,
    # still 5 on Sunday when nobody writes, then 4).
    assert at_overload == [
        D(21, "Dec", 2026), D(22, "Dec", 2026), D(6, "Jan", 2027),
        D(6, "Feb", 2027), D(7, "Feb", 2027), D(8, "Feb", 2027),
    ]
    assert m.writing_overload_days == 6
    assert m.report_overload_backlog == 4


def test_done_projects_are_left_out_of_report_writing(abc_rows):
    m = run_lab_master(abc_rows, tracker=[TrackerEntry(code="GEO-26-101", status="Done")])
    assert [w.code for w in m.writing] == ["GEO-26-102", "GEO-26-103"]
    with pytest.raises(KeyError):
        m.report("GEO-26-101")


def test_lab_backlog_still_clears_one_lab_day_per_lab_day(abc_rows):
    m = run_lab_master(abc_rows)
    assert {d.capacity for d in m.backlog} == {0.0, 1.0}
    assert round(m.peak_backlog[0], 2) == 14.45  # golden value unchanged
