"""Run the engine over a whole workspace: every project's estimate plus the shared Lab Master."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from pydantic import ValidationError

from geosched import ProjectEstimate, estimate_project, run_lab_master
from geosched.master import MasterResult, MilestoneRow, ProjectLoad

from .workspace import ProjectRecord, Workspace


@dataclass(frozen=True)
class ProjectResult:
    record: ProjectRecord
    estimate: ProjectEstimate | None
    error: str | None  # why the project could not be calculated

    @property
    def code(self) -> str:
        return self.record.code


@dataclass(frozen=True)
class WorkspaceResult:
    projects: tuple[ProjectResult, ...]
    master: MasterResult

    def result(self, code: str) -> ProjectResult | None:
        return next((p for p in self.projects if p.code == code), None)

    def load(self, code: str) -> ProjectLoad | None:
        """Shared-lab figures for an included (not Done) project, if it could be calculated."""
        return next((p for p in self.master.projects if p.code == code), None)

    def report(self, code: str):
        """Report-writing figures (``geosched.WritingRow``) for an included project, if any."""
        return next((w for w in self.master.writing if w.code == code), None)

    def milestones(self, code: str) -> list[MilestoneRow]:
        return [m for m in self.master.milestones if m.code == code]

    def shared_batch(self, code: str, bh_id: str):
        return next((q for q in self.master.queue if q.key == (code, bh_id)), None)


def describe_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        msgs = []
        for err in exc.errors():
            msg = err["msg"].removeprefix("Value error, ")
            if err["type"] == "too_short" and err["loc"][:1] == ("boreholes",):
                msg = "add at least one borehole"
            msgs.append(msg)
        return "; ".join(dict.fromkeys(msgs))
    return str(exc)


def compute(ws: Workspace) -> WorkspaceResult:
    results: list[ProjectResult] = []
    rows = []
    for rec in ws.projects:
        try:
            est = estimate_project(rec.to_input(ws.settings.holidays))
        except (ValidationError, ValueError) as exc:
            results.append(ProjectResult(rec, None, describe_error(exc)))
            continue
        results.append(ProjectResult(rec, est, None))
        rows.extend(est.lab_export())
    tracker = [rec.tracker_entry() for rec in ws.projects]
    master = run_lab_master(rows, tracker, ws.master_settings())
    return WorkspaceResult(tuple(results), master)


def backlog_on(result: WorkspaceResult, day: dt.date) -> float | None:
    """End-of-day lab backlog on ``day`` if it falls inside the Lab Master's backlog series."""
    for d in result.master.backlog:
        if d.day == day:
            return d.backlog
    return None
