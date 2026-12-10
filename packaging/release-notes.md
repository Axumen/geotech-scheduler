**Download `GeoSched.exe` below** and run it. Nothing needs to be installed.

- The first time, Windows may show *"Windows protected your PC"* because the app isn't code-signed.
  Click **More info ▸ Run anyway**.
- Your projects are kept in a data file outside the program, `Documents\GeoSched\geosched-data.json`,
  saved automatically. To update, replace the old exe with this one; it opens the same data file.
  Files from older versions are upgraded, and the original is copied into the `backups` folder next
  to the data file first.
- New to the app? Use **Help ▸ Add example projects** to see projects A, B and C from the spec.
- `selftest.log` shows the checks this exe passed when it was built.

**New in 0.4.0**

- **Report writing**: each report's writing period runs from the day the shared lab finishes the
  project's last batch to the report deadline. The dashboard shows the writing load (writer-days of work
  needed a day, ✕ OVERLOADED when more than the writers can do), when each report will be ready, and the
  reports at risk. Set writers and writer-days in **Settings ▸ Report writing**.
- **Tables**: click a column heading to sort. Type a value and press **Enter** to save it and move to
  the next row in the same column.
- **Notes** at the top of every page and beside every setting, and **Help ▸ User guide** (F1).
- New window and taskbar icon.
- Data files from 0.2.0 and 0.3.0 open and are upgraded (a copy is kept in `backups` first). Once this
  version has saved a file, GeoSched 0.3.0 can no longer open it.
