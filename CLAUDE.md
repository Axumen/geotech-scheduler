# CLAUDE.md — Geotech Drilling & Lab Scheduler

Project memory for Claude Code. Read this before changing any scheduling logic.

## What this project is

Scheduling tools for a geotechnical site-investigation firm (Philippines, Metro Manila office):

1. **Drilling completion-time estimate** (one per project): borehole drilling durations per rig,
   field completion date, sample delivery to the lab, lab testing dates, report deadline.
2. **Lab Master Sheet** (one for the firm): combines every project's sample deliveries into **one
   shared lab queue** to show lab backlog, overload and which report deadlines are at risk.

Both exist as Excel workbooks (kept as **separate files** on purpose), which are the specification
and the test oracle. They are being replaced by **GeoSched**, a Windows desktop app (`GeoSched.exe`)
for a single user, built on the calculation engine (see "Desktop app").

**Out of scope:** cost or price estimates (explicitly not wanted).

## Files

| File | Sheets | Role |
|---|---|---|
| `Drilling_Completion_Time_Estimate.xlsx` | Inputs, Boreholes, Schedule, LabExport, LabQueue (calc), Calendar (calc) | Per-project estimate |
| `Lab_Master_Sheet.xlsx` | Inputs, Tracker, Data, Projects, Gantt, Weekly, Queue (calc), Calendar (calc) | Firm-wide lab load |
| `build_master2.py` | — | openpyxl generator for the Lab Master Sheet |
| `src/geosched/` | — | Calculation engine (Python package, see "Engine status") |
| `src/geosched_app/` | — | Desktop app (PySide6) on top of the engine, see "Desktop app" |
| `packaging/` | — | PyInstaller build (`build.py`, `launcher.py`) and release notes |
| `.github/workflows/windows-exe.yml` | — | Builds, self-tests and releases `GeoSched.exe` on Windows |
| `tests/` | — | pytest: golden cases, one test per rule, app data layer and Qt smoke tests |
| `tests/data/` | — | Sample data files of every format (never edit; see "Data file compatibility") |

Transfer between them: copy the drilling sheet's **LabExport rows (columns A–N)** and
Paste Special → Values into the Lab Master **Data** tab.

A UI mockup of the planned program exists on a claude.ai design canvas
(Lab dashboard, Projects, Project page, Lab queue).

## Glossary

- **Working-day index**: fractional count of working days elapsed since the start date
  (e.g. 13.82 = 82% through the 14th working day).
- **Lab-day**: one day of the lab's bench capacity (at capacity factor 1.0).
- **Batch / delivery**: all samples from one borehole, sent to the lab together.
- **Bench time**: time a batch occupies lab capacity. **Test cycle time**: drying/soaking/curing
  after bench work; it delays results but uses no capacity.
- **Lab alone**: lab dates as if the lab had no other projects (drilling sheet).
  **Shared lab**: dates from the combined first-come-first-served queue (Lab Master).
- **Groups / calendars**: `Field` (rigs) and `Lab/Office` (one combined unit at this firm).

## Calculation rules (the spec)

All rounding uses `ROUND(x, 6)` before `INT`/`ROUNDUP` to avoid float noise.

### 1. Calendars
- Two calendars: **Field** and **Lab/Office**. Each has days-per-week (5 = Mon–Fri, 6 = Mon–Sat,
  7 = all; weekday numbering Mon=1 … Sun=7) plus an exception list.
- Exception list rows: `date, description, Field, Lab/Office`, each cell `Off` / `Work` / blank.
  `Off` forces a non-working day, `Work` forces a working day (e.g. a Sunday), blank = normal week.
- `Date(k)` = the k-th working day counting from the project start date (k ≥ 1).
- **Holidays and exceptions only shift dates. They never change working-day totals.**

### 2. Drilling (per borehole)
Inputs per borehole: rig no., soil depth, rock coring length, no. of UD (Shelby) samples,
no. of rock core specimens, difficulty factor `f` (blank = 1.0).

