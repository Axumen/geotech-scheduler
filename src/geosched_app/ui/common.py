"""Shared UI pieces: colours, date formatting, editable tables, settings forms, KPI tiles."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError
from PySide6.QtCore import QAbstractTableModel, QDate, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemDelegate,
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QSpinBox,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .notes import NOTES_STYLE, follow_switch, input_note

# --- palette (dataviz reference palette, light mode) ------------------------------------
SURFACE = "#ffffff"
PAGE = "#f9f9f9"
INK = "#191919"
INK2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
BORDER = "#dddddd"
FIELD = "#257de0"  # categorical slot 1: field / drilling
FIELD_LIGHT = "#9dc8f7"  # same hue, lighter step: mobilization, contingency, demobilization
LAB = "#f47230"  # categorical slot 2: lab
WRITING = "#00b894"  # categorical slot 3: report writing
WRITING_LIGHT = "#a6e6d4"  # same hue, lighter step: the writing period (lab complete to deadline)
WRITING_DARK = "#00785f"  # same hue, darker step: the work-on-hand line
INPUT_BG = "#fffbe6"  # inputs: blue text on light yellow, as in the workbooks
INPUT_INK = "#1d4ed8"

STATUS_INK = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d"}
STATUS_TINT = {
    "OK": "#e3f6e6",
    "TIGHT": "#fff1cc",
    "Busy": "#fff1cc",
    "LATE": "#fde2e2",
    "OVERLOADED": "#fde2e2",
    "Error": "#fde2e2",
    "Done": "#eeeeee",
}
STATUS_ICON = {"OK": "✓", "TIGHT": "▲", "Busy": "▲", "LATE": "✕", "OVERLOADED": "✕", "Error": "!", "Done": "–"}


def status_text(status: str) -> str:
    """Status shown as icon + label, never colour alone."""
    return f"{STATUS_ICON.get(status, '')} {status}".strip() if status else ""


# --- dates and numbers ------------------------------------------------------------------
DATE_FMT = "%d-%b-%y"
QT_DATE_FMT = "dd-MMM-yy"
_PARSE_FORMATS = ("%d-%b-%y", "%d-%b-%Y", "%d %b %Y", "%d %b %y", "%Y-%m-%d", "%d %B %Y", "%d-%B-%Y")


def fmt_date(d: dt.date | None) -> str:
    return d.strftime(DATE_FMT) if d else ""


def parse_date(text: str) -> dt.date | None:
    """Blank -> None. Accepts 05-Dec-26, 5 Dec 2026, 2026-12-05."""
    text = " ".join(str(text).split())
    if not text:
        return None
    for fmt in _PARSE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Can't read the date '{text}'. Use dd-mmm-yy, e.g. 05-Dec-26")


def to_qdate(d: dt.date) -> QDate:
    return QDate(d.year, d.month, d.day)


def from_qdate(q: QDate) -> dt.date:
    return dt.date(q.year(), q.month(), q.day())


def error_text(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(e["msg"].removeprefix("Value error, ") for e in exc.errors())
    return str(exc)


def updated(model: BaseModel, **changes: Any) -> BaseModel:
    """Validated copy of a (frozen) pydantic model with some fields changed."""
    return type(model).model_validate({**model.model_dump(), **changes})


# --- editable tables --------------------------------------------------------------------
@dataclass
class Col:
    header: str
    get: Callable[[Any], Any]
    set: Callable[[Any, Any], Any] | None = None  # (row, value) -> updated row
    kind: str = "text"  # text | int | float | optfloat | date | optdate | choice
    choices: Sequence[str] = ()
    tint: Callable[[Any], str | None] | None = None
    tip: str = ""
    decimals: int = 2
    minimum: float = 0.0
    maximum: float = 1_000_000.0
    fmt: Callable[[Any], str] | None = None
    width: int | None = None  # fixed width in px (default: fit the contents)
    sort_key: Callable[[Any], Any] | None = None  # value -> sort key (default: the value itself)

    @property
    def editable(self) -> bool:
        return self.set is not None


_STATUS_RANK = {"Done": 0, "OK": 1, "Busy": 2, "TIGHT": 2, "LATE": 3, "OVERLOADED": 3, "Error": 4}


def status_rank(status: str | None) -> int | None:
    """Sort statuses by severity (worst last; descending puts the worst first). Blank sorts last."""
    return _STATUS_RANK.get(status or "")


def _natural(text: str) -> tuple:
    """'BH-2' before 'BH-10': compare runs of digits as numbers, the rest case-insensitively."""
    parts = re.split(r"(\d+)", text.casefold())
    return tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in parts if x)


def sort_value(v: Any) -> tuple:
    """Sort key for a cell value: numbers, then dates, then text; blanks are handled by the caller."""
    if isinstance(v, bool):
        return (0, int(v))
    if isinstance(v, (int, float)):
        return (0, v)
    if isinstance(v, dt.date):
        return (1, v.toordinal())
    return (2, _natural(str(v)))


class RowsModel(QAbstractTableModel):
    """Table over a list of row objects, with per-column getters/setters.

    ``rows`` keep their data order (e.g. the drilling order of boreholes). Clicking a column heading
    sorts only the view (``sort``): view row ``i`` shows ``rows[source_row(i)]``. After the user edits a
    cell the sorted order is held, as in Excel, so the row being edited stays where it is; the next
    heading click, or a change in the number of rows, sorts again. Read-only tables re-sort on every
    refresh.
    """

    edited = Signal(int)  # data (source) row
    error = Signal(str)
    sorted_changed = Signal(bool)  # a column sort is on (True) or the data order is shown (False)

    def __init__(self, cols: list[Col], parent=None) -> None:
        super().__init__(parent)
        self.cols = cols
        self.rows: list[Any] = []  # data order
        self._order: list[int] = []  # view row -> data row
        self.sort_column = -1
        self.sort_order = Qt.AscendingOrder
        self._hold = False

    # --- view <-> data rows ---------------------------------------------------------
    @property
    def is_sorted(self) -> bool:
        return self.sort_column >= 0

    def source_row(self, view_row: int) -> int:
        return self._order[view_row]

    def view_row(self, source_row: int) -> int:
        return self._order.index(source_row)

    def row_at(self, view_row: int) -> Any:
        return self.rows[self._order[view_row]]

    def view_rows(self) -> list[Any]:
        """Rows in the order shown."""
        return [self.rows[i] for i in self._order]

    def release(self) -> None:
        """Forget a held order (e.g. when the table starts showing another project)."""
        self._hold = False

    def _sorted_order(self, rows: list[Any]) -> list[int]:
        order = list(range(len(rows)))
        if not self.is_sorted or self.sort_column >= len(self.cols):
            return order
        col = self.cols[self.sort_column]
        keyed, blanks = [], []
        for i in order:
            v = col.get(rows[i])
            k = col.sort_key(v) if col.sort_key else v
            (blanks if k is None or k == "" else keyed).append((sort_value(k), i))
        # Stable in both directions (reverse=True keeps equal values in data order); blanks always last.
        keyed.sort(key=lambda t: t[0], reverse=self.sort_order == Qt.DescendingOrder)
        return [i for _k, i in keyed] + [i for _k, i in blanks]

    def _relayout(self, rows: list[Any], order: list[int]) -> None:
        """Same number of rows, possibly a new order: keep the selection on the same data rows."""
        self.layoutAboutToBeChanged.emit()
        old_order = self._order
        old = self.persistentIndexList()
        self.rows, self._order = rows, order
        where = {src: i for i, src in enumerate(order)}
        new = []
        for idx in old:
            r = where.get(old_order[idx.row()]) if 0 <= idx.row() < len(old_order) else None
            new.append(self.index(r, idx.column()) if r is not None else QModelIndex())
        self.changePersistentIndexList(old, new)
        self.layoutChanged.emit()
        if rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(rows) - 1, len(self.cols) - 1))

    def set_rows(self, rows: Sequence[Any]) -> None:
        rows = list(rows)
        if len(rows) != len(self.rows):
            self._hold = False
            self.beginResetModel()
            self.rows, self._order = rows, self._sorted_order(rows)
            self.endResetModel()
            return
        if self._hold:  # keep the order the user is editing in
            self.rows = rows
            if rows:
                self.dataChanged.emit(self.index(0, 0), self.index(len(rows) - 1, len(self.cols) - 1))
            return
        self._relayout(rows, self._sorted_order(rows))

    def sort(self, column: int, order=Qt.AscendingOrder) -> None:
        """Heading click: sort the view by ``column``; -1 shows the data order again."""
        self.sort_column, self.sort_order = column, order
        self._hold = False
        self._relayout(self.rows, self._sorted_order(self.rows))
        self.sorted_changed.emit(self.is_sorted)

    # --- Qt model -------------------------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.cols)

    def headerData(self, section, orientation, role=Qt.DisplayRole):  # noqa: N802
        if orientation == Qt.Horizontal and 0 <= section < len(self.cols):
            if role == Qt.DisplayRole:
                return self.cols[section].header
            if role == Qt.ToolTipRole:
                tip = self.cols[section].tip
                return f"{tip}<br><i>Click to sort</i>" if tip else "Click to sort"
        return None

    def _display(self, col: Col, v: Any) -> str:
        if col.fmt is not None:
            return col.fmt(v)
        if v is None:
            return ""
        if isinstance(v, dt.date):
            return fmt_date(v)
        if isinstance(v, float):
            return f"{v:.{col.decimals}f}"
        return str(v)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        col, row = self.cols[index.column()], self.row_at(index.row())
        if role == Qt.DisplayRole:
            return self._display(col, col.get(row))
        if role == Qt.EditRole:
            return col.get(row)
        if role == Qt.TextAlignmentRole:
            if col.kind in ("int", "float", "optfloat") or isinstance(col.get(row), (int, float)):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        if role == Qt.BackgroundRole:
            tint = col.tint(row) if col.tint else None
            if tint:
                return QColor(tint)
            if col.editable:
                return QColor(INPUT_BG)
        if role == Qt.ForegroundRole and col.editable:
            return QColor(INPUT_INK)
        if role == Qt.ToolTipRole and col.editable:
            return col.tip or "Type to edit; Enter saves and moves down"
        return None

    def flags(self, index):
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.isValid() and self.cols[index.column()].editable:
            return base | Qt.ItemIsEditable
        return base

    def setData(self, index, value, role=Qt.EditRole):  # noqa: N802
        if role != Qt.EditRole or not index.isValid():
            return False
        col, v, r = self.cols[index.column()], index.row(), self.source_row(index.row())
        if col.set is None:
            return False
        try:
            new_row = col.set(self.rows[r], value)
        except (ValueError, ValidationError) as exc:
            self.error.emit(error_text(exc))
            return False
        self.rows[r] = new_row
        self._hold = self.is_sorted
        self.dataChanged.emit(self.index(v, 0), self.index(v, len(self.cols) - 1))
        self.edited.emit(r)
        return True


class ColDelegate(QStyledItemDelegate):
    def _col(self, index) -> Col:
        return index.model().cols[index.column()]

    def createEditor(self, parent, option, index):  # noqa: N802
        col = self._col(index)
        if col.kind == "int":
            w = QSpinBox(parent)
            w.setRange(int(col.minimum), int(col.maximum))
        elif col.kind == "float":
            w = QDoubleSpinBox(parent)
            w.setDecimals(col.decimals)
            w.setRange(col.minimum, col.maximum)
        elif col.kind == "choice":
            w = QComboBox(parent)
            w.addItems(list(col.choices))
        elif col.kind == "date":
            w = QDateEdit(parent)
            w.setCalendarPopup(True)
            w.setDisplayFormat(QT_DATE_FMT)
        else:  # text, optfloat, optdate
            w = QLineEdit(parent)
            if col.kind == "optdate":
                w.setPlaceholderText("dd-mmm-yy (blank = none)")
            elif col.kind == "optfloat":
                w.setPlaceholderText("blank = 1.0")
        w.setFrame(False)
        return w

    def setEditorData(self, editor, index):  # noqa: N802
        col, v = self._col(index), index.data(Qt.EditRole)
        if col.kind in ("int", "float"):
            editor.setValue(v or 0)
        elif col.kind == "choice":
            editor.setCurrentText("" if v is None else str(v))
        elif col.kind == "date":
            editor.setDate(to_qdate(v or dt.date.today()))
        elif col.kind == "optdate":
            editor.setText(fmt_date(v))
        else:
            editor.setText("" if v is None else str(v))
        if hasattr(editor, "selectAll"):  # typing replaces the old value, as in Excel
            editor.selectAll()

    def setModelData(self, editor, model, index):  # noqa: N802
        col = self._col(index)
        if col.kind in ("int", "float"):
            editor.interpretText()
            value = editor.value()
        elif col.kind == "choice":
            value = editor.currentText()
        elif col.kind == "date":
            value = from_qdate(editor.date())
        else:
            value = editor.text()
        model.setData(index, value, Qt.EditRole)


class DataTable(QTableView):
    """Table with spreadsheet-style entry: select a cell and type; Enter saves the value and moves to
    the next row in the same column (Shift+Enter: the row above). Enter on a cell that is not being
    edited also moves down."""

    def _step(self, rows: int) -> None:
        cur = self.currentIndex()
        if not cur.isValid():
            return
        r = cur.row() + rows
        if 0 <= r < self.model().rowCount():
            nxt = self.model().index(r, cur.column())
            self.setCurrentIndex(nxt)
            self.scrollTo(nxt)

    @staticmethod
    def _shift() -> bool:
        return bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)

    def closeEditor(self, editor, hint) -> None:  # noqa: N802
        if hint == QAbstractItemDelegate.SubmitModelCache:  # Enter/Return in the editor
            super().closeEditor(editor, QAbstractItemDelegate.NoHint)
            self._step(-1 if self._shift() else 1)
        else:
            super().closeEditor(editor, hint)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.state() != QAbstractItemView.EditingState:
            self._step(-1 if event.modifiers() & Qt.ShiftModifier else 1)
            event.accept()
            return
        super().keyPressEvent(event)


def make_table(model: RowsModel, stretch_last: bool = False) -> DataTable:
    view = DataTable()
    view.setModel(model)
    view.setItemDelegate(ColDelegate(view))
    view.setSelectionBehavior(QAbstractItemView.SelectRows)
    view.setSelectionMode(QAbstractItemView.SingleSelection)
    view.setEditTriggers(
        QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed | QAbstractItemView.AnyKeyPressed
    )
    view.verticalHeader().setVisible(False)
    view.verticalHeader().setDefaultSectionSize(26)
    header = view.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeToContents)
    header.setStretchLastSection(stretch_last)
    header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    for i, col in enumerate(model.cols):
        if col.width:
            header.setSectionResizeMode(i, QHeaderView.Interactive)
            header.resizeSection(i, col.width)
    # Click a heading: ascending, again: descending, a third time: back to the data order.
    header.setSortIndicatorClearable(True)
    header.setSortIndicator(-1, Qt.AscendingOrder)  # before enabling, or Qt sorts by column 0 at once
    view.setSortingEnabled(True)
    view.setWordWrap(False)
    view.setShowGrid(True)
    return view


def fit_height(view: QTableView, max_rows: int = 40) -> None:
    """Size a table to show all its rows (up to ``max_rows``) without its own scrollbar."""
    n = view.model().rowCount()
    rows = min(max(n, 1), max_rows)
    header = view.horizontalHeader().sizeHint().height()
    scrollbar = view.horizontalScrollBar().sizeHint().height()  # room for it when columns overflow
    h = header + rows * view.verticalHeader().defaultSectionSize() + scrollbar + 6
    view.setMinimumHeight(h)
    view.setMaximumHeight(h if n <= max_rows else 16_777_215)
    view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff if n <= max_rows else Qt.ScrollBarAsNeeded)


# --- settings forms ---------------------------------------------------------------------
DAYS_PER_WEEK = [(5, "5 days (Mon–Fri)"), (6, "6 days (Mon–Sat)"), (7, "7 days (every day)")]


@dataclass
class FieldSpec:
    name: str
    label: str
    kind: str = "float"  # float | int | pct | choice
    lo: float = 0.0
    hi: float = 1000.0
    decimals: int = 2
    suffix: str = ""
    choices: list[tuple[Any, str]] = field(default_factory=list)
    tip: str = ""


class ModelForm(QWidget):
    """Form for a frozen pydantic settings model; emits a validated new model on each change."""

    changed = Signal(object)
    error = Signal(str)

    def __init__(self, specs: list[FieldSpec], notes: str | None = None, parent=None) -> None:
        """``notes``: key prefix in ``notes.INPUT_NOTES`` (field, lab, report, master) for the note
        shown beside each input, like the Notes column next to the workbooks' inputs."""
        super().__init__(parent)
        self.specs = specs
        self.model: BaseModel | None = None
        self.editors: dict[str, QWidget] = {}
        self.notes: dict[str, QLabel] = {}
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        for row, spec in enumerate(specs):
            w = self._make_editor(spec)
            note = input_note(notes, spec.name)
            if spec.tip or note:
                w.setToolTip(spec.tip or note)
            self.editors[spec.name] = w
            grid.addWidget(QLabel(spec.label), row, 0)
            grid.addWidget(w, row, 1, Qt.AlignLeft)
            if note:
                lab = QLabel(note)
                lab.setObjectName("inputNote")
                lab.setWordWrap(True)
                follow_switch(lab)
                grid.addWidget(lab, row, 2)
                self.notes[spec.name] = lab
        grid.setColumnStretch(2, 1)

    def _make_editor(self, spec: FieldSpec) -> QWidget:
        if spec.kind == "choice":
            w = QComboBox()
            for value, label in spec.choices:
                w.addItem(label, value)
            w.currentIndexChanged.connect(lambda _i, s=spec: self._on_change(s))
            return w
        if spec.kind == "int":
            w = QSpinBox()
            w.setRange(int(spec.lo), int(spec.hi))
        else:
            w = QDoubleSpinBox()
            w.setDecimals(spec.decimals)
            w.setRange(spec.lo, spec.hi)
        w.setKeyboardTracking(False)
        if spec.suffix:
            w.setSuffix(f" {spec.suffix}")
        w.setMinimumWidth(120)
        w.valueChanged.connect(lambda _v, s=spec: self._on_change(s))
        return w

    def set_model(self, model: BaseModel) -> None:
        self.model = model
        for spec in self.specs:
            w = self.editors[spec.name]
            v = getattr(model, spec.name)
            w.blockSignals(True)
            if spec.kind == "choice":
                i = w.findData(v)
                if i < 0:
                    w.addItem(str(v), v)
                    i = w.count() - 1
                w.setCurrentIndex(i)
            elif spec.kind == "pct":
                w.setValue(v * 100)
            else:
                w.setValue(v)
            w.blockSignals(False)

    def _on_change(self, spec: FieldSpec) -> None:
        if self.model is None:
            return
        w = self.editors[spec.name]
        if spec.kind == "choice":
            value = w.currentData()
        elif spec.kind == "pct":
            value = round(w.value() / 100, 6)
        else:
            value = w.value()
        try:
            new = updated(self.model, **{spec.name: value})
        except ValidationError as exc:
            self.error.emit(error_text(exc))
            self.set_model(self.model)
            return
        self.model = new
        self.changed.emit(new)


