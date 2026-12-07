from __future__ import annotations

import datetime as dt

import pytest

from geosched import CalendarException, ProjectInput, estimate_project
from geosched.examples import example_a, example_b, example_c


def D(day: int, mon: str, year: int) -> dt.date:
    """D(5, 'Dec', 2026) -> date(2026, 12, 5); keeps tests close to the dd-mmm-yy notation."""
    return dt.datetime.strptime(f"{day} {mon} {year}", "%d %b %Y").date()


def with_updates(p: ProjectInput, **changes) -> ProjectInput:
    """Re-validated copy of a project with some fields replaced."""
    data = {k: getattr(p, k) for k in type(p).model_fields}
    data.update(changes)
    return ProjectInput(**data)


def set_exception(p: ProjectInput, day: dt.date, *, field=None, lab=None, keep=True) -> ProjectInput:
    """Replace (or add) the exception row for ``day``."""
    rows = [e for e in p.exceptions if e.day != day]
    if keep:
        rows.append(CalendarException(day=day, description="test", field=field, lab=lab))
    return with_updates(p, exceptions=tuple(sorted(rows, key=lambda e: e.day)))


@pytest.fixture(scope="session")
def est_a():
    return estimate_project(example_a())


@pytest.fixture(scope="session")
def abc_rows():
    return [r for ex in (example_a, example_b, example_c) for r in estimate_project(ex()).lab_export()]
