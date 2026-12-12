# GeoSched: drilling and lab scheduling

GeoSched gives drilling completion-time estimates for each project and puts every project's
samples into one shared lab queue. It replaces the two Excel workbooks, and the calculation rules
and golden test values come from [CLAUDE.md](CLAUDE.md).

## Get the app (Windows)

1. Open the repository's **Releases** page and download `GeoSched.exe` from the newest release.
2. Run it. Nothing needs to be installed. The first time, Windows may say *"Windows protected your
   PC"* because the app isn't code-signed: click **More info ▸ Run anyway**.
3. Your projects and settings are kept in one data file outside the program,
   `Documents\GeoSched\geosched-data.json`, saved after every change.

### Your data file

- **Updating the app never touches your data.** Replace `GeoSched.exe` with the new one and run it;
  it opens the same data file. A file saved by an older GeoSched is upgraded when it is opened, and
  the original is copied into the `backups` folder first.
- An older GeoSched won't open a file saved by a newer one. It tells you to download the latest exe
  and leaves the file alone.
- The `backups` folder next to the data file gets a copy of the file the first time GeoSched saves
  in each session. The newest 30 copies are kept, and copies made before an upgrade are never deleted.
- **File ▸ Save data file as…** moves your data to a new file (for example in a OneDrive folder) and
  keeps working there. **File ▸ Save a backup copy…** writes a copy and keeps working on the current
  file. **File ▸ Show data file in folder** opens the folder.
- If the data file has been moved, or is on a drive that isn't connected, GeoSched asks you to find
  it. It doesn't quietly start with an empty project list.

Every push to GitHub also builds the exe. It's attached to that run on the **Actions** tab as
`GeoSched-windows`.

## Using it

| Page | What it's for |
|---|---|
| **Lab dashboard** | Backlog today, peak backlog, overload days, busiest week, report deadlines at risk; daily backlog chart, project Gantt, weekly load; **report writing**: daily writing-load chart (writer-days of work a day, from the day the lab finishes to the report deadline), overload days and when each report will be ready; **work on hand**: writer-days still to write each day with the reports written one at a time, red bars for writer-days not written by a deadline, and a daily check strip |
| **Projects** | All projects; **New project**, duplicate, delete; set **Status = Done** to take a finished project out of the lab queue |
| **Project page** | Boreholes (yellow cells are inputs), schedule Gantt and phases, the project's own settings, site-only calendar exceptions, milestones (actual vs calculated) |
| **Lab queue** | Every delivery in the order the lab works on it |
| **Settings** | Data file and backups, holiday list (re-check each year), lab queue settings, report writing (writers, writer-days per report and per borehole, Busy / OVERLOADED levels), defaults for new projects |

Each page has **Notes** at the top explaining how to use it, and every setting has a note beside it,
like the notes in the workbooks. **Help ▸ User guide** (F1) explains how the dates are worked out, with
examples. **Help ▸ Show notes on pages** hides or shows the notes.

Tables work like a spreadsheet: click a column heading to sort (again for the reverse order, a third
time for the original order; sorting never changes the drilling order). Select a cell and type to
replace its value; **Enter** saves it and moves to the next row in the same column (Shift+Enter goes
up, Esc cancels).

**File ▸ Export results to Excel** writes the project, borehole, queue, weekly, daily-backlog,
report-writing, writing-load, work-on-hand and milestone tables to a workbook. **Help ▸ Add example projects** loads
examples A, B and C.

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
