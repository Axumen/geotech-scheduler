"""Golden test case: Example A (GEO-26-101), current defaults. Values from CLAUDE.md."""

from __future__ import annotations

import pytest

from conftest import D, set_exception, with_updates
from geosched import ReportSettings, estimate_project
from geosched.examples import example_a

BH = ["BH-1", "BH-2", "BH-3", "BH-4", "BH-5", "BH-6"]


def test_working_days_per_borehole(est_a):
    assert [round(r.schedule.days, 2) for r in est_a.boreholes] == [3.39, 3.83, 3.39, 4.72, 3.39, 3.71]


@pytest.mark.parametrize(
    "bh, start, finish",
    [
        ("BH-1", D(18, "Nov", 2026), D(21, "Nov", 2026)),
        ("BH-2", D(21, "Nov", 2026), D(26, "Nov", 2026)),
        ("BH-3", D(26, "Nov", 2026), D(1, "Dec", 2026)),
        ("BH-4", D(18, "Nov", 2026), D(23, "Nov", 2026)),
        ("BH-5", D(23, "Nov", 2026), D(27, "Nov", 2026)),
        ("BH-6", D(27, "Nov", 2026), D(2, "Dec", 2026)),
    ],
)
def test_drilling_dates(est_a, bh, start, finish):
    s = est_a.borehole(bh).schedule
    assert (s.start_date, s.finish_date) == (start, finish)


def test_field_totals(est_a):
    f = est_a.field
    assert round(f.drilling_period, 2) == 11.82
    assert round(f.contingency_days, 2) == 1.77
    assert round(f.total_field, 2) == 16.59
    assert f.field_complete == D(5, "Dec", 2026)
    assert f.field_complete.strftime("%a") == "Sat"
    assert f.mobilization_start == D(16, "Nov", 2026)
    assert f.drilling_start == D(18, "Nov", 2026)
    assert f.drilling_complete == D(2, "Dec", 2026)


def test_contingency_and_demobilization_periods(est_a):
    f = est_a.field
    # mob + drill = 13.82 -> contingency from FieldDate(14) to FieldDate(ROUNDUP(15.59) = 16)
    assert (f.contingency_start, f.contingency_end) == (D(2, "Dec", 2026), D(4, "Dec", 2026))
    assert f.demobilization_start == D(4, "Dec", 2026)  # FieldDate(INT(15.59) + 1)


def test_deliveries(est_a):
    expected = [D(23, "Nov", 2026), D(27, "Nov", 2026), D(2, "Dec", 2026),
                D(24, "Nov", 2026), D(28, "Nov", 2026), D(3, "Dec", 2026)]
    assert [r.delivered for r in est_a.boreholes] == expected
    assert est_a.first_delivered == D(23, "Nov", 2026)


def test_lab_workload(est_a):
    assert round(est_a.lab_workload, 2) == 16.25


@pytest.mark.parametrize(
    "bh, start, complete",
    [
        ("BH-1", D(23, "Nov", 2026), D(28, "Nov", 2026)),
        ("BH-2", D(28, "Nov", 2026), D(5, "Dec", 2026)),
        ("BH-3", D(5, "Dec", 2026), D(14, "Dec", 2026)),
        ("BH-4", D(26, "Nov", 2026), D(3, "Dec", 2026)),
        ("BH-5", D(2, "Dec", 2026), D(10, "Dec", 2026)),
        ("BH-6", D(10, "Dec", 2026), D(17, "Dec", 2026)),
    ],
)
def test_lab_alone_dates(est_a, bh, start, complete):
    lab = est_a.borehole(bh).lab
    assert (lab.lab_start, lab.lab_complete) == (start, complete)


def test_lab_complete_and_report_deadline(est_a):
    assert est_a.lab_complete == D(17, "Dec", 2026)
    assert est_a.report_deadline == D(8, "Jan", 2027)  # 30 days + 4 Lab/Office-Off holidays
    assert est_a.report_deadline.strftime("%a") == "Fri"


# --- variants ---------------------------------------------------------------------------
def test_variant_working_days_mode_20():
    p = with_updates(example_a(), report=ReportSettings(mode="working", period_days=20))
    assert estimate_project(p).report_deadline == D(2, "Jan", 2027)


def test_variant_saturday_12_dec_lab_off():
    p = set_exception(example_a(), D(12, "Dec", 2026), lab="Off")
    e = estimate_project(p)
    assert e.lab_complete == D(18, "Dec", 2026)
    assert e.report_deadline == D(9, "Jan", 2027)  # a Saturday deadline stays


def test_variant_report_32_days_sunday_rolls_to_monday():
    p = with_updates(example_a(), report=ReportSettings(period_days=32))
    assert estimate_project(p).report_deadline == D(11, "Jan", 2027)


def test_variant_sunday_roll_skips_off_holiday():
    p = with_updates(example_a(), report=ReportSettings(period_days=32))
    p = set_exception(p, D(11, "Jan", 2027), lab="Off")
    assert estimate_project(p).report_deadline == D(12, "Jan", 2027)


def test_variant_clearing_field_off_on_30_nov_shifts_dates_only():
    p = set_exception(example_a(), D(30, "Nov", 2026), field=None, lab="Off")
    e = estimate_project(p)
    assert e.field.field_complete == D(4, "Dec", 2026)
    assert round(e.field.total_field, 2) == 16.59