FIELD_SPECS = [
    FieldSpec("days_per_week", "Field days per week", "choice", choices=DAYS_PER_WEEK),
    FieldSpec("hours_per_day", "Working hours per day", lo=0.5, hi=24, suffix="hr"),
    FieldSpec("mobilization_days", "Mobilization", hi=100, suffix="working days"),
    FieldSpec("demobilization_days", "Demobilization", hi=100, suffix="working days"),
    FieldSpec("spt_interval_m", "SPT interval", lo=0.1, hi=20, suffix="m"),
    FieldSpec("soil_advance_m_per_hr", "Soil advance rate (excl. SPT)", lo=0.01, hi=100, suffix="m/hr"),
    FieldSpec("hr_per_spt", "Time per SPT", hi=24, suffix="hr"),
    FieldSpec("hr_per_ud", "Time per UD (Shelby) sample", hi=24, suffix="hr"),
    FieldSpec("rock_coring_m_per_hr", "Rock coring rate", lo=0.01, hi=100, suffix="m/hr"),
    FieldSpec("setup_hr", "Setup per borehole", hi=100, suffix="hr"),
    FieldSpec("move_hr", "Move per borehole", hi=100, suffix="hr"),
    FieldSpec("completion_hr", "Hole completion per borehole", hi=100, suffix="hr"),
    FieldSpec("contingency_pct", "Weather/standby contingency", "pct", hi=200, decimals=1, suffix="% of drilling"),
]

