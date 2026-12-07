# GeoSched: drilling and lab scheduling

GeoSched gives drilling completion-time estimates for each project and puts every project's
samples into one shared lab queue. It replaces the two Excel workbooks, and the calculation rules
and golden test values come from [CLAUDE.md](CLAUDE.md).

## Get the app (Windows)

1. Open the repository's **Releases** page and download `GeoSched.exe` from the newest release.
2. Run it. Nothing needs to be installed. The first time, Windows may say *"Windows protected your
   PC"* because the app isn't code-signed: click **More info ▸ Run anyway**.
3. Your data is kept in one file, `Documents\GeoSched\geosched-data.json`, and saved after every
   change. The previous version stays next to it as `.bak`. To back up your projects, copy that
   file somewhere safe, or move it into a OneDrive folder with **File ▸ Save a copy as…**.

Every push to GitHub also builds the exe. It's attached to that run on the **Actions** tab as
`GeoSched-windows`.

## Using it

| Page | What it's for |
|---|---|
| **Lab dashboard** | Backlog today, peak backlog, overload days, busiest week, report deadlines at risk; daily backlog chart, project Gantt, weekly load |
| **Projects** | All projects; **New project**, duplicate, delete; set **Status = Done** to take a finished project out of the lab queue |
| **Project page** | Boreholes (yellow cells are inputs), schedule Gantt and phases, the project's own settings, site-only calendar exceptions, milestones (actual vs calculated) |
| **Lab queue** | Every delivery in the order the lab works on it |
| **Settings** | Holiday list (re-check each year), lab queue settings, defaults for new projects |

**File ▸ Export results to Excel** writes the project, borehole, queue, weekly, daily-backlog and
milestone tables to a workbook. **Help ▸ Add example projects** loads examples A, B and C.

## Developers

```bash
python -m pip install -e ".[app,test]"
```

```bash
python -m pytest
```

```bash
python -m geosched_app.main
```

```bash
PYTHONPATH=src python -m geosched
```

The third command opens the app. The last one prints the golden examples from the engine alone.
`python packaging/build.py` builds the single-file app with PyInstaller. A Windows `.exe` can only
be built on Windows, which is what `.github/workflows/windows-exe.yml` does.
