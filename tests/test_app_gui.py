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
    assert projects["GEO-26-101"][10].date() == D(26, "Dec", 2026)  # report ready
    writing = [r for r in wb["Report writing"].iter_rows(min_row=2, values_only=True)]
    assert [(r[1], r[4], r[7], r[8], r[10].date(), r[12]) for r in writing] == [
        ("GEO-26-101", 15, 0.4, "OK", D(26, "Dec", 2026), "OK"),
        ("GEO-26-102", 11, 0.5, "OK", D(11, "Jan", 2027), "OK"),
        ("GEO-26-103", 8, 0.75, "OK", D(11, "Feb", 2027), "OK")]
    load = {r[0].date(): r for r in wb["Writing load"].iter_rows(min_row=2, values_only=True)}
    assert load[D(5, "Jan", 2027)][2:] == (0.9, "GEO-26-101 0.40, GEO-26-102 0.50", "Busy")
    assert [r[13] for r in writing] == [0, 0, 0]
    hand = {r[0].date(): r for r in wb["Work on hand"].iter_rows(min_row=2, values_only=True)}
    assert len(hand) == len(win.result.master.writing_on_hand)
    assert hand[D(19, "Dec", 2026)][1:] == ("Yes", 6, 0, 5, "GEO-26-101 6.00", "GEO-26-101 6.00", "OK")
    assert hand[D(20, "Dec", 2026)][1:5] == ("No", 5, 0, 5)
    assert hand[D(7, "Dec", 2026)][2:] == (0, 0, 0, None, None, None)


def test_window_has_the_app_icon(win, qapp):
    from geosched_app.ui.icon import ICON_SIZES, draw_icon

    assert not qapp.windowIcon().isNull() and not win.windowIcon().isNull()
    sizes = {(s.width(), s.height()) for s in qapp.windowIcon().availableSizes()}
    assert {(n, n) for n in ICON_SIZES} <= sizes
    small = draw_icon(16)
    assert (small.width(), small.height()) == (16, 16)
    assert small.pixelColor(8, 2).alpha() > 0 and small.pixelColor(0, 0).alpha() == 0  # rounded corner


def test_every_setting_has_a_note_and_every_page_has_notes(win):
    from geosched_app.ui.common import FIELD_SPECS, MASTER_SPECS, PROJECT_LAB_SPECS, REPORT_SPECS, WRITING_SPECS
    from geosched_app.ui.notes import PAGE_NOTES, NotesBox, input_note

    for prefix, specs in (("field", FIELD_SPECS), ("lab", PROJECT_LAB_SPECS), ("report", REPORT_SPECS),
                          ("master", MASTER_SPECS), ("master", WRITING_SPECS)):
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
    w = win.result.report("GEO-26-101")  # A with B and C in the queue
    for d in (w.lab_complete, w.writing_start, w.report_ready, w.deadline):
        assert d.strftime("%a %d %b %Y").replace(" 0", " ") in GUIDE_HTML
    flat = " ".join(GUIDE_HTML.split())
    assert f"{w.period_days} office days" in flat
    assert f"= {w.writer_days:g} writer-days → {w.writer_days:g} ÷ {w.period_days} = {w.load:.2f}" in flat
    assert f"{w.margin_days} days before the deadline" in flat
    peak, _day = win.result.master.writing_peak
    assert f"= {peak:.2f} a day (Busy)" in flat
    on_hand, day = win.result.master.on_hand_peak
    assert f"The most work on hand is {on_hand:g} writer-days, on {long_date(day)}" in flat
    assert win.result.master.writer_days_short == 0 and "no report has to wait" in flat


def long_date(d) -> str:
    return d.strftime("%a %d %b %Y").replace(" 0", " ")


# --- sorting, Enter moves down, report writing --------------------------------------------
def headers(model) -> list[str]:
    return [c.header for c in model.cols]


def column(model, header: str) -> list[str]:
    return [cell(model, r, header) for r in range(model.rowCount())]