LAB_RATE_SPECS = [
    FieldSpec("days_per_week", "Lab/Office days per week", "choice", choices=DAYS_PER_WEEK),
    FieldSpec("spt_per_day", "SPT samples per lab-day", lo=0.01, hi=1000),
    FieldSpec("ud_per_day", "UD samples per lab-day", lo=0.01, hi=1000),
    FieldSpec("rock_per_day", "Rock core specimens per lab-day", lo=0.01, hi=1000),
    FieldSpec("capacity_factor", "Lab capacity factor", lo=0.01, hi=100,
              tip="1.0 = normal staffing; 2.0 = twice the bench output"),
    FieldSpec("test_cycle_days", "Test cycle time", hi=365, suffix="lab working days",
              tip="Drying/soaking/curing after bench work (10–14 if consolidation tests)"),
]

PROJECT_LAB_SPECS = LAB_RATE_SPECS + [
    FieldSpec("spt_tested_pct", "SPT samples tested", "pct", hi=100, decimals=0, suffix="%"),
    FieldSpec("delivery_lag_days", "Delivery lag after hole finished", "int", hi=60,
              suffix="lab working days", tip="0 = delivered the same day"),
]

REPORT_SPECS = [
    FieldSpec("mode", "Report period counted in", "choice",
              choices=[("calendar", "Calendar days (+ Lab/Office holidays)"), ("working", "Lab/Office working days")]),
    FieldSpec("period_days", "Report period after field work complete", "int", hi=730, suffix="days"),
]

