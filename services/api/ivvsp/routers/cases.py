"""FR-05 / FR-06: case lifecycle, assignment, linking, timeline and evidence."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import audit
from ..common import make_reference, paginate
from ..db import DB
from ..deps import (ASSIGNABLE_ROLES, can, ensure_assignee_zone, ensure_zone_access, load_access, require,
                    zone_scope)
from ..logic import media_root, media_url, notify, store_upload
from ..models import (
    Alert,
    AlertStatus,
    Case,
    CaseLink,
    CaseNote,
    CaseStatus,
    Complaint,
    Detection,
    Evidence,
    Report,
    ReportStatus,
    User,
)
from ..progress import DONE, add_step, case_step
from ..schemas import (
    CaseAssign,
    CaseDetail,
    CaseIn,
    CaseLinkIn,
    CaseLinkOut,
    CaseNoteIn,
    CaseNoteOut,
    CaseOut,
    CaseStatusChange,
    CaseUpdate,
    EvidenceOut,
)

router = APIRouter(prefix="/api/v1/cases", tags=["Cases"])

# Allowed stage transitions (FR-05). Closing requires a zone admin / super-admin (senior approval).
TRANSITIONS: dict[CaseStatus, set[CaseStatus]] = {
    CaseStatus.OPEN: {CaseStatus.IN_PROGRESS, CaseStatus.CLOSED},
    CaseStatus.IN_PROGRESS: {CaseStatus.UNDER_REVIEW},
    CaseStatus.UNDER_REVIEW: {CaseStatus.IN_PROGRESS, CaseStatus.CLOSED},
    CaseStatus.CLOSED: {CaseStatus.IN_PROGRESS},          # re-open
}
LINK_MODELS = {"alert": Alert, "report": Report, "complaint": Complaint, "detection": Detection}


def evidence_out(e: Evidence) -> EvidenceOut:
    out = EvidenceOut.model_validate(e)
    out.url = media_url(e.file_path)
    return out


def _case_out(db: Session, c: Case) -> dict:
    data = CaseOut.model_validate(c).model_dump()
    # names travel with the case: an officer may not read the user list, but must see who created and holds the case
    ids = {i for i in (c.created_by, c.assigned_to) if i}
    names = dict(db.execute(select(User.id, User.name).where(User.id.in_(ids))).all()) if ids else {}
    data["created_by_name"] = names.get(c.created_by)
    data["assigned_to_name"] = names.get(c.assigned_to) if c.assigned_to else None
    return data


def _get_case(db: Session, user: User, case_id: uuid.UUID) -> Case:
    c = db.get(Case, case_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Case not found")
    ensure_zone_access(user, c.zone_id)
    if not can(user, "cases.manage") and c.assigned_to != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only access cases assigned to you")
    return c


def _ensure_live(c: Case) -> None:
    if c.archived_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This case is in the archive and can only be read. Open a new case")


def _link(db: Session, user: User, case: Case, target_type: str, target_id: uuid.UUID, note: str | None) -> CaseLink:
    model = LINK_MODELS[target_type]
    target = db.get(model, target_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{target_type.capitalize()} {target_id} not found")
    ensure_zone_access(user, getattr(target, "zone_id", None) or case.zone_id)
    existing = db.scalar(select(CaseLink).where(CaseLink.case_id == case.id, CaseLink.target_type == target_type,
                                                CaseLink.target_id == target_id))
    if existing:
        return existing
    link = CaseLink(case_id=case.id, target_type=target_type, target_id=target_id, linked_by=user.id, note=note)
    db.add(link)
    if isinstance(target, Alert):
        target.case_id = case.id
        if target.status == AlertStatus.NEW:
            target.status = AlertStatus.ACKNOWLEDGED
    if isinstance(target, (Report, Complaint)) and target.status not in DONE:
        target.status = ReportStatus.UNDER_REVIEW
        add_step(db, target, "assigned" if case.assigned_to else "under_review")
    db.add(CaseNote(case_id=case.id, author_id=user.id, kind="link", body=f"Linked {target_type} {target_id}"))
    return link


@router.get("", summary="List cases (officers see only their own)")
def list_cases(
    status_: CaseStatus | None = Query(None, alias="status"), priority: str | None = None,
    assigned_to_me: bool = False, q: str | None = None, page: int = 1, page_size: int = Query(25, le=200),
    user: User = Depends(require("cases.view")), db: Session = DB,
):
    stmt = select(Case).order_by(Case.created_at.desc())
    scope = zone_scope(user)
    if scope is not None:
        stmt = stmt.where(Case.zone_id.in_(scope))
    if assigned_to_me or not can(user, "cases.manage"):
        stmt = stmt.where(Case.assigned_to == user.id)
    if status_:
        stmt = stmt.where(Case.status == status_)
    if priority:
        stmt = stmt.where(Case.priority == priority)
    if q:
        stmt = stmt.where(or_(Case.title.ilike(f"%{q}%"), Case.case_number.ilike(f"%{q}%")))
    return paginate(db, stmt, page, page_size, lambda c: _case_out(db, c))


@router.post("", response_model=CaseOut, status_code=201, summary="Open a case (optionally from alerts/reports)")
def create_case(body: CaseIn, request: Request, user: User = Depends(require("cases.manage")), db: Session = DB):
    zone_id = body.zone_id
    if zone_id is None and body.alert_ids:
        zone_id = db.scalar(select(Alert.zone_id).where(Alert.id == body.alert_ids[0]))
    scope = zone_scope(user)
    if scope is not None:
        if zone_id is None and (len(scope) == 1 or user.zone_id):
            zone_id = user.zone_id or next(iter(scope))
        if zone_id is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose the zone of this case")
        ensure_zone_access(user, zone_id)
    case = Case(case_number=make_reference("CASE"), title=body.title, case_type=body.case_type,
                description=body.description, priority=body.priority, status=CaseStatus.OPEN,
                zone_id=zone_id, created_by=user.id)
    db.add(case)
    db.flush()
    db.add(CaseNote(case_id=case.id, author_id=user.id, kind="status", body="Case opened", to_status="open"))
    if body.assigned_to:                # before the links, so that a citizen gets one message, not two
        _assign(db, user, case, body.assigned_to, None)
    for aid in body.alert_ids:
        _link(db, user, case, "alert", aid, None)
    for rid in body.report_ids:
        _link(db, user, case, "report", rid, None)
    audit.record(db, "case.created", actor=user, resource_type="case", resource_id=case.id,
                 details={"case_number": case.case_number, "priority": body.priority.value,
                          "alerts": body.alert_ids, "reports": body.report_ids}, request=request)
    db.commit()
    return _case_out(db, case)


@router.get("/{case_id}", response_model=CaseDetail, summary="Case with links, timeline and evidence")
def get_case(case_id: uuid.UUID, user: User = Depends(require("cases.view")), db: Session = DB):
    c = _get_case(db, user, case_id)
    data = _case_out(db, c)
    links = list(db.scalars(select(CaseLink).where(CaseLink.case_id == c.id).order_by(CaseLink.created_at)))
    notes = list(db.scalars(select(CaseNote).where(CaseNote.case_id == c.id).order_by(CaseNote.created_at)))
    files = list(db.scalars(select(Evidence).where(Evidence.case_id == c.id).order_by(Evidence.created_at)))
    ids = {n.author_id for n in notes if n.author_id} | {e.uploaded_by for e in files} | {x.linked_by for x in links}
    names = dict(db.execute(select(User.id, User.name).where(User.id.in_(ids))).all()) if ids else {}
    data["links"] = []
    for x in links:
        item = CaseLinkOut.model_validate(x)
        item.linked_by_name = names.get(x.linked_by)
        data["links"].append(item)
    timeline = []
    for n in notes:
        item = CaseNoteOut.model_validate(n)
        item.author_name = names.get(n.author_id)
        timeline.append(item)
    data["timeline"] = timeline
    evidence = []
    for e in files:
        item = evidence_out(e)
        item.uploaded_by_name = names.get(e.uploaded_by)
        evidence.append(item)
    data["evidence"] = evidence
    audit.record(db, "case.viewed", actor=user, resource_type="case", resource_id=c.id)
    db.commit()
    return data


@router.patch("/{case_id}", response_model=CaseOut)
def update_case(case_id: uuid.UUID, body: CaseUpdate, request: Request, user: User = Depends(require("cases.view")),
                db: Session = DB):
    c = _get_case(db, user, case_id)
    if c.status == CaseStatus.CLOSED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Re-open the case before editing it")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(c, k, v)
    audit.record(db, "case.updated", actor=user, resource_type="case", resource_id=c.id, details=changes,
                 request=request)
    db.commit()
    return _case_out(db, c)


@router.post("/{case_id}/status", response_model=CaseOut, summary="Move a case to its next stage")
def change_status(case_id: uuid.UUID, body: CaseStatusChange, request: Request, user: User = Depends(require("cases.view")),
                  db: Session = DB):
    c = _get_case(db, user, case_id)
    _ensure_live(c)
    if body.status not in TRANSITIONS[c.status]:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"Cannot move a case from {c.status.value} to {body.status.value}")
    if body.status == CaseStatus.CLOSED or c.status == CaseStatus.CLOSED:
        if not can(user, "cases.manage"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot close or re-open cases")
    if body.status == CaseStatus.CLOSED and not (body.resolution_notes and body.resolution_notes.strip()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Resolution notes are required to close a case")
    prev = c.status
    c.status = body.status
    now = datetime.now(timezone.utc)
    if body.status == CaseStatus.CLOSED:
        c.closed_at = now
        c.resolution_notes = body.resolution_notes
        c.summary = _summary(db, c, user)
        case_step(db, c, "resolved", body.message_to_citizen)
        for a in db.scalars(select(Alert).where(Alert.case_id == c.id, Alert.status != AlertStatus.CLOSED)):
            a.status, a.resolved_at = AlertStatus.CLOSED, now
    elif prev == CaseStatus.CLOSED:
        c.closed_at = None
    if body.status == CaseStatus.IN_PROGRESS and prev != CaseStatus.UNDER_REVIEW:
        case_step(db, c, "investigating", body.message_to_citizen)
    db.add(CaseNote(case_id=c.id, author_id=user.id, kind="status", body=body.note or f"Status -> {body.status.value}",
                    from_status=prev.value, to_status=body.status.value))
    audit.record(db, "case.status_changed", actor=user, resource_type="case", resource_id=c.id,
                 details={"from": prev.value, "to": body.status.value}, request=request)
    if c.assigned_to and c.assigned_to != user.id:
        notify(db, {c.assigned_to}, kind="case_status", title=f"{c.case_number} is now {body.status.value}",
               body=c.title, ref_type="case", ref_id=c.id)
    db.commit()
    return _case_out(db, c)


def _summary(db: Session, c: Case, closer: User) -> dict:
    links = db.execute(select(CaseLink.target_type, func.count()).where(CaseLink.case_id == c.id)
                       .group_by(CaseLink.target_type)).all()
    n_evidence = db.scalar(select(func.count()).select_from(Evidence).where(Evidence.case_id == c.id)) or 0
    n_notes = db.scalar(select(func.count()).select_from(CaseNote).where(CaseNote.case_id == c.id)) or 0
    duration_h = (datetime.now(timezone.utc) - c.created_at).total_seconds() / 3600
    return {"case_number": c.case_number, "title": c.title, "type": c.case_type.value, "priority": c.priority.value,
            "opened_at": c.created_at.isoformat(), "closed_at": datetime.now(timezone.utc).isoformat(),
            "duration_hours": round(duration_h, 2), "closed_by": closer.name,
            "linked": {t: n for t, n in links}, "evidence_items": n_evidence, "timeline_entries": n_notes,
            "resolution_notes": c.resolution_notes}


def _assign(db: Session, actor: User, case: Case, officer_id: uuid.UUID, note: str | None) -> None:
    officer = db.get(User, officer_id)
    if officer is None or officer.role not in ASSIGNABLE_ROLES or not officer.is_active:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Assignee must be an active officer or zone admin")
    load_access(db, officer)
    if case.zone_id:
        ensure_assignee_zone(officer, case.zone_id)
    case.assigned_to = officer.id
    db.add(CaseNote(case_id=case.id, author_id=actor.id, kind="assignment",
                    body=f"Assigned to {officer.name}" + (f": {note}" if note else "")))
    notify(db, {officer.id}, kind="case_assigned", title=f"Case {case.case_number} assigned to you",
           body=case.title, ref_type="case", ref_id=case.id)
    case_step(db, case, "assigned")


@router.post("/{case_id}/assign", response_model=CaseOut, summary="Assign the case to an officer")
def assign_case(case_id: uuid.UUID, body: CaseAssign, request: Request, user: User = Depends(require("cases.manage")),
                db: Session = DB):
    c = _get_case(db, user, case_id)
    _ensure_live(c)
    _assign(db, user, c, body.officer_id, body.note)
    audit.record(db, "case.assigned", actor=user, resource_type="case", resource_id=c.id,
                 details={"officer_id": body.officer_id}, request=request)
    db.commit()
    return _case_out(db, c)


@router.post("/{case_id}/links", response_model=CaseLinkOut, status_code=201,
             summary="Link an alert, citizen report, complaint or detection to the case")
def add_link(case_id: uuid.UUID, body: CaseLinkIn, request: Request, user: User = Depends(require("cases.view")),
             db: Session = DB):
    c = _get_case(db, user, case_id)
    _ensure_live(c)
    link = _link(db, user, c, body.target_type, body.target_id, body.note)
    audit.record(db, "case.linked", actor=user, resource_type="case", resource_id=c.id,
                 details={"target_type": body.target_type, "target_id": body.target_id}, request=request)
    db.commit()
    return link


@router.post("/{case_id}/notes", response_model=CaseNoteOut, status_code=201, summary="Add an investigation note")
def add_note(case_id: uuid.UUID, body: CaseNoteIn, request: Request, user: User = Depends(require("cases.view")),
             db: Session = DB):
    c = _get_case(db, user, case_id)
    _ensure_live(c)
    n = CaseNote(case_id=c.id, author_id=user.id, kind="note", body=body.body)
    db.add(n)
    db.flush()
    audit.record(db, "case.note_added", actor=user, resource_type="case", resource_id=c.id, request=request)
    db.commit()
    out = CaseNoteOut.model_validate(n)
    out.author_name = user.name
    return out


@router.post("/{case_id}/evidence", response_model=EvidenceOut, status_code=201,
             summary="Upload evidence (JPEG, PNG, MP4, MP3, PDF ...)")
async def upload_evidence(case_id: uuid.UUID, request: Request, file: UploadFile = File(...),
                          description: str | None = Form(None), user: User = Depends(require("cases.view")),
                          db: Session = DB):
    c = _get_case(db, user, case_id)
    _ensure_live(c)
    ev = await store_upload(db, file, uploaded_by=user, kind="evidence", case_id=c.id, description=description)
    db.flush()
    db.add(CaseNote(case_id=c.id, author_id=user.id, kind="evidence", body=f"Evidence added: {ev.original_name}"))
    audit.record(db, "case.evidence_added", actor=user, resource_type="case", resource_id=c.id,
                 details={"evidence_id": ev.id, "sha256": ev.sha256, "name": ev.original_name}, request=request)
    db.commit()
    return evidence_out(ev)


@router.get("/{case_id}/evidence", response_model=list[EvidenceOut])
def list_evidence(case_id: uuid.UUID, user: User = Depends(require("cases.view")), db: Session = DB):
    c = _get_case(db, user, case_id)
    return [evidence_out(e) for e in db.scalars(select(Evidence).where(Evidence.case_id == c.id))]


@router.get("/{case_id}/archive", summary="Download the archive file of a case (ZIP)", response_class=FileResponse)
def download_archive(case_id: uuid.UUID, request: Request, user: User = Depends(require("cases.view")), db: Session = DB):
    c = _get_case(db, user, case_id)
    path = media_root() / c.archive_path if c.archive_path else None
    if path is None or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This case has no archive file")
    audit.record(db, "case.archive_downloaded", actor=user, resource_type="case", resource_id=c.id, request=request)
    db.commit()
    return FileResponse(path, media_type="application/zip", filename=path.name)
