"""Desktop app smoke tests (Qt offscreen): edits through the real tables recalculate and save."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from openpyxl import load_workbook  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

from conftest import D  # noqa: E402
from geosched_app.export import export_workbook  # noqa: E402
from geosched_app.main import make_app  # noqa: E402
from geosched_app.ui.main_window import MainWindow  # noqa: E402
from geosched_app.workspace import backup_dir, example_workspace, load_workspace, open_data_file  # noqa: E402

FORMAT1 = Path(__file__).parent / "data" / "geosched-data-format1.json"


@pytest.fixture(scope="module")
def qapp():
    return make_app(["test"])


@pytest.fixture
def win(qapp, tmp_path):
    w = MainWindow(example_workspace(), tmp_path / "data.json", remember=False)
    w._today_override = D(7, "Dec", 2026)
    w.changed()
    yield w
    w.close()


def set_cell(model, row: int, header: str, value) -> bool:
    col = next(i for i, c in enumerate(model.cols) if c.header == header)
    return model.setData(model.index(row, col), value, Qt.EditRole)


def cell(model, row: int, header: str) -> str:
    col = next(i for i, c in enumerate(model.cols) if c.header == header)
    return model.data(model.index(row, col), Qt.DisplayRole)


def test_every_page_renders(win):
    for i in range(4):
        win.show_page(i)
        assert not win.grab().isNull()
    win.open_project("GEO-26-101")
    for t in range(win.project_page.tabs.count()):
        win.project_page.tabs.setCurrentIndex(t)
        assert not win.grab().isNull()
    assert win.dashboard.t_peak.value.text() == "14.45"
    assert win.dashboard.t_today.value.text() == "14.45"


def test_borehole_edit_recalculates_and_saves(win, tmp_path):
    win.open_project("GEO-26-101")
    page = win.project_page
    assert page.t_field.value.text() == "05-Dec-26"
    assert set_cell(page.bh_model, 3, "f", "")  # BH-4 difficulty 1.2 -> blank (1.0)
    assert page.t_field.value.text() != "05-Dec-26"
    assert win.ws.project("GEO-26-101").boreholes[3].difficulty is None
    win.save_now()
    assert load_workspace(tmp_path / "data.json").project("GEO-26-101").boreholes[3].difficulty is None


def test_bad_input_is_rejected_with_a_message(win):
    win.open_project("GEO-26-101")
    page = win.project_page
    assert not set_cell(page.bh_model, 0, "f", "abc")
    assert not set_cell(page.bh_model, 0, "f", "-1")
    assert win.ws.project("GEO-26-101").boreholes[0].difficulty == 1.0


def test_duplicate_bh_id_shows_banner_and_drops_from_queue(win):
    win.open_project("GEO-26-101")
    page = win.project_page
    assert set_cell(page.bh_model, 1, "BH ID", "BH-1")
    assert page.banner.isVisibleTo(page) and "duplicate" in page.banner.text()
    assert win.result.load("GEO-26-101") is None
    win.show_page(0)
    assert "GEO-26-101" in win.dashboard.warnings.text()


def test_done_switch_from_projects_table(win):
    win.show_page(1)
    model = win.projects.model
    row = next(i for i, r in enumerate(model.rows) if r.code == "GEO-26-102")
    assert set_cell(model, row, "Status", "Done")
    assert win.result.master.excluded_codes == ("GEO-26-102",)
    assert cell(model, row, "Flag").endswith("Done")
    win.projects.show_done.setChecked(False)
    assert [r.code for r in model.rows] == ["GEO-26-101", "GEO-26-103"]


def test_holiday_edit_moves_dates(win):
    win.show_page(3)
    model = win.settings_page.hol_model
    row = next(i for i, e in enumerate(model.rows) if e.day == D(30, "Nov", 2026))
    assert set_cell(model, row, "Field", "")
    assert win.result.result("GEO-26-101").estimate.field.field_complete == D(4, "Dec", 2026)
    # a second row on an existing date is refused and the list is left unchanged
    assert set_cell(model, row, "Date", D(8, "Dec", 2026))
    assert len({e.day for e in win.ws.settings.holidays}) == len(win.ws.settings.holidays)


def test_settings_form_changes_project(win):
    win.open_project("GEO-26-101")
    page = win.project_page
    page.forms["report"].editors["period_days"].setValue(32)
    assert win.result.result("GEO-26-101").estimate.report_deadline == D(11, "Jan", 2027)


def test_milestone_actual_and_variance(win):
    win.open_project("GEO-26-101")
    model = win.project_page.ms_model
    row = next(i for i, m in enumerate(model.rows) if m.milestone == "field_complete")
    assert set_cell(model, row, "Actual", "08-Dec-26")
    assert cell(model, row, "Variance") == "+3 days (late)"
    assert not set_cell(model, row, "Actual", "8/12/2026")  # ambiguous format refused
    assert set_cell(model, row, "Actual", "")
    assert "field_complete" not in win.ws.project("GEO-26-101").actual


def test_new_project_rename_and_delete(win):
    rec = win.ws.new_project("J-9", "New site", D(4, "Jan", 2027), n_boreholes=2, n_rigs=1)
    win.changed()
    win.open_project(rec.code)
    page = win.project_page
    page.e_code.setText("J-10")
    page._rename()
    assert win.ws.has_code("J-10") and not win.ws.has_code("J-9")
    win.ws.delete_project("J-10")
    win.changed()
    assert win.stack.currentIndex() == 1  # back on the Projects page


def test_unreadable_file_is_never_overwritten(tmp_path):
    bad = tmp_path / "broken.json"
    bad.write_text("{not json", encoding="utf-8")
    opened = open_data_file(bad)
    assert opened.path is None and "left untouched" in opened.error
    assert bad.read_text(encoding="utf-8") == "{not json"


def test_window_opens_an_old_data_file_and_saves_it_upgraded(win, tmp_path):
    old = tmp_path / "old" / "geosched-data.json"
    old.parent.mkdir()
    old.write_bytes(FORMAT1.read_bytes())
    opened = win.load_path(old)
    assert opened.error is None and opened.notice
    assert win.path == old and [p.code for p in win.ws.projects] == ["GEO-26-101", "GEO-26-102", "GEO-26-103"]
    assert win.result.master.excluded_codes == ("GEO-26-102",)
    win.ws.project("GEO-26-101").name = "Renamed"
    win.changed()
    win.save_now()
    again = load_workspace(old)
    assert again.project("GEO-26-101").name == "Renamed"
    names = sorted(p.name for p in backup_dir(old).iterdir())
    assert len(names) == 2  # the original before the upgrade + the automatic backup before the first save
    assert any(n.endswith(" before upgrade from format 1.json") for n in names)


def test_backup_copy_keeps_working_on_the_same_file(win, tmp_path):
    working = win.path
    copy = tmp_path / "copy.json"
    assert win.write_backup_copy(copy)
    assert win.path == working and copy.exists()
    assert [p.code for p in load_workspace(copy).projects] == [p.code for p in win.ws.projects]


def test_edits_without_a_data_file_are_flagged(qapp):
    w = MainWindow(example_workspace(), None, remember=False)
    w.ws.project("GEO-26-101").name = "x"
    w.changed()
    assert w._unsaved and "Not saved" in w.save_state.text()
    w._unsaved = False  # don't prompt on close in the test
    w.close()


def test_excel_export(win, tmp_path):
    out = tmp_path / "results.xlsx"
    export_workbook(win.result, out)
    wb = load_workbook(out)
    assert {"Projects", "Boreholes", "Lab queue", "Weekly load", "Daily backlog", "Milestones"} <= set(wb.sheetnames)
    projects = {r[0]: r for r in wb["Projects"].iter_rows(min_row=2, values_only=True)}
    assert projects["GEO-26-102"][5].date() == D(5, "Jan", 2027)
    assert wb["Lab queue"].max_row == 18  # header + 17 deliveries


def test_window_has_the_app_icon(win, qapp):
    from geosched_app.ui.icon import ICON_SIZES, draw_icon

    assert not qapp.windowIcon().isNull() and not win.windowIcon().isNull()
    sizes = {(s.width(), s.height()) for s in qapp.windowIcon().availableSizes()}
    assert {(n, n) for n in ICON_SIZES} <= sizes
    small = draw_icon(16)
    assert (small.width(), small.height()) == (16, 16)
    assert small.pixelColor(8, 2).alpha() > 0 and small.pixelColor(0, 0).alpha() == 0  # rounded corner


def test_every_setting_has_a_note_and_every_page_has_notes(win):
    from geosched_app.ui.common import FIELD_SPECS, MASTER_SPECS, PROJECT_LAB_SPECS, REPORT_SPECS
    from geosched_app.ui.notes import PAGE_NOTES, NotesBox, input_note

    for prefix, specs in (("field", FIELD_SPECS), ("lab", PROJECT_LAB_SPECS), ("report", REPORT_SPECS),
                          ("master", MASTER_SPECS)):
        missing = [s.name for s in specs if not input_note(prefix, s.name)]
        assert not missing, f"{prefix} settings without a note: {missing}"
    shown = {box.key for box in win.findChildren(NotesBox)}
    assert shown == set(PAGE_NOTES)
    assert win.project_page.forms["field"].notes["spt_interval_m"].text().startswith("One SPT every")


def test_notes_can_be_hidden_and_shown_again(win):
    from geosched_app.ui.notes import NotesBox, notes_switch

    box = next(b for b in win.findChildren(NotesBox) if b.key == "settings")
    note = win.settings_page.master_form.notes["busy_backlog"]
    try:
        notes_switch().set(False)
        assert box.isHidden() and note.isHidden() and not win.notes_action.isChecked()
        win.notes_action.setChecked(True)
        assert notes_switch().visible and not box.isHidden() and not note.isHidden()
    finally:
        notes_switch().set(True)


def test_user_guide_opens_and_its_worked_examples_match_the_engine(win):
    from geosched_app.ui.notes import GUIDE_HTML

    win.show_guide()
    assert win.guide is not None and "GeoSched user guide" in win.guide.browser.toPlainText()
    est = win.result.result("GEO-26-101").estimate
    bh1 = est.boreholes[0]
    assert f"{bh1.schedule.days:.2f} working days" in GUIDE_HTML  # 30 m soil, 2 UD
    assert f"{est.field.total_field:.2f} working days" in GUIDE_HTML
    assert est.field.field_complete.strftime("%a %d %b %Y").replace(" 0", " ") in GUIDE_HTML
    assert est.report_deadline.strftime("%a %d %b %Y").replace(" 0", " ") in GUIDE_HTML
    assert f"{bh1.lab.workload:.1f} lab-days" in GUIDE_HTML