MASTER_SPECS = LAB_RATE_SPECS + [
    FieldSpec("busy_backlog", "Busy when backlog reaches", hi=1000, suffix="lab-days"),
    FieldSpec("overload_backlog", "Overloaded when backlog reaches", hi=1000, suffix="lab-days"),
    FieldSpec("tight_margin_days", "TIGHT when report margin is under", "int", hi=365, suffix="calendar days"),
]

WRITING_SPECS = [
    FieldSpec("report_writers", "Report writers", lo=0.1, hi=100, decimals=1, suffix="writers",
              tip="Writer-days of report writing done per office working day"),
    FieldSpec("report_base_days", "Writer-days per report (fixed)", hi=365, suffix="writer-days"),
    FieldSpec("report_days_per_borehole", "Writer-days per borehole", hi=100, suffix="writer-days"),
    FieldSpec("report_busy_pct", "Writing load Busy from", "pct", hi=500, decimals=0,
              suffix="% of the writers' capacity"),
    FieldSpec("report_overload_pct", "Writing load OVERLOADED above", "pct", hi=500, decimals=0,
              suffix="% of the writers' capacity"),
    FieldSpec("report_tight_days", "TIGHT when report is ready fewer than", "int", hi=365,
              suffix="days before deadline"),
]


# --- small widgets ----------------------------------------------------------------------
class KpiTile(QFrame):
    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("kpi")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("kpiTitle")
        self.value = QLabel("–")
        self.value.setObjectName("kpiValue")
        self.sub = QLabel("")
        self.sub.setObjectName("kpiSub")
        for w in (self.title, self.value, self.sub):
            lay.addWidget(w)

    def set(self, value: str, sub: str = "", status: str | None = None) -> None:
        self.value.setText(value)
        self.sub.setText(sub)
        tint = STATUS_TINT.get(status or "", SURFACE)
        self.setStyleSheet(f"QFrame#kpi {{ background: {tint}; }}")


