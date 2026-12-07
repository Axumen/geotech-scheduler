# geosched: drilling and lab scheduling engine

The calculation engine behind the geotechnical drilling completion-time estimate and the
firm-wide Lab Master. It's plain Python with no UI or database. The calculation rules and the
golden test values are in [CLAUDE.md](CLAUDE.md).

## Run

```bash
python -m pytest
```

```bash
PYTHONPATH=src python -m geosched
```

The second command prints Examples A, B and C, then the A+B+C Lab Master, in the same layout as
the workbooks' Schedule and Weekly sheets.

## Use

```python
from geosched import estimate_project, run_lab_master, TrackerEntry
from geosched.examples import example_a, example_b

a = estimate_project(example_a())          # drilling sheet ("lab alone")
a.field.field_complete, a.lab_complete, a.report_deadline
rows = a.lab_export() + estimate_project(example_b()).lab_export()   # LabExport A-N

m = run_lab_master(rows, tracker=[TrackerEntry(code="GEO-26-102", status="Done")])
m.projects, m.queue, m.backlog, m.weeks, m.peak_backlog, m.warnings
```

Every input is a pydantic model (`ProjectInput`, `BoreholeInput`, `FieldSettings`,
`ProjectLabSettings`, `ReportSettings`, `CalendarException`, `MasterSettings`, `LabExportRow`).
Defaults are the placeholder values listed in CLAUDE.md.
