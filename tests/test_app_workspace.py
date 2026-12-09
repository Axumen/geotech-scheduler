"""Desktop-app data layer: workspace file, holiday merge, compute service."""

from __future__ import annotations

import datetime as dt

import pytest
from pydantic import ValidationError

from conftest import D
from geosched import CalendarException
from geosched_app.service import compute
from geosched_app.workspace import (
    Workspace,
    example_workspace,
    load_workspace,
    merge_exceptions,
    save_workspace,
)


def test_examples_in_workspace_reproduce_golden_values():
    r = compute(example_workspace())
    a = r.result("GEO-26-101").estimate
    assert (a.field.field_complete, a.lab_complete, a.report_deadline) == (
        D(5, "Dec", 2026), D(17, "Dec", 2026), D(8, "Jan", 2027))
    assert r.load("GEO-26-102").lab_complete_shared == D(5, "Jan", 2027)
    peak, day = r.master.peak_backlog
    assert (round(peak, 2), day) == (14.45, D(7, "Dec", 2026))


def test_save_and_load_round_trip(tmp_path):
    ws = example_workspace()
    ws.project("GEO-26-101").actual["field_complete"] = D(7, "Dec", 2026)
    ws.project("GEO-26-102").status = "Done"
    path = tmp_path / "data" / "geosched.json"
    save_workspace(ws, path)
    save_workspace(ws, path, backup=True)
    assert len(list((path.parent / "backups").iterdir())) == 1
    assert not path.with_name("geosched.json.tmp").exists()
    again = load_workspace(path)
    assert again.saved_by.startswith("GeoSched ")
    assert again.model_dump(exclude={"saved_by"}) == ws.model_dump(exclude={"saved_by"})
    assert compute(again).master.excluded_codes == ("GEO-26-102",)


def test_project_rows_replace_holiday_rows_on_the_same_date():
    holidays = [CalendarException(day=D(30, "Nov", 2026), field="Off", lab="Off")]
    own = [CalendarException(day=D(30, "Nov", 2026), field=None, lab="Off"),
           CalendarException(day=D(22, "Nov", 2026), field="Work")]
    merged = merge_exceptions(holidays, own)
    assert [(e.day, e.field, e.lab) for e in merged] == [
        (D(22, "Nov", 2026), "Work", None), (D(30, "Nov", 2026), None, "Off")]


def test_project_override_shifts_only_that_project():
    ws = example_workspace()
    a = ws.project("GEO-26-101")
    a.exceptions = [CalendarException(day=D(30, "Nov", 2026), description="site works", lab="Off")]
    r = compute(ws)
    assert r.result("GEO-26-101").estimate.field.field_complete == D(4, "Dec", 2026)
    assert r.result("GEO-26-102").estimate.field.field_complete == D(14, "Dec", 2026)


def test_invalid_project_is_reported_and_left_out_of_the_lab_master():
    ws = example_workspace()
    ws.project("GEO-26-103").boreholes = []
    r = compute(ws)
    assert "borehole" in r.result("GEO-26-103").error
    assert r.load("GEO-26-103") is None
    assert r.load("GEO-26-101").lab_complete_shared == D(19, "Dec", 2026)


def test_new_duplicate_rename_delete():
    ws = Workspace()
    rec = ws.new_project("J-1", "Site", D(16, "Nov", 2026), n_boreholes=4, n_rigs=2)
    assert [b.rig for b in rec.boreholes] == [1, 2, 1, 2]
    with pytest.raises(ValueError):
        ws.new_project("J-1", "again", D(16, "Nov", 2026))
    copy = ws.duplicate_project("J-1")
    assert copy.code == "J-1-copy" and copy.boreholes == rec.boreholes
    ws.rename_project("J-1-copy", "J-2")
    with pytest.raises(ValueError):
        ws.rename_project("J-2", "J-1")
    ws.delete_project("J-1")
    assert [p.code for p in ws.projects] == ["J-2"]


def test_duplicate_codes_and_holiday_dates_are_rejected():
    ws = example_workspace()
    with pytest.raises(ValidationError):
        Workspace.model_validate({**ws.model_dump(), "projects": [ws.projects[0].model_dump()] * 2})
    before = list(ws.settings.holidays)
    day = CalendarException(day=dt.date(2027, 1, 1), lab="Off")
    with pytest.raises(ValidationError):
        ws.settings.holidays = [day, day]
    assert ws.settings.holidays == before  # a rejected edit leaves the old list
    rec = ws.projects[0]
    with pytest.raises(ValidationError):
        rec.exceptions = [day, day]
    assert rec.exceptions == []


def test_master_uses_holiday_list():
    ws = example_workspace()
    ws.settings.holidays = []
    assert compute(ws).master.calendar_start is not None
    assert ws.master_settings().exceptions == ()