def section_title(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("sectionTitle")
    return lab


def sub_title(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("subTitle")
    return lab


def writer_days_text(v: float) -> str:
    """Writer-days without trailing zeros: 6, 5.5, 3.33."""
    return f"{v:.2f}".rstrip("0").rstrip(".")


def hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("hint")
    lab.setWordWrap(True)
    return lab


APP_STYLE = f"""
QWidget {{ font-size: 10pt; color: {INK}; }}
QMainWindow, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {PAGE}; }}
QListWidget#nav {{ background: #ffffff; border: none; border-right: 1px solid {BORDER}; padding-top: 8px; }}
QListWidget#nav::item {{ padding: 9px 16px; border-radius: 6px; margin: 1px 8px; }}
QListWidget#nav::item:selected {{ background: #e8f1fd; color: {INK}; font-weight: 600; }}
QFrame#kpi {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; }}
QLabel#kpiTitle {{ color: {INK2}; font-size: 9pt; }}
QLabel#kpiValue {{ font-size: 17pt; font-weight: 600; }}
QLabel#kpiSub {{ color: {INK2}; font-size: 9pt; }}
QLabel#pageTitle {{ font-size: 15pt; font-weight: 600; }}
QLabel#sectionTitle {{ font-size: 11pt; font-weight: 600; margin-top: 6px; }}
QLabel#subTitle {{ font-size: 10pt; font-weight: 600; margin-top: 4px; }}
QLabel#hint {{ color: {INK2}; }}
{NOTES_STYLE}
QLabel#banner {{ background: {STATUS_TINT['LATE']}; border: 1px solid #f3b4b4; border-radius: 6px; padding: 8px; }}
QLabel#warn {{ background: {STATUS_TINT['TIGHT']}; border: 1px solid #f0d58a; border-radius: 6px; padding: 8px; }}
QTableView {{ background: {SURFACE}; gridline-color: {GRID}; border: 1px solid {BORDER}; border-radius: 6px;
              selection-background-color: #cfe3fb; selection-color: {INK}; }}
QHeaderView::section {{ background: #f3f3f3; color: {INK2}; border: none; border-right: 1px solid {GRID};
                       border-bottom: 1px solid {GRID}; padding: 4px 6px; font-weight: 600; }}
QGroupBox {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; font-weight: 600; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 6px; background: {SURFACE}; top: -1px; }}
QTabBar::tab {{ padding: 6px 14px; }}
QPushButton {{ padding: 5px 12px; }}
"""
