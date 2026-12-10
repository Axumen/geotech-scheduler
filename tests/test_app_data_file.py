"""The data file outlives the program: every GeoSched must keep reading files saved by older ones.

``tests/data/geosched-data-format<N>.json`` are real files written by the version that introduced
format N. Never edit or delete them. When the stored format changes: bump ``SCHEMA_VERSION``, add a
migration, save a new sample file and add it to ``SAMPLES``.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from conftest import D
from geosched_app import __version__
from geosched_app.service import compute
from geosched_app.workspace import (
    KEEP_BACKUPS,
    MIGRATIONS,
    SCHEMA_VERSION,
    DataFileError,
    Workspace,
    backup_dir,
    backup_file,
    example_workspace,
    load_workspace,
    open_data_file,
    read_workspace,
    save_workspace,
)

DATA = Path(__file__).parent / "data"
SAMPLES = {v: DATA / f"geosched-data-format{v}.json" for v in (1, 2, 3, 4)}


def test_every_format_has_a_sample_file_and_a_migration():
    assert sorted(SAMPLES) == list(range(1, SCHEMA_VERSION + 1))
    assert sorted(MIGRATIONS) == list(range(1, SCHEMA_VERSION))
    for version, path in SAMPLES.items():
        assert json.loads(path.read_text(encoding="utf-8"))["schema_version"] == version


@pytest.mark.parametrize("version", sorted(SAMPLES))
def test_old_sample_files_load_with_all_their_data(version):
    """The sample holds one of each kind of user edit; all of it must survive the upgrade."""
    ws, original = read_workspace(SAMPLES[version])
    assert original == version and ws.schema_version == SCHEMA_VERSION
    assert [p.code for p in ws.projects] == ["GEO-26-101", "GEO-26-102", "GEO-26-103"]
    a = ws.project("GEO-26-101")
    assert a.actual == {"mobilization_start": D(16, "Nov", 2026), "field_complete": D(8, "Dec", 2026)}
    assert [(x.day, x.description, x.field, x.lab) for x in a.exceptions] == [
        (D(22, "Nov", 2026), "Sunday worked on site", "Work", None)]
    assert ws.project("GEO-26-102").status == "Done"
    bh6 = ws.project("GEO-26-103").boreholes[-1]
    assert (bh6.bh_id, bh6.rig, bh6.soil_depth_m, bh6.rock_length_m, bh6.difficulty) == ("BH-6", 3, 12, 10, None)
    assert sum(len(p.boreholes) for p in ws.projects) == 17
    assert ws.settings.holidays[-1].day == D(12, "Jun", 2027)
    assert ws.settings.holidays[-1].description == "Independence Day"
    assert ws.settings.master.busy_backlog == 6.0
    assert ws.settings.report.period_days == 28
    # Format 3 added the report-writing settings; format 4 replaced its backlog levels by load levels.
    # Older files get the values of the time.
    m = ws.settings.master
    assert (m.report_writers, m.report_base_days, m.report_overload_pct, m.report_tight_days) == (1.0, 3.0, 1.0, 2)
    assert m.report_days_per_borehole == (0.75 if version >= 3 else 0.5)
    assert m.report_busy_pct == (0.7 if version >= 4 else 0.8)

    r = compute(ws)
    assert all(p.error is None for p in r.projects)
    assert r.master.excluded_codes == ("GEO-26-102",)
    est = r.result("GEO-26-101").estimate  # the worked Sunday brings field completion forward a day
    assert (est.field.field_complete, est.lab_complete, est.report_deadline) == (
        D(4, "Dec", 2026), D(17, "Dec", 2026), D(7, "Jan", 2027))


@pytest.mark.parametrize("version", sorted(SAMPLES))
def test_upgraded_file_saves_in_the_current_format_and_reads_back_equal(version, tmp_path):
    ws = load_workspace(SAMPLES[version])
    path = tmp_path / "data.json"
    save_workspace(ws, path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == SCHEMA_VERSION and raw["saved_by"] == f"GeoSched {__version__}"
    again, original = read_workspace(path)
    assert original == SCHEMA_VERSION
    assert again.model_dump(exclude={"saved_by"}) == ws.model_dump(exclude={"saved_by"})


def test_opening_an_old_file_backs_it_up_first_and_says_so(tmp_path):
    path = tmp_path / "geosched-data.json"
    path.write_bytes(SAMPLES[1].read_bytes())
    opened = open_data_file(path)
    assert opened.error is None and opened.path == path
    assert "GeoSched 0.2.0" in opened.notice and "upgraded" in opened.notice
    copies = list(backup_dir(path).iterdir())
    assert len(copies) == 1 and copies[0].name.endswith(" before upgrade from format 1.json")
    assert copies[0].read_bytes() == SAMPLES[1].read_bytes()
    assert path.read_bytes() == SAMPLES[1].read_bytes()  # opening alone never writes the file


def test_a_current_file_opens_without_notice_or_backup(tmp_path):
    path = tmp_path / "data.json"
    save_workspace(example_workspace(), path)
    opened = open_data_file(path)
    assert opened.error is None and opened.notice is None
    assert not backup_dir(path).exists()


def test_a_missing_file_starts_an_empty_workspace_there(tmp_path):
    opened = open_data_file(tmp_path / "new.json")
    assert opened.path == tmp_path / "new.json" and opened.ws.projects == [] and opened.error is None


def test_a_file_from_a_newer_version_is_refused_and_left_untouched(tmp_path):
    raw = json.loads(SAMPLES[1].read_text(encoding="utf-8"))
    raw.update(schema_version=SCHEMA_VERSION + 1, saved_by="GeoSched 9.0.0", new_thing=[1, 2])
    path = tmp_path / "future.json"
    text = json.dumps(raw)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(DataFileError, match=r"(?s)GeoSched 9\.0\.0.*latest GeoSched\.exe"):
        read_workspace(path)
    opened = open_data_file(path)
    assert opened.path is None and "left untouched" in opened.error
    assert path.read_text(encoding="utf-8") == text
    assert not backup_dir(path).exists()


@pytest.mark.parametrize("content, message", [
    ("{not json", "damaged"),
    ("[1, 2]", "not a GeoSched data file"),
    ('{"hello": 1}', "not a GeoSched data file"),
    ('{"schema_version": "x", "projects": []}', "unknown format"),
])
def test_unusable_files_give_a_plain_message(tmp_path, content, message):
    path = tmp_path / "bad.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(DataFileError, match=message):
        read_workspace(path)


def test_bad_values_are_listed_by_where_they_are(tmp_path):
    raw = json.loads(SAMPLES[1].read_text(encoding="utf-8"))
    raw["projects"][0]["boreholes"][0]["rig"] = 0
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(DataFileError, match="projects › 0 › boreholes › 0 › rig"):
        read_workspace(path)


def test_backups_rotate_but_labelled_backups_are_kept(tmp_path):
    path = tmp_path / "geosched-data.json"
    save_workspace(Workspace(), path)
    t0 = dt.datetime(2026, 12, 9, 8, 0, 0)
    backup_file(path, label="before upgrade from format 1", now=t0)
    for i in range(KEEP_BACKUPS + 5):
        backup_file(path, now=t0 + dt.timedelta(minutes=i + 1))
    names = sorted(p.name for p in backup_dir(path).iterdir())
    assert len(names) == KEEP_BACKUPS + 1
    assert "geosched-data 2026-12-09 080000 before upgrade from format 1.json" in names
    assert "geosched-data 2026-12-09 080100.json" not in names  # oldest automatic ones pruned
    newest = t0 + dt.timedelta(minutes=KEEP_BACKUPS + 5)
    assert f"geosched-data {newest:%Y-%m-%d %H%M%S}.json" in names


def test_backup_in_the_same_second_does_not_overwrite(tmp_path):
    path = tmp_path / "d.json"
    save_workspace(Workspace(), path)
    now = dt.datetime(2026, 12, 9, 8, 0, 0)
    first, second = backup_file(path, now=now), backup_file(path, now=now)
    assert first != second and first.exists() and second.exists()
    assert backup_file(tmp_path / "missing.json") is None


def test_save_with_backup_copies_the_previous_file(tmp_path):
    path = tmp_path / "data" / "geosched.json"
    ws = example_workspace()
    save_workspace(ws, path)
    before = path.read_bytes()
    ws.project("GEO-26-102").status = "Done"
    save_workspace(ws, path, backup=True)
    copies = list(backup_dir(path).iterdir())
    assert len(copies) == 1 and copies[0].read_bytes() == before
    assert not path.with_name("geosched.json.tmp").exists()


def test_workspace_refuses_raw_old_data_without_upgrade():
    raw = json.loads(SAMPLES[1].read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="read_workspace"):
        Workspace.model_validate(raw)