```
nSPT        = INT(soil_depth / SPT_interval)
soil_hr     = soil_depth / soil_advance_rate * f
spt_hr      = (nSPT * t_SPT + nUD * t_UD) * f
rock_hr     = rock_length / coring_rate * f
fixed_hr    = setup + move + completion          # not scaled by f
days        = (soil_hr + spt_hr + rock_hr + fixed_hr) / hours_per_day
```
- Boreholes on the same rig are drilled **sequentially in listed order**.
- `start_idx = mobilization + sum(days of earlier boreholes on the same rig)`; `finish_idx = start_idx + days`.
- Drill start date = `FieldDate(INT(start_idx) + 1)`; finish date = `FieldDate(ROUNDUP(finish_idx))`.

### 3. Field totals
```
drilling_period = max(rig finish_idx) - mobilization       # longest rig governs
contingency     = drilling_period * contingency_pct
total_field     = mobilization + drilling_period + contingency + demobilization   (working days)
field_complete  = FieldDate(ROUNDUP(total_field))           # end of demobilization
```
Contingency runs from `FieldDate(INT(mob+drill)+1)` to `FieldDate(ROUNDUP(mob+drill+cont))`;
demobilization from `FieldDate(INT(mob+drill+cont)+1)` to `field_complete`.

### 4. Sample delivery
- One delivery per borehole, `lag` lab/office working days after the hole is finished (0 = same day):
  `delivered = LabDate(MAX(lab_days_before(finish) + 1, lab_days_through(finish) + lag))`
  (i.e. never before the first lab day on/after the finish date).
