"""Golden test case: Lab Master with Examples A + B + C (6-day lab, factor 1.0)."""

from __future__ import annotations

import pytest

from conftest import D
from geosched import estimate_project, run_lab_master
from geosched.examples import example_a, example_b, example_c


@pytest.fixture(scope="module")
def master(abc_rows):
    return run_lab_master(abc_rows)


@pytest.mark.parametrize(
    "code, alone, shared, delay",
    [
        ("GEO-26-101", D(17, "Dec", 2026), D(19, "Dec", 2026), 2),
        ("GEO-26-102", D(22, "Dec", 2026), D(5, "Jan", 2027), 14),
        ("GEO-26-103", D(5, "Feb", 2027), D(5, "Feb", 2027), 0),
    ],
)
def test_shared_lab_completion(master, code, alone, shared, delay):
    p = master.project(code)
    assert (p.lab_complete_alone, p.lab_complete_shared, p.delay_days) == (alone, shared, delay)
    assert p.status == "OK"


def test_backlog_and_load(master):
    peak, peak_day = master.peak_backlog
    assert round(peak, 2) == 14.45
    assert peak_day == D(7, "Dec", 2026)
    assert master.overload_days == 14
    assert round(master.total_workload, 2) == 43.45
    week = master.busiest_week
    assert week.week_start == D(30, "Nov", 2026)
    assert round(week.load * 100) == 256


def test_calendar_starts_on_monday_of_earliest_delivery(master):
    assert master.calendar_start == D(23, "Nov", 2026)
    assert master.backlog[0].day == master.calendar_start
    assert master.backlog[-1].day.isoweekday() == 7  # padded to whole weeks


def test_no_warnings(master):
    assert master.warnings == ()


def test_lab_master_with_only_a_reproduces_drilling_sheet():
    est = estimate_project(example_a())
    m = run_lab_master(est.lab_export())
    for row in est.boreholes:
        q = m.batch("GEO-26-101", row.bh_id)
        assert (q.lab_start, q.lab_complete) == (row.lab.lab_start, row.lab.lab_complete), row.bh_id
    assert m.project("GEO-26-101").lab_complete_shared == est.lab_complete


@pytest.mark.parametrize("example", [example_b, example_c])
def test_lab_master_alone_matches_each_drilling_sheet(example):
    est = estimate_project(example())
    m = run_lab_master(est.lab_export())
    assert m.project(est.project.code).delay_days == 0
