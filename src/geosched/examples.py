"""The golden example projects from CLAUDE.md (current default settings)."""

from __future__ import annotations

import datetime as dt

from .models import BoreholeInput, ProjectInput, ReportSettings


def _bh(bh_id: str, rig: int, soil: float, rock: float = 0, ud: int = 0, spec: int = 0, f: float | None = None):
    return BoreholeInput(
        bh_id=bh_id, rig=rig, soil_depth_m=soil, rock_length_m=rock, n_ud=ud, n_rock_specimens=spec, difficulty=f
    )


def example_a() -> ProjectInput:
    return ProjectInput(
        code="GEO-26-101",
        name="Example A",
        start_date=dt.date(2026, 11, 16),
        boreholes=(
            _bh("BH-1", 1, 30, 0, 2, 0, 1.0),
            _bh("BH-2", 1, 24, 6, 1, 2, 1.0),
            _bh("BH-3", 1, 30, 0, 2, 0, 1.0),
            _bh("BH-4", 2, 20, 10, 0, 3, 1.2),
            _bh("BH-5", 2, 30, 0, 2, 0, 1.0),
            _bh("BH-6", 2, 25, 5, 1, 2, 1.0),
        ),
        report=ReportSettings(mode="calendar", period_days=30),
    )


def example_b() -> ProjectInput:
    soil = (30, 25, 30, 25, 30)
    ud = (2, 1, 2, 1, 2)
    rigs = (1, 2, 1, 2, 1)
    return ProjectInput(
        code="GEO-26-102",
        name="Example B",
        start_date=dt.date(2026, 11, 25),
        boreholes=tuple(_bh(f"BH-{i + 1}", rigs[i], soil[i], 0, ud[i]) for i in range(5)),
        report=ReportSettings(mode="calendar", period_days=30),
    )


def example_c() -> ProjectInput:
    soil = (15, 18, 12, 15, 18, 12)
    rock = (8, 6, 10, 8, 6, 10)
    spec = (3, 3, 4, 3, 3, 4)
    rigs = (1, 2, 3, 1, 2, 3)
    return ProjectInput(
        code="GEO-26-103",
        name="Example C",
        start_date=dt.date(2027, 1, 11),
        boreholes=tuple(_bh(f"BH-{i + 1}", rigs[i], soil[i], rock[i], 1, spec[i], 1.1) for i in range(6)),
        report=ReportSettings(mode="calendar", period_days=21),
    )
