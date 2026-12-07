"""Borehole durations, rig sequencing and field totals (spec sections 2 and 3)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from .calendars import WorkCalendar
from .models import BoreholeInput, FieldSettings
from .rounding import xl_int, xl_roundup


@dataclass(frozen=True)
class BoreholeDuration:
    n_spt: int
    soil_hr: float
    spt_hr: float
    rock_hr: float
    fixed_hr: float

    @property
    def total_hr(self) -> float:
        return self.soil_hr + self.spt_hr + self.rock_hr + self.fixed_hr


def borehole_duration(bh: BoreholeInput, fs: FieldSettings) -> BoreholeDuration:
    f = bh.factor
    n_spt = xl_int(bh.soil_depth_m / fs.spt_interval_m)
    return BoreholeDuration(
        n_spt=n_spt,
        soil_hr=bh.soil_depth_m / fs.soil_advance_m_per_hr * f,
        spt_hr=(n_spt * fs.hr_per_spt + bh.n_ud * fs.hr_per_ud) * f,
        rock_hr=bh.rock_length_m / fs.rock_coring_m_per_hr * f,
        fixed_hr=fs.setup_hr + fs.move_hr + fs.completion_hr,  # not scaled by f
    )


@dataclass(frozen=True)
class BoreholeSchedule:
    bh_id: str
    rig: int
    duration: BoreholeDuration
    days: float  # working days
    start_idx: float  # working-day index
    finish_idx: float
    start_date: dt.date
    finish_date: dt.date


def schedule_boreholes(
    boreholes: Sequence[BoreholeInput], fs: FieldSettings, field_cal: WorkCalendar
) -> list[BoreholeSchedule]:
    """Boreholes on the same rig are drilled one after another, in listed order."""
    rig_end: dict[int, float] = {}
    out: list[BoreholeSchedule] = []
    for bh in boreholes:
        dur = borehole_duration(bh, fs)
        days = dur.total_hr / fs.hours_per_day
        start = rig_end.get(bh.rig, fs.mobilization_days)
        finish = start + days
        rig_end[bh.rig] = finish
        out.append(
            BoreholeSchedule(
                bh_id=bh.bh_id,
                rig=bh.rig,
                duration=dur,
                days=days,
                start_idx=start,
                finish_idx=finish,
                start_date=field_cal.date_of(xl_int(start) + 1),
                finish_date=field_cal.date_of(xl_roundup(finish)),
            )
        )
    return out


@dataclass(frozen=True)
class FieldSummary:
    mobilization_days: float
    drilling_period: float  # longest rig governs
    contingency_days: float
    demobilization_days: float
    total_field: float  # working days
    mobilization_start: dt.date
    drilling_start: dt.date  # first hole
    drilling_complete: dt.date  # last hole
    contingency_start: dt.date
    contingency_end: dt.date
    demobilization_start: dt.date
    field_complete: dt.date  # end of demobilization


def field_summary(
    schedules: Sequence[BoreholeSchedule], fs: FieldSettings, field_cal: WorkCalendar
) -> FieldSummary:
    mob = fs.mobilization_days
    drilling = max(s.finish_idx for s in schedules) - mob
    cont = drilling * fs.contingency_pct
    total = mob + drilling + cont + fs.demobilization_days
    return FieldSummary(
        mobilization_days=mob,
        drilling_period=drilling,
        contingency_days=cont,
        demobilization_days=fs.demobilization_days,
        total_field=total,
        mobilization_start=field_cal.date_of(1),
        drilling_start=min(s.start_date for s in schedules),
        drilling_complete=max(s.finish_date for s in schedules),
        contingency_start=field_cal.date_of(xl_int(mob + drilling) + 1),
        contingency_end=field_cal.date_of(xl_roundup(mob + drilling + cont)),
        demobilization_start=field_cal.date_of(xl_int(mob + drilling + cont) + 1),
        field_complete=field_cal.date_of(xl_roundup(total)),
    )
