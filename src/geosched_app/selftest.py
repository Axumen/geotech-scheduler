"""Built-in check, run with ``GeoSched.exe --selftest``: the golden values and a window build.

Used by the Windows build to prove the packaged exe works before it is published.
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import traceback
from pathlib import Path

D = dt.date


def _checks() -> list[tuple[str, object, object]]:
    from .service import compute
    from .workspace import example_workspace

    r = compute(example_workspace())
    a = r.result("GEO-26-101").estimate
    peak, peak_day = r.master.peak_backlog
    return [
        ("A field work complete", a.field.field_complete, D(2026, 12, 5)),
        ("A total field days", round(a.field.total_field, 2), 16.59),
        ("A lab complete (lab alone)", a.lab_complete, D(2026, 12, 17)),
        ("A report deadline", a.report_deadline, D(2027, 1, 8)),
        ("A shared lab complete", r.load("GEO-26-101").lab_complete_shared, D(2026, 12, 19)),
        ("B shared lab complete", r.load("GEO-26-102").lab_complete_shared, D(2027, 1, 5)),
        ("C shared lab complete", r.load("GEO-26-103").lab_complete_shared, D(2027, 2, 5)),
        ("Peak backlog", (round(peak, 2), peak_day), (14.45, D(2026, 12, 7))),
        ("Days at overload", r.master.overload_days, 14),
        ("Lab workload", round(r.master.total_workload, 2), 43.45),
        ("A report ready (report writing)", r.report("GEO-26-101").report_ready, D(2026, 12, 26)),
        ("A writing load", round(r.report("GEO-26-101").load, 2), 0.4),
        ("Peak writing load", (round(r.master.writing_peak[0], 2), r.master.writing_peak[1]), (0.9, D(2027, 1, 5))),
        ("Peak work on hand", r.master.on_hand_peak, (6.0, D(2026, 12, 19))),
        ("Writer-days short", r.master.writer_days_short, 0.0),
    ]


def _window_check(lines: list[str]) -> None:
    from .main import make_app
    from .ui.main_window import MainWindow
    from .workspace import example_workspace

    make_app([sys.argv[0]])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "selftest.json"
        win = MainWindow(example_workspace(), path, remember=False)  # don't replace the user's data file
        for i in range(len(win.pages) - 1):
            win.show_page(i)
        win.open_project("GEO-26-101")
        win.resize(1280, 800)
        shot = win.grab()
        win.save_now()
        ok = path.exists() and not shot.isNull() and not win.windowIcon().isNull()
        lines.append(f"{'PASS' if ok else 'FAIL'}  window builds, pages render, data file saves, icon set")
        if not ok:
            raise RuntimeError("window check failed")
        win.close()


def run_selftest(log_path: str | None = None) -> int:
    from . import __version__

    lines = [f"GeoSched {__version__} self-test — Python {sys.version.split()[0]} on {sys.platform}"]
    failed = 0
    try:
        for name, got, want in _checks():
            ok = got == want
            failed += not ok
            lines.append(f"{'PASS' if ok else 'FAIL'}  {name}: {got}" + ("" if ok else f" (expected {want})"))
        if os.environ.get("GEOSCHED_SELFTEST_NO_GUI") != "1":
            _window_check(lines)
    except Exception:  # noqa: BLE001 - reported in the log
        failed += 1
        lines.append("ERROR\n" + traceback.format_exc())
    lines.append("RESULT: " + ("OK" if not failed else f"{failed} FAILED"))
    report = "\n".join(lines) + "\n"
    if log_path:
        Path(log_path).write_text(report, encoding="utf-8")
    if sys.stdout is not None:
        print(report, end="")
    return 0 if not failed else 1