def click_heading(table, header: str) -> None:
    """A real mouse click on a column heading (Qt cycles ascending -> descending -> data order)."""
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    hv = table.horizontalHeader()
    i = headers(table.model()).index(header)
    x = hv.sectionViewportPosition(i) + hv.sectionSize(i) // 2
    QTest.mouseClick(hv.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, hv.height() // 2))


def test_tables_start_in_data_order_and_sort_by_heading_click(win):
    win.show()
    win.open_project("GEO-26-101")
    page = win.project_page
    model, table = page.bh_model, page.bh_table
    assert table.isSortingEnabled() and not model.is_sorted
    assert column(model, "BH ID") == ["BH-1", "BH-2", "BH-3", "BH-4", "BH-5", "BH-6"]
    click_heading(table, "Working days")
    assert model.is_sorted
    assert column(model, "Working days") == ["3.39", "3.39", "3.39", "3.71", "3.83", "4.72"]
    assert column(model, "BH ID")[:3] == ["BH-1", "BH-3", "BH-5"]  # ties keep the drilling order
    assert not any(b.isEnabled() for b in page.move_buttons)
    click_heading(table, "Working days")
    assert column(model, "BH ID") == ["BH-4", "BH-2", "BH-6", "BH-1", "BH-3", "BH-5"]
    # sorting never changes the drilling order (the schedule)
    assert [b.bh_id for b in win.ws.project("GEO-26-101").boreholes] == [f"BH-{i}" for i in range(1, 7)]
    assert page.t_field.value.text() == "05-Dec-26"
    click_heading(table, "Working days")  # third click: back to the data order
    assert not model.is_sorted and column(model, "BH ID")[0] == "BH-1"
    assert all(b.isEnabled() for b in page.move_buttons)


def test_editing_a_sorted_table_edits_the_right_row_and_holds_the_order(win):
    win.show()
    win.open_project("GEO-26-101")
    page = win.project_page
    model, table = page.bh_model, page.bh_table
    click_heading(table, "Soil (m)")
    assert column(model, "BH ID") == ["BH-4", "BH-2", "BH-6", "BH-1", "BH-3", "BH-5"]
    assert set_cell(model, 0, "Soil (m)", 40.0)  # first row shown = BH-4
    bhs = win.ws.project("GEO-26-101").boreholes
    assert (bhs[3].bh_id, bhs[3].soil_depth_m) == ("BH-4", 40.0)
    assert column(model, "BH ID")[0] == "BH-4"  # held in place while editing, as in Excel
    click_heading(table, "Soil (m)")  # descending: sorted again
    assert column(model, "BH ID")[0] == "BH-4" and column(model, "Soil (m)")[0] == "40.00"
    table.selectRow(5)  # Remove selected removes the row shown there, not data row 5
    shown_last = model.row_at(5).bh_id
    assert shown_last != win.ws.project("GEO-26-101").boreholes[5].bh_id
    page._remove_bh()
    assert shown_last not in [b.bh_id for b in win.ws.project("GEO-26-101").boreholes]


def test_sorted_dashboard_and_projects_rows_open_the_right_project(win):
    win.show()
    dash = win.dashboard
    click_heading(dash.projects_table, "Lab complete (shared lab)")
    click_heading(dash.projects_table, "Lab complete (shared lab)")  # latest first
    assert column(dash.projects_model, "Project") == ["GEO-26-103", "GEO-26-102", "GEO-26-101"]
    dash.projects_table.doubleClicked.emit(dash.projects_model.index(0, 0))
    assert win.project_page.code == "GEO-26-103"
    win.show_page(1)
    pp = win.projects
    click_heading(pp.table, "Code")
    click_heading(pp.table, "Code")
    pp.table.selectRow(0)
    assert pp._selected().code == "GEO-26-103"
    # status columns sort by severity, not alphabetically; blanks last
    win.show_page(0)
    click_heading(dash.weeks_table, "Status")
    statuses = column(dash.weeks_model, "Status")
    assert statuses[0] == "✓ OK" and statuses[-1] == "" and statuses[-3] == "✕ OVERLOADED"
    click_heading(dash.weeks_table, "Status")
    assert column(dash.weeks_model, "Status")[:3] == ["✕ OVERLOADED", "✕ OVERLOADED", "▲ Busy"]


def test_natural_sort_of_ids_and_blanks_last():
    from geosched_app.ui.common import Col, RowsModel

    m = RowsModel([Col("ID", lambda r: r[0]), Col("f", lambda r: r[1])])
    m.set_rows([("BH-10", 1.2), ("BH-2", None), ("bh-1", 1.0)])
    m.sort(0, Qt.AscendingOrder)
    assert [r[0] for r in m.view_rows()] == ["bh-1", "BH-2", "BH-10"]
    m.sort(1, Qt.DescendingOrder)
    assert [r[0] for r in m.view_rows()] == ["BH-10", "bh-1", "BH-2"]  # blank last either way
    m.sort(1, Qt.AscendingOrder)
    assert [r[0] for r in m.view_rows()] == ["bh-1", "BH-10", "BH-2"]
    m.sort(-1)
    assert m.view_rows() == m.rows


def open_editor(table):
    """The cell editor the table has open (found directly: offscreen windows may not get focus)."""
    from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit

    editors = [w for kind in (QAbstractSpinBox, QLineEdit, QComboBox) for w in table.viewport().findChildren(kind)
               if w.isVisible() and not isinstance(w.parent(), QAbstractSpinBox)]
    return editors[0] if editors else None


def type_and_enter(qapp, table, text: str, shift: bool = False) -> None:
    from PySide6.QtTest import QTest

    QTest.keyClicks(table, text[0])  # any key starts editing (and types it)
    editor = open_editor(table)
    assert editor is not None, "typing did not open an editor"
    QTest.keyClicks(editor, text[1:])
    QTest.keyClick(editor, Qt.Key_Return, Qt.ShiftModifier if shift else Qt.NoModifier)
    qapp.processEvents()  # Qt commits Enter through a queued call


def test_type_enter_type_enter_fills_a_column(win, qapp):
    win.show()
    win.open_project("GEO-26-101")
    page = win.project_page
    table = page.bh_table
    col = headers(page.bh_model).index("Soil (m)")
    table.setFocus()
    table.setCurrentIndex(page.bh_model.index(0, col))
    for value in ("31", "32", "33"):
        type_and_enter(qapp, table, value)
    soils = [b.soil_depth_m for b in win.ws.project("GEO-26-101").boreholes]
    assert soils[:4] == [31, 32, 33, 20]  # typed over BH-1..3; BH-4 untouched
    assert table.currentIndex().row() == 3 and table.currentIndex().column() == col
    type_and_enter(qapp, table, "21", shift=True)  # Shift+Enter saves and goes back up
    assert win.ws.project("GEO-26-101").boreholes[3].soil_depth_m == 21
    assert table.currentIndex().row() == 2
    # Enter without editing just moves down; Esc cancels an edit
    from PySide6.QtTest import QTest

    QTest.keyClick(table, Qt.Key_Return)
    assert table.currentIndex().row() == 3
    QTest.keyClicks(table, "9")
    QTest.keyClick(open_editor(table), Qt.Key_Escape)
    qapp.processEvents()
    assert win.ws.project("GEO-26-101").boreholes[3].soil_depth_m == 21


def test_enter_moves_down_the_sorted_view(win, qapp):
    win.show()
    win.open_project("GEO-26-101")
    page = win.project_page
    model, table = page.bh_model, page.bh_table
    click_heading(table, "Soil (m)")  # BH-4 20, BH-2 24, BH-6 25, BH-1 30, BH-3 30, BH-5 30
    col = headers(model).index("UD samples")
    table.setFocus()
    table.setCurrentIndex(model.index(0, col))
    for value in ("5", "6"):
        type_and_enter(qapp, table, value)
    ud = {b.bh_id: b.n_ud for b in win.ws.project("GEO-26-101").boreholes}
    assert (ud["BH-4"], ud["BH-2"]) == (5, 6)  # the rows shown, not the data rows 0 and 1
    assert model.row_at(table.currentIndex().row()).bh_id == "BH-6"


def test_report_writing_on_the_dashboard_and_project_page(win):
    dash = win.dashboard
    assert column(dash.writing_model, "Project") == ["GEO-26-101", "GEO-26-102", "GEO-26-103"]
    assert column(dash.writing_model, "Lab done") == column(dash.writing_model, "Start")
    assert column(dash.writing_model, "Days") == ["15", "11", "8"]
    assert column(dash.writing_model, "Per day") == ["0.40", "0.50", "0.75"]
    assert column(dash.writing_model, "Load") == ["✓ OK"] * 3
    assert column(dash.writing_model, "Report ready") == ["26-Dec-26", "11-Jan-27", "11-Feb-27"]
    assert column(dash.writing_model, "Ready") == ["✓ OK"] * 3
    assert dash.t_w_peak.value.text() == "0.90" and "05-Jan-27" in dash.t_w_peak.sub.text()
    assert dash.t_w_over.value.text() == "0" and dash.t_w_risk.value.text() == "0"
    assert dash.writing.days and dash.writing.unit == "writer-days per day"
    assert (dash.writing.busy, dash.writing.overload) == (0.8, 1.0)
    # work on hand: nothing on 7 Dec (A's lab finishes 19 Dec), peak 6 on 19 Dec, nothing short
    assert dash.t_h_today.value.text() == "0" and "nothing to write" in dash.t_h_today.sub.text()
    assert dash.t_h_peak.value.text() == "6" and dash.t_h_peak.sub.text() == "writer-days on 19-Dec-26"
    assert dash.t_h_short.value.text() == "0" and "every report written" in dash.t_h_short.sub.text()
    chart = dash.on_hand_chart
    assert [d.day for d in chart.days] == [d.day for d in win.result.master.writing_on_hand] and chart.days
    i = next(i for i, d in enumerate(chart.days) if d.day == D(19, "Dec", 2026))
    tip = chart.tooltip(i)
    assert "<b>6</b> writer-days at the start" in tip and "New: GEO-26-101 +6" in tip
    assert "Being written: GEO-26-101 (6 left)" in tip and "Check: ✓ OK" in tip
    win._today_override = D(21, "Dec", 2026)
    win.changed()
    assert dash.t_h_today.value.text() == "5"  # at the start of Mon 21 Dec: 1 written on Sat 19, Sun closed
    assert dash.t_h_today.sub.text() == "writer-days · all written 26-Dec-26 · ✓ OK"
    assert not dash.grab().isNull()
    win.open_project("GEO-26-101")
    page = win.project_page
    assert page.t_ready.value.text() == "26-Dec-26" and page.t_wload.value.text() == "0.40"
    assert page.t_shared.sub.text() == "alone 17-Dec-26 · +2 days"
    row = next(r for r in page.gantt.rows if r.label == "Report writing")
    assert [(b.start, b.end) for b in row.bars] == [(D(19, "Dec", 2026), D(8, "Jan", 2027)),
                                                    (D(19, "Dec", 2026), D(26, "Dec", 2026))]
    win.show_page(1)
    assert column(win.projects.model, "Report ready") == [
        "26-Dec-26  ✓ OK", "11-Jan-27  ✓ OK", "11-Feb-27  ✓ OK"]


def test_report_writing_settings_drive_the_writing_queue(win):
    win.show_page(3)
    form = win.settings_page.writing_form
    form.editors["report_days_per_borehole"].setValue(2.0)  # 3 + 2 x 6 = 15 writer-days for A
    w = win.result.report("GEO-26-101")
    assert (w.writer_days, w.load, w.load_status) == (15, 1.0, "Busy")  # 15 in 15 office days
    assert (w.report_ready, w.status) == (D(8, "Jan", 2027), "TIGHT")
    assert win.result.report("GEO-26-102").load_status == "OVERLOADED"  # 13 in 11 office days
    assert win.result.master.writing_overload_days > 0
    form.editors["report_writers"].setValue(3)
    w = win.result.report("GEO-26-101")
    assert w.report_ready == D(24, "Dec", 2026) and w.load_status == "OK"
    assert win.result.master.writing_overload_days == 0
    # the two Lab Master forms change their own fields only
    win.settings_page.master_form.editors["busy_backlog"].setValue(7)
    m = win.ws.settings.master
    assert (m.busy_backlog, m.report_writers, m.report_days_per_borehole) == (7, 3, 2)
    form.editors["report_overload_pct"].setValue(50)  # OVERLOADED above 1.5 writer-days a day
    assert win.ws.settings.master.report_overload_pct == 0.5
    assert win.result.report("GEO-26-103").load_status == "OVERLOADED"  # 15 in 8 days = 1.875
    win.show_page(0)
    assert win.dashboard.t_w_over.value.text() == str(win.result.master.writing_overload_days) != "0"


def test_work_on_hand_shows_the_writer_days_short(win):
    form = win.settings_page.writing_form
    win.show_page(3)
    form.editors["report_days_per_borehole"].setValue(2.0)  # A 15, B 13, C 15 writer-days
    win.show_page(0)
    dash = win.dashboard
    assert dash.t_h_peak.value.text() == "17" and dash.t_h_peak.sub.text() == "writer-days on 05-Jan-27"
    assert dash.t_h_short.value.text() == "13"
    assert dash.t_h_short.sub.text() == "✕ GEO-26-102 6, GEO-26-103 7"
    assert column(dash.writing_model, "Ready") == ["▲ TIGHT", "✕ LATE · 6 short", "✕ LATE · 7 short"]
    chart = dash.on_hand_chart
    assert [(r.code, s) for _i, r, _b, s in chart._shortfalls()] == [("GEO-26-102", 6), ("GEO-26-103", 7)]
    i = next(i for i, d in enumerate(chart.days) if d.day == D(5, "Jan", 2027))
    tip = chart.tooltip(i)
    assert "Being written: GEO-26-101 (4 left)" in tip and "Waiting: GEO-26-102 13" in tip
    assert "Check: ✕ LATE (GEO-26-102 can't be written by the deadline)" in tip
    i = next(i for i, d in enumerate(chart.days) if d.day == D(16, "Jan", 2027))
    assert "Deadline GEO-26-102: ✕ 6 writer-days not written (ready 23-Jan-27)" in chart.tooltip(i)
    win._today_override = D(5, "Jan", 2027)
    win.changed()
    assert dash.t_h_today.value.text() == "17"
    assert dash.t_h_today.sub.text() == "writer-days · all written 23-Jan-27 · ✕ LATE"
    assert not dash.grab().isNull()
    win.open_project("GEO-26-102")
    assert win.project_page.t_ready.sub.text() == "6 writer-days short · ✕ LATE"
    # the user guide's worked example with 2 writer-days per borehole
    from geosched_app.ui.notes import GUIDE_HTML

    flat = " ".join(GUIDE_HTML.split())
    m = win.result.master
    a, b, c = m.writing
    assert f"A = {a.writer_days:g}, B = {b.writer_days:g} and C = {c.writer_days:g} writer-days" in flat
    jan5 = m.on_hand(D(5, "Jan", 2027))
    assert f"On Tue 5 Jan 2027, {jan5.on_hand:g} writer-days are on hand" in flat
    assert jan5.start_left == (("GEO-26-101", 4), ("GEO-26-102", 13)) and jan5.waiting == 13
    assert m.on_hand(D(8, "Jan", 2027)).end_left == (("GEO-26-102", 13),)  # A finished at the end of 8 Jan
    assert m.on_hand(D(9, "Jan", 2027)).end == 12
    assert (f"ready {long_date(b.report_ready)}, {b.writer_days_short:g} writer-days short at its deadline "
            f"{long_date(b.deadline)} ({b.status})") in flat
