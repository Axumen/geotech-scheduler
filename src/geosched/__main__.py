"""Print the golden examples: ``python -m geosched`` (from the project root, with src on the path)."""

from __future__ import annotations

import datetime as dt

from . import estimate_project, run_lab_master
from .examples import example_a, example_b, example_c


def fd(d: dt.date | None) -> str:
    return d.strftime("%d-%b-%y") if d else "-"


def print_estimate(est) -> None:
    p, f = est.project, est.field
    print(f"\n{p.export_code}  {p.name}  (start {fd(p.start_date)})")
    print(f"{'BH':6}{'Rig':>4}{'Days':>7}{'Drill start':>13}{'Finish':>11}{'Delivered':>11}"
          f"{'Lab-days':>10}{'Lab start':>11}{'Lab done':>11}")
    for r in est.boreholes:
        s = r.schedule
        print(f"{s.bh_id:6}{s.rig:>4}{s.days:>7.2f}{fd(s.start_date):>13}{fd(s.finish_date):>11}"
              f"{fd(r.delivered):>11}{r.lab.workload:>10.2f}{fd(r.lab.lab_start):>11}{fd(r.lab.lab_complete):>11}")
    print(f"Drilling {f.drilling_period:.2f} + contingency {f.contingency_days:.2f} -> total field "
          f"{f.total_field:.2f} working days; field complete {fd(f.field_complete)}")
    print(f"Lab workload {est.lab_workload:.2f} lab-days; lab complete (lab alone) {fd(est.lab_complete)}; "
          f"report deadline {fd(est.report_deadline)}")


def main() -> None:
    estimates = [estimate_project(ex()) for ex in (example_a, example_b, example_c)]
    for est in estimates:
        print_estimate(est)

    m = run_lab_master([row for est in estimates for row in est.lab_export()])
    print("\nLab Master (shared lab)")
    print(f"{'Project':12}{'Alone':>11}{'Shared':>11}{'Delay':>7}{'Deadline':>11}{'Margin':>8}  Status")
    for p in m.projects:
        print(f"{p.code:12}{fd(p.lab_complete_alone):>11}{fd(p.lab_complete_shared):>11}{p.delay_days:>+7}"
              f"{fd(p.report_deadline):>11}{p.margin_days:>8}  {p.status}")
    peak, day = m.peak_backlog
    week = m.busiest_week
    print(f"Workload {m.total_workload:.2f} lab-days; peak backlog {peak:.2f} on {fd(day)}; "
          f"{m.overload_days} days at overload; busiest week w/c {fd(week.week_start)} at {week.load:.0%}")
    print(f"\n{'Week of':11}{'Capacity':>9}{'Delivered':>10}{'Load':>7}{'Backlog':>9}  Status")
    for w in m.weeks:
        load = f"{w.load:.0%}" if w.load is not None else "-"
        print(f"{fd(w.week_start):11}{w.capacity:>9.0f}{w.delivered:>10.2f}{load:>7}{w.backlog_end:>9.2f}  {w.status}")
    print("\nReport writing (writing period = shared lab complete .. report deadline)")
    print(f"{'Project':12}{'Lab done':>11}{'Deadline':>11}{'Days':>5}{'Writer-d':>9}{'Per day':>8}  {'Load':11}"
          f"{'Start':>10}{'Ready':>11}{'Margin':>7}  Status")
    for r in m.writing:
        per_day = f"{r.load:.2f}" if r.load is not None else "-"
        print(f"{r.code:12}{fd(r.lab_complete):>11}{fd(r.deadline):>11}{r.period_days:>5}{r.writer_days:>9.2f}"
              f"{per_day:>8}  {r.load_status:11}{fd(r.writing_start):>10}{fd(r.report_ready):>11}"
              f"{r.margin_days:>7}  {r.status}")
    wpeak, wday = m.writing_peak
    print(f"Writing {m.total_writer_days:.2f} writer-days; peak writing load {wpeak:.2f} writer-days/day on "
          f"{fd(wday)}; {m.writing_overload_days} days over {m.writing_overload:g} writer-days/day")
    hpeak, hday = m.on_hand_peak
    short = ", ".join(f"{w.code} {w.writer_days_short:g}" for w in m.writing if w.writer_days_short > 0)
    print(f"Work on hand (1 writer-day per office day per writer): peak {hpeak:g} writer-days on {fd(hday)}; "
          f"writer-days short at the deadlines: {m.writer_days_short:g}" + (f" ({short})" if short else ""))
    for warning in m.warnings:
        print("WARNING:", warning)


if __name__ == "__main__":
    main()
