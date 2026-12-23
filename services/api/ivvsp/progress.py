"""What a citizen sees about their report: received, under review, assigned, investigating, resolved or closed.

Staff notes and the officer's name stay inside the console. A step carries only a message written for the citizen.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .logic import notify
from .models import Case, CaseLink, CitizenUpdate, Complaint, Report, ReportStatus

STEPS = {
    "under_review": ("under review", "Staff are looking at it."),
    "assigned": ("given to an officer", "An officer will follow it up."),
    "investigating": ("being investigated", "An officer has started work on it."),
    "late": ("late", "It was not answered in time. Senior staff have been told."),
    "resolved": ("resolved", "Staff have finished with it."),
    "dismissed": ("closed without action", "Staff could not take this further."),
}
STATUS_STEP = {ReportStatus.UNDER_REVIEW: "under_review", ReportStatus.RESOLVED: "resolved",
               ReportStatus.DISMISSED: "dismissed"}
DONE = (ReportStatus.RESOLVED, ReportStatus.DISMISSED)


def _rows(db: Session, target: Report | Complaint) -> list[CitizenUpdate]:
    column = CitizenUpdate.report_id if isinstance(target, Report) else CitizenUpdate.complaint_id
    return list(db.scalars(select(CitizenUpdate).where(column == target.id).order_by(CitizenUpdate.created_at)))


def add_step(db: Session, target: Report | Complaint, step: str, message: str | None = None) -> None:
    """Record a step and tell the citizen. The same step twice in a row is skipped unless it carries a new message."""
    message = (message or "").strip() or None
    rows = _rows(db, target)
    if rows and rows[-1].step == step and message in (None, rows[-1].message):
        return
    is_report = isinstance(target, Report)
    db.add(CitizenUpdate(report_id=target.id if is_report else None, complaint_id=None if is_report else target.id,
                         step=step, message=message))
    db.flush()
    title, default = STEPS[step]
    kind = "report" if is_report else "complaint"
    notify(db, {target.citizen_id}, kind=f"{kind}_status", title=f"{kind.capitalize()} {target.reference}: {title}",
           body=message or default, ref_type=kind, ref_id=target.id)


def case_step(db: Session, case: Case, step: str, message: str | None = None) -> None:
    """Pass a case's progress on to every citizen whose report or complaint is linked to it."""
    db.flush()
    for link in db.scalars(select(CaseLink).where(CaseLink.case_id == case.id,
                                                  CaseLink.target_type.in_(("report", "complaint")))):
        target = db.get(Report if link.target_type == "report" else Complaint, link.target_id)
        # Staff already gave this citizen an answer. Only a re-opened case takes a "resolved" back.
        if target is None or target.status == ReportStatus.DISMISSED or (
                target.status == ReportStatus.RESOLVED and step != "investigating"):
            continue
        target.status = ReportStatus.RESOLVED if step == "resolved" else ReportStatus.UNDER_REVIEW
        add_step(db, target, step, message)


def timeline(db: Session, target: Report | Complaint) -> list[dict]:
    out = [{"step": "received", "message": None, "at": target.created_at}]
    out += [{"step": r.step, "message": r.message, "at": r.created_at} for r in _rows(db, target)]
    now = STATUS_STEP.get(target.status)
    if now and len(out) == 1:                                # decided before steps were recorded
        out.append({"step": now, "message": None, "at": target.updated_at})
    return out
