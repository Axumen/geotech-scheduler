**Download `GeoSched.exe` below** and run it. Nothing needs to be installed.

- The first time, Windows may show *"Windows protected your PC"* because the app isn't code-signed.
  Click **More info ▸ Run anyway**.
- Your projects are kept in a data file outside the program, `Documents\GeoSched\geosched-data.json`,
  saved automatically. To update, replace the old exe with this one; it opens the same data file.
  Files from older versions are upgraded, and the original is copied into the `backups` folder next
  to the data file first.
- New to the app? Use **Help ▸ Add example projects** to see projects A, B and C from the spec.
- `selftest.log` shows the checks this exe passed when it was built.

**New in 0.5.0**

- **Work on hand** (Lab dashboard ▸ Report writing): a chart of the writer-days still to write each day,
  with the reports written one at a time, first come, first served, at 1 writer-day per office day per
  writer. A report is added the day its lab finishes and waits at its full writer-days until its turn.
- Each report is checked against its deadline: a red bar shows the **writer-days short** (not written
  by the deadline), and a **Check** strip under the chart shows the worst report on hand each day.
  New tiles: work on hand today, peak work on hand, writer-days short.
- The **Reports to write** table shows the shortfall in its Ready column (e.g. "✕ LATE · 6 short"),
  and so does the project page's Report ready tile.
- **Excel export**: a new **Work on hand** sheet, and a writer-days short column on **Report writing**.
- The user guide explains the new chart, with a worked example.
- Same data file format as 0.4.0: your file opens as before, and GeoSched 0.4.0 can still open it after
  this version has saved it.