- Arrival index `a = lab_days_before(delivered)` (lab days elapsed before the delivery day).
  On a lab day this equals `lab_days_through(delivered) - 1`. A delivery dated on a non-lab day
  (Lab Master calendar differing from a drilling sheet's) starts bench work on the **next lab day**
  (user decision 07-Dec-26; the workbooks' `lab_days_through - 1` would start it the lab day before).

### 5. Lab workload and queue (first come, first served)
```
workload (lab-days) = nSPT * pct_SPT_tested / out_SPT + nUD / out_UD + n_rock / out_rock
```
- Sort batches by arrival index; ties keep listed order (Lab Master: paste/row order).
- `bench_start = MAX(a, previous bench_finish)`; `bench_finish = bench_start + workload / capacity_factor`;
  `results = bench_finish + test_cycle_time`.
- Lab start date = `LabDate(INT(bench_start)+1)`;
  lab complete date = `LabDate(MAX(ROUNDUP(results), INT(bench_start)+1))`.
- Project lab complete = latest batch result.
- Drilling sheet uses the un-rounded `nSPT * pct`; LabExport sends `ROUND(nSPT * pct, 0)`.

### 6. Report deadline (counted from `field_complete`)
- **Calendar-days mode** (default): N calendar days, **+1 day for every Lab/Office = Off exception
  date inside the period** (iterative: extensions can pull in more holidays). Implemented as a
  cumulative count of calendar days that are not Lab/Office-Off dates; deadline = first date
  reaching `count(field_complete) + N`, never before `field_complete`.
  Then: **if it falls on a Sunday → next Lab/Office working day** (skips Off holidays), even when
  Sunday is itself a Lab/Office working day (7-day week or Sunday = Work; user decision 07-Dec-26).
  Saturday deadlines stay.
- **Working-days mode**: N Lab/Office working days after `field_complete` (Office = Lab calendar).

### 7. Lab Master (multi-project)
- Lab Master has its own lab settings (days/week, outputs, capacity factor, cycle time, holidays).
  Its days/week must match the drilling sheets' Lab/Office setting or dates will differ.
- **Done switch**: Tracker status `In progress` / `Done` per project code. `Done` excludes the
  project's batches from the queue, backlog, weekly load, Projects and Gantt (rows stay in Data).
  Projects in Data but not on the Tracker count as In progress (flagged "No — add it").
- Calendar start = Monday of the week of the earliest delivery among included rows
  (or of the optional chart-start input, whichever is earlier).
- Daily backlog: `E_d = Σ workload/factor of deliveries dated d`; `cap_d = 1` on lab days else 0;
  `B_d = MAX(0, B_{d-1} + E_d - cap_d)`; `done_d = MIN(B_{d-1} + E_d, cap_d)`.
- Weekly: capacity = Σ cap_d, delivered = Σ E_d, load = delivered / capacity,
  status `OVERLOADED` if week-end backlog ≥ 10, `Busy` ≥ 5, `OK` if any activity.
- Per project: `delay = shared_lab_complete - lab_alone_complete`;
  `margin = report_deadline - shared_lab_complete`; status `LATE` if margin < 0,
  `TIGHT` if < 7 days, else `OK`.
- Tracker milestones (calculated vs actual, variance = actual − calculated, + = late):
  mobilization start, drilling start (first hole), drilling complete (last hole),
  field work complete, first samples delivered, lab complete (shared / alone), report deadline vs submitted.

### 8. Report writing (user requests 10-Dec-26; not in the workbooks)
- **Writing period** of a report: from the day the shared lab completes the project's last batch
  (`lab_complete_shared`) to the report deadline, **both days included** (user decisions 10-Dec-26: writing
  starts the same day the lab finishes; the deadline day counts as a writing day). `period_days` = office working days in it
  (`office_days_through(deadline) - office_days_before(lab_complete)`), 0 if the deadline is before the
  lab completes. Writing uses the Lab Master's Lab/Office calendar (office = lab).
- **Total work** per report (user choice: "fixed amount of days + f(number of boreholes)"):
  `writer_days = report_base_days + report_days_per_borehole * n_boreholes` (linear; placeholders 3.0 and
  0.5; `n_boreholes` = the project's included LabExport rows). One writer to start with (`report_writers`).
- **Writing load** (user decision 10-Dec-26: overload = more writer-days of work per day than the writers can
  do, e.g. 6 writer-days in 3 office days = 2.0 a day for 1 writer → overloaded):
  `load = writer_days / period_days` writer-days per office day. Writers' capacity = `report_writers`
  writer-days a day. `OVERLOADED` if `ROUND(load,6) > report_overload_pct * report_writers` (default 100%),
  `Busy` if ≥ `report_busy_pct * report_writers` (default 80%), `OK` otherwise. A report with no office
  days left (`period_days` = 0) and work to do is `OVERLOADED`.
- **Daily writing load** (dashboard chart): on each office day, the sum of the loads of the reports whose
  writing period includes that day; same Busy / OVERLOADED levels. Runs from the Lab Master calendar start
  to the Sunday of the week of the latest deadline or report-ready date. Overload days = days OVERLOADED.
- **Report ready** (reports written one after another at full capacity): first come, first served by
  `a = office_days_before(lab_complete_shared)`; ties keep project order (Data/paste order, confirmed
  10-Dec-26). `start = MAX(a, previous finish)`; `finish = start + writer_days / report_writers`;
  writing start = `OfficeDate(INT(start)+1)`; report ready = `OfficeDate(MAX(ROUNDUP(finish), INT(start)+1))`.
- `margin = report_deadline - report_ready` (calendar days); `LATE` if < 0, `TIGHT` if < `report_tight_days`
  (default 2, confirmed 10-Dec-26), else `OK`.
- **Work on hand** (user request 12-Dec-26: a "theoretical line" of the cumulative writing load and what is
  taken off it each day; a report is only taken off once its writing starts, until then it is extra load):
  the Report-ready queue above, followed through time. One report is written at a time, in queue order, at
  the writers' standard rate of **1 writer-day per office day per writer** (user decisions 12-Dec-26; the rate
  is fixed, not a setting). At office-day index `t` a report whose shared lab has completed (from the start
  of that day) has `left = writer_days - report_writers * CLAMP(t - start, 0, writer_days / report_writers)`;
  on hand = Σ left; *waiting* = the part of reports with `t < start` (full writer-days). Per calendar day:
  on hand at the start (the day's new reports included) and at the end; flat on closed days; a report that
  starts exactly at a day boundary still counts as waiting until that office day begins.
- **Writer-days short** of a report = writer-days not written by the end of its deadline day:
  `MIN(writer_days, report_writers * (finish - office_days_through(deadline)))` if
  `ROUND(finish,6) > office_days_through(deadline)`, else 0. It is > 0 exactly when the report is `LATE`.
- **Daily check** (user asked for a proposal 12-Dec-26; chosen instead of a fixed writer-days level because
  what matters is whether each report can be written by its deadline): the worst ready status
  (`LATE` > `TIGHT` > `OK`) of the reports on hand at the start of the day; blank if none. It turns `LATE`
  the day the lab finishes a report that cannot be written by its deadline.

### LabExport columns (A–N)
Project code (falls back to project name if blank or `[Job No.]`), Project name, Field work complete,
Report deadline, Lab complete (lab alone), BH ID, Samples delivered, SPT samples to test, UD samples,
Rock core specimens, Mobilization start, Drilling start, Drilling complete (last hole), First samples delivered.

## Default inputs (placeholders — user calibrates later)

| Input | Default |
|---|---|
| Hours/day; field days/week | 8; 6 (Mon–Sat) |
| Mobilization; demobilization | 2; 1 working days |
| SPT interval | 1.5 m |
| Soil advance rate | 2.5 m/hr (excl. SPT time) |
| Time per SPT; per UD sample | 0.33 hr; 0.75 hr |
| Rock coring rate | 0.75 m/hr |
| Setup; move; hole completion | 3; 2; 2 hr per borehole |
| Weather/standby contingency | 15% of drilling period |
| Lab/Office days/week | 6 (Mon–Sat) |
| Delivery lag | 1 lab working day |
| SPT samples tested | 100% |
| Lab outputs SPT / UD / rock | 10 / 2 / 4 per lab-day |
| Test cycle time | 3 lab working days (10–14 if consolidation tests) |
| Report period | 30 calendar days after demobilization |
| Backlog warning / overload | 5 / 10 lab-days; TIGHT margin 7 days |
| Report writing | 1 writer; 3 writer-days per report + 0.5 per borehole; writing load Busy from 80%, OVERLOADED above 100% of the writers' capacity; TIGHT if ready < 2 days before the deadline |
| Exceptions (Off for all groups) | 30 Nov, 8 Dec, 25 Dec, 30 Dec 2026; 1 Jan, 25–26 Mar, 9 Apr, 1 May 2027 |

Production and lab rates are starting values, not site data. PH holidays must be re-checked against
each year's proclamation; special non-working days are added by hand.

## Decisions and user preferences — do not undo

- Holidays/exceptions **shift dates only**; working-day totals and workloads never change.
  (An earlier ± "adjustment box" that added working days was rejected for this reason.)
- Field and Lab/Office have **separate** exception columns; the office is **combined with the lab**
  (one calendar, 6 days/week).
- Report deadline moves for Lab/Office-Off holidays in both modes; **Sunday-only** roll-forward,
  applied even if the Lab/Office works that Sunday.
- A Lab Master delivery dated on a non-lab day starts bench work on the next lab day.
- Lab completion is driven by delivery dates: samples per borehole, FIFO queue across projects.
- Done switch instead of deleting rows; everything keyed by **project code**, never row position.
- Keep the drilling estimate and the Lab Master separate (for now).
- Report writing has its own overload check (section 8): writing starts the **same day** the shared lab
  completes the last batch; writer-days (fixed + per borehole) are the report's total work, spread over the
  office days to the deadline (the deadline day included); overloaded when that needs more writer-days a day than the writers can do;
  1 writer (user answers 10-Dec-26).
- Report writing also shows the **work on hand** (section 8): reports written one at a time at 1 writer-day per
  office day per writer; a report waits at its full writer-days until its turn; checked against each deadline
  (writer-days short), not against a fixed writer-days level (user answers 12-Dec-26).
- No cost estimation.

## Golden test cases (current defaults)

Example A — `GEO-26-101`, start Mon 16 Nov 2026, 2 rigs, report 30 calendar days:

| BH | Rig | Soil m | Rock m | UD | Rock spec. | f |
|---|---|---|---|---|---|---|
| BH-1 | 1 | 30 | 0 | 2 | 0 | 1.0 |
| BH-2 | 1 | 24 | 6 | 1 | 2 | 1.0 |
| BH-3 | 1 | 30 | 0 | 2 | 0 | 1.0 |
| BH-4 | 2 | 20 | 10 | 0 | 3 | 1.2 |
| BH-5 | 2 | 30 | 0 | 2 | 0 | 1.0 |
| BH-6 | 2 | 25 | 5 | 1 | 2 | 1.0 |

Expected:
- Working days per BH: 3.39, 3.83, 3.39, 4.72, 3.39, 3.71.
- Drilling: BH-1 18–21 Nov, BH-2 21–26 Nov, BH-3 26 Nov–1 Dec, BH-4 18–23 Nov, BH-5 23–27 Nov, BH-6 27 Nov–2 Dec.
- Drilling period 11.82, contingency 1.77, total field 16.59 working days → field complete **Sat 5 Dec 2026**.
- Delivered: 23 Nov, 27 Nov, 2 Dec, 24 Nov, 28 Nov, 3 Dec. Lab workload 16.25 lab-days.
- Lab alone (start / complete): BH-1 23 Nov / 28 Nov; BH-2 28 Nov / 5 Dec; BH-3 5 Dec / 14 Dec;
  BH-4 26 Nov / 3 Dec; BH-5 2 Dec / 10 Dec; BH-6 10 Dec / 17 Dec → lab complete **17 Dec 2026**.
- Report deadline **Fri 8 Jan 2027** (30 days + 4 Lab/Office-Off holidays).
- Variants: working-days mode N=20 → Sat 2 Jan 2027; marking Sat 12 Dec Lab/Office Off → lab 18 Dec,
  deadline Sat 9 Jan 2027; report 32 days → Sun 10 Jan rolls to Mon 11 Jan (Tue 12 Jan if 11 Jan is Off);
  clearing Field Off on 30 Nov → field complete Fri 4 Dec with total still 16.59.

Example B — `GEO-26-102`, start 25 Nov 2026, 2 rigs, 5 BH (soil 30/25/30/25/30 m, no rock,
UD 2/1/2/1/2, rigs 1,2,1,2,1), report 30 days.
Example C — `GEO-26-103`, start 11 Jan 2027, 3 rigs, 6 BH (soil 15/18/12/15/18/12, rock 8/6/10/8/6/10,
UD 1 each, rock spec. 3/3/4/3/3/4, f 1.1, rigs 1,2,3,1,2,3), report 21 days.

Lab Master with A+B+C (6-day lab, factor 1.0):
- A shared 19 Dec (+2 vs alone), B shared 5 Jan 2027 (alone 22 Dec, +14), C 5 Feb 2027 (+0); all OK.
- Peak backlog 14.45 lab-days on 7 Dec 2026; 14 days ≥ overload; workload 43.45; busiest week 256% (w/c 30 Nov).
- Lab Master with **only** A must reproduce A's drilling-sheet lab dates exactly (all 6 batches).
- Report writing (section 8 defaults): A alone: writing Thu 17 Dec → ready Wed 23 Dec 2026 (margin 16;
  6 writer-days in 17 office days). A+B+C (all loads OK, all ready OK):

  | Project | Writing period | Office days | Writer-days | Load | Writing → ready | Margin |
  |---|---|---|---|---|---|---|
  | A | Sat 19 Dec 2026 – Fri 8 Jan 2027 | 15 | 6 | 0.40 | 19 Dec → Sat 26 Dec | 13 |
  | B | Tue 5 Jan – Sat 16 Jan 2027 | 11 | 5.5 | 0.50 | 5 Jan → Mon 11 Jan | 5 |
  | C | Fri 5 Feb – Sat 13 Feb 2027 | 8 | 6 | 0.75 | 5 Feb → Thu 11 Feb | 2 |

  Daily writing load: 0.40 from 19 Dec (A), 0.90 Busy 5–8 Jan 2027 (A + B), 0.50 9–16 Jan (B), 0.75
  5–13 Feb (C); peak 0.90 on 5 Jan 2027; 0 overload days. With 2 writer-days per borehole: A 15 writer-days
  in 15 days = 1.00 Busy, ready 8 Jan (TIGHT); B 13 in 11 = 1.18 and C 15 in 8 = 1.875 OVERLOADED (both
  LATE); peak 2.18 on 5 Jan; 19 overload days.
- Work on hand (section 8): A alone 6 → 0 from Thu 17 to Wed 23 Dec 2026, flat on Sun 20 Dec. A+B+C: peak 6
  writer-days on 19 Dec 2026, nothing waits, 0 writer-days short; B's last 0.5 is written in the first half of
  Mon 11 Jan. With 2 writer-days per borehole: on Tue 5 Jan 17 on hand (A 4 left being written + B 13
  waiting); A done at the end of Fri 8 Jan, B written from Sat 9 Jan; peak 17 on 5 Jan; writer-days short
  B 6 and C 7 (13 in all); check TIGHT 19 Dec–4 Jan, LATE 5–23 Jan and 5–22 Feb 2027.

## Planned program

- **Calculation engine**: own Python package, no UI/DB. Plain Python + dataclasses, pydantic for
  input validation, pytest with the golden cases above. No solver needed: the logic is a
  deterministic rule-based simulation. Modules: calendars, drilling scheduler, delivery rule,
  lab queue + backlog, report deadline, status flags.
- Custom calendar class (numpy busday functions can't express `Work` exceptions).
- Later only if needed: SimPy (multi-resource lab, Monte Carlo/P80 dates), OR-Tools CP-SAT
  (optimizing rig assignment or lab priority). Avoid MS Project/Gantt-library schedulers.
- **App**: Windows desktop app, single user (user decision 07-Dec-26: "I'm the only one that has
  to use it in this location"). This replaced the earlier Django + PostgreSQL web-app plan.
- **Data model (later)**: SampleDelivery with actual dates, LabSettings dated so capacity can change
  over time, Milestone baselines.
- **Key improvement over Excel**: entering an actual date replaces the calculated one and
  re-forecasts everything downstream (e.g. actual delivery re-sorts the lab queue).
- **Screens**: Lab dashboard (backlog chart, project Gantt, weekly load), Projects (Done switch),
  Project page (milestones calc vs actual, field + lab Gantt, borehole table, inputs), Lab queue
  (per-delivery work list with actual received dates), Settings; import of existing drilling workbooks.
- **Phases**: 0 spec + real past projects with actual dates → 1 engine + golden tests (done) →
  2 desktop app: projects/boreholes, tracker, lab dashboard, Excel export (v0.2.0); versioned data
  file with backups (v0.3.0); icon, on-screen notes and user guide, sortable tables, report-writing
  load (v0.4.0); report-writing work on hand (v0.5.0) →
  3 actuals drive forecasts, import of existing drilling workbooks. Keep Excel in use until the app
  has been checked against the real workbooks and past projects.
- Open decision (ask the user): whether actual dates override forecasts (and re-sort the lab queue).

## Engine status (phase 1)

`src/geosched/` implements sections 1–8 and passes every golden value above (`python -m pytest`;
`PYTHONPATH=src python -m geosched` prints Examples A/B/C and the A+B+C Lab Master).
Module map: `rounding` (ROUND(x,6), Excel half-up ROUND), `calendars` (WorkCalendar: Date(k),
days_through/before), `models` (pydantic inputs + default holidays), `drilling`, `delivery`,
`lab` (workload, FIFO queue, daily backlog, weekly load), `report`, `status`, `writing` (section 8),
`estimate` (one project = drilling sheet, `lab_export()` = LabExport A–N), `master` (Lab Master),
`examples` (golden projects A/B/C).

Not yet checked against the workbooks themselves (they were not in the repo when the engine was
written); only against the golden values in this file.

Known difference from the workbooks: the Lab Master arrival index for rest-day deliveries
(section 4, decided 07-Dec-26). The engine still warns about such deliveries because they mean the
Lab Master's days/week or holidays differ from a drilling sheet's.

Engine choices not yet confirmed by the user:
- Input validation rejects duplicate BH IDs within a project and duplicate exception dates;
  `Date(k)` with k < 1 (a zero-length schedule) raises an error.
- Report writing (section 8): a load of exactly 100% of the writers' capacity is Busy, not OVERLOADED;
  Busy from 80%; a report with no office days left is flagged OVERLOADED but adds nothing to the daily
  writing-load chart.

## Desktop app (`src/geosched_app/`)

- PySide6 (Qt) UI; no chart library (charts are drawn with QPainter in `ui/charts.py`, colours from
  the dataviz reference palette). Modules: `workspace` (pydantic data model + JSON file), `service`
  (runs the engine over all projects + Lab Master), `export` (Excel results), `selftest`, `main`,
  `ui/` (`main_window`, `pages`: dashboard/projects/queue/settings, `project_page`, `common`, `charts`,
  `notes`: all on-screen guidance text, `icon`).
- **All data in one JSON file outside the exe** (user request 09-Dec-26: improve the program without
  re-entering data), default `Documents\GeoSched\geosched-data.json`, autosaved ~0.4 s after each
  edit (atomic write). The last file used is remembered (QSettings); if it is missing at start-up the
  app asks (find it / start a new empty file / quit) instead of starting empty.
- **Data file compatibility — do not break:**
  - The file carries `schema_version` (format number) and `saved_by` (e.g. `GeoSched 0.3.0`).
    Format 1 = v0.2.0, format 2 = v0.3.0 (added `saved_by`), format 3 = development builds of
    v0.4.0 only (report writing with a writer-days backlog; `report_days_per_borehole` is 0.75 in its
    sample file), format 4 = v0.4.0 (writing-load levels `report_busy_pct` / `report_overload_pct`
    replace the backlog levels; `report_busy_pct` is 0.7 in its sample file). v0.5.0 still writes format 4.
  - Any change to what is stored (new/renamed/removed field, changed meaning) bumps
    `SCHEMA_VERSION` in `workspace.py`, adds a migration `MIGRATIONS[n]` (raw JSON format n → n+1)
    and adds a sample file `tests/data/geosched-data-format<N>.json` written by that version.
  - Never edit or delete the sample files: `tests/test_app_data_file.py` must keep loading every one
    of them with all its data. New fields need defaults that reproduce the old behaviour.
  - A file from a newer format is refused with "download the latest GeoSched.exe" and left untouched.
  - Opening an older format first copies the file to `backups\<name> <date time> before upgrade from
    format N.json` (never pruned), then upgrades in memory; the next save writes the new format.
- Backups: before the first save of each session the file is copied into a `backups` folder next to
  it (`<name> YYYY-MM-DD HHMMSS.json`, newest 30 kept). A file that can't be read is never overwritten.
- No calculation logic in the app: it builds `ProjectInput`s, calls `estimate_project` and feeds every
  project's `lab_export()` rows (in project-list order = paste order) to `run_lab_master`.
- App-level choices (not calc rules; not yet confirmed by the user):
  - One **holiday list** (Settings) used by every project and by the Lab Master. A project's own
    exception rows replace the holiday row on the same date (`merge_exceptions`).
  - Each project keeps its own copy of field/lab/report settings, copied from the defaults when it is
    created ("Reset to defaults" re-applies them). The Lab Master has its own settings.
  - Project codes are unique and required; a project that can't be calculated is shown with an error
    and left out of the lab queue.
  - Actual milestone dates are recorded for variance only; they don't drive forecasts yet.
  - Tables (`RowsModel` / `DataTable` in `ui/common.py`): a heading click sorts the **view only**
    (ascending → descending → data order); `rows` stay in data order and callers map view rows with
    `row_at` / `source_row` / `view_row`. After an edit the sorted order is held (as in Excel) until the
    next heading click or a change in the number of rows. Move up/down is disabled while sorted. Typing in
    a selected cell replaces its value; Enter saves and moves down the same column, Shift+Enter up
    (user request 10-Dec-26).
- `GeoSched.exe --selftest --log FILE` checks golden values and builds the window; exit code 0/1.
  It saves only to a temporary file and does not change the remembered data file.
- **Building the exe**: must happen on Windows. `.github/workflows/windows-exe.yml` runs the tests,
  `python packaging/build.py` (PyInstaller one-file, windowed, icon drawn at build time), self-tests
  the exe and uploads it to the run. Publishing a release on GitHub (or pushing a tag `v*`) makes the
  workflow attach `GeoSched.exe` to that release. Claude cloud sessions can push branches but not tags
  (HTTP 403), so the user creates the release on GitHub (new tag, target branch) and CI attaches the exe.
  Locally (Linux) `python packaging/build.py` builds `dist/GeoSched` for checking the packaging.
- Qt tests run offscreen (`QT_QPA_PLATFORM=offscreen`); a Linux container needs `libegl1` etc.
- `__version__` is `0.5.0` (released 12-Dec-26). When work on the next version starts, set `0.6.0.dev0` on
  `desktop-app` (so files it writes say so); drop `.dev0` at release.
- Branches: `main` = the last release (v0.5.0, 12-Dec-26). Work for the next version goes on
  `desktop-app`, pushed with `[skip ci]` in the commit message: the user asked (09-Dec-26) not to build
  the exe until they say so (for 0.5.0 they did, 12-Dec-26: "build it and the exe").
  Bump the version and merge into `main` only when the next release is wanted.
- Releasing (user request 10-Dec-26, "Build and create a release"): set the version, update
  "New in x.y.z" in `packaging/release-notes.md` (the release body), fast-forward `main` to `desktop-app`
  and push both without `[skip ci]` (CI builds the exe), then create the release `vX.Y.Z` on `main`;
  the workflow's release run attaches `GeoSched.exe` and `selftest.log`.
- v0.4.0: window/taskbar icon (`ui/icon.py`, the same drawing as the exe icon). Icon design
  (user choice 09-Dec-26, "B"): SPT tripod with crown pulley, hammer on the rods and a blunt split-spoon
  sampler, standing on the soil-layer tile; it replaced a white arrow the user found too sharp and not
  geotech enough. Gantt-in-the-soil-layers variants were tried (rods as the today line); the user
  kept B (09-Dec-26).
- v0.4.0: on-screen guidance like the workbooks' notes (user request 09-Dec-26), all text in
  `ui/notes.py`: a "Notes" panel at the top of every page and project tab (`PAGE_NOTES`), a note beside
  every setting (`INPUT_NOTES`, like the Inputs sheet's Notes column; settings forms are now one column),
  and Help ▸ User guide (F1, `GUIDE_HTML`). Help ▸ Show notes on pages hides/shows them (remembered).
  Tests require a note for every setting and check the guide's worked examples against the engine.
  The workbooks' own notes were not available; the wording comes from this file's rules. If the user
  supplies the workbooks, align the wording with their notes.
- v0.4.0 (user request 10-Dec-26): sortable tables, spreadsheet-style entry (type, Enter, next row),
  and the report-writing overload (spec section 8, reworked the same day to the user's answers):
  dashboard "Report writing" section (tiles: writing load today, peak, overload days, reports at risk;
  daily writing-load chart in palette slot 3 aqua `#00b894`; table with writing period, writer-days, load
  per day, report ready), writing bars on both Gantts (project page: writing period light `#a6e6d4` and
  writing `#00b894` on one row), Report ready on the Projects page, project-page tiles "Writing load" and
  "Report ready" (the lab-alone tile was folded into the shared-lab tile so the row fits the window),
  Settings ▸ Report writing, Excel sheets "Report writing" and "Writing load", data format 4.
- v0.5.0 (user request 12-Dec-26, mockups agreed first; released 12-Dec-26): **work on hand** (spec section 8).
  Dashboard ▸ Report writing has three parts: "Work on hand" (tiles: work on hand today with when all is
  written, peak, writer-days short; `OnHandChart`: being written `#00b894` and waiting `#a6e6d4` stacked under
  the total line `#00785f`, "+N" when a report arrives, ◆ deadlines on the baseline, a red bar with "✕ N short"
  for writer-days not written by a deadline, a "Check" status strip, hover tooltip per day), "Writing load
  per day" (unchanged) and "Reports to write" (table; "Office days" is now "Days" and the Ready column reads
  e.g. "✕ LATE · 6 short" so the table fits 1360 px). Project page Report ready tile: "N writer-days short ·
  ✕ LATE" when short. Excel: "Writer-days short at the deadline" column (last) on "Report writing" and a
  "Work on hand" sheet. No stored settings were added (data format 4 unchanged, so 0.4.0 opens the files).

## Excel implementation notes (if editing the workbooks)

- Do **not** use `WORKDAY.INTL` / `NETWORKDAYS.INTL` (need `_xlfn.` in file XML; LibreOffice can't
  evaluate the prefixed form). Dates come from the Calendar sheets' cumulative-count lookup tables.
- Avoid `XLOOKUP`, `FILTER`, `UNIQUE`, `SORT`, `SEQUENCE`; use INDEX/MATCH, SMALL, SUMPRODUCT.
- Lab Master calendar start must not depend on the "Included" column (LibreOffice reports a
  circular reference); it reads a helper column from Tracker status + delivery date only.
- Inputs are blue text on yellow fill; formulas black; cross-sheet links green.
- After openpyxl edits, recalculate with LibreOffice and confirm zero formula errors, then
  re-check the golden values.

## Working conventions

- Never change a calculation rule silently: if behaviour is ambiguous (rounding, rest-day
  deliveries, tie order), ask the user and record the answer in this file.
- Every engine change must keep the golden tests passing; add a test for every new rule.
- Dates shown as `dd-mmm-yy`; durations in working days unless stated as calendar days.
