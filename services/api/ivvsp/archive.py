"""NFR-25: closed cases move to an archive file when their extra retention is over.

The file is a ZIP with ``case.json`` (the case, its timeline, and everything linked to it), the pictures and the evidence.
The case itself stays readable in the console. Its sightings are no longer protected after this, so the purge deletes them.
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import audit
from .logic import media_root
from .models import Alert, Case, CaseLink, CaseNote, CaseStatus, Complaint, Detection, Evidence, Report, User

BATCH = 100         # cases in one run; the next run takes the rest
LINKED = {"alert": Alert, "report": Report, "complaint": Complaint, "detection": Detection}
NOT_ARCHIVED = {"embedding"}


def _row(obj) -> dict:
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in NOT_ARCHIVED}


def _contents(db: Session, case: Case) -> tuple[dict, set[str]]:
    """The case as plain data, and the stored files that belong to it."""
    links = list(db.scalars(select(CaseLink).where(CaseLink.case_id == case.id)))
    linked = {kind: {x.target_id for x in links if x.target_type == kind} for kind in LINKED}
    alerts = list(db.scalars(select(Alert).where(or_(Alert.case_id == case.id, Alert.id.in_(linked["alert"])))))
    seen = linked["detection"] | {i for a in alerts for i in (a.detection_id, a.related_detection_id) if i}
    detections = list(db.scalars(select(Detection).where(Detection.id.in_(seen))))
    reports = list(db.scalars(select(Report).where(Report.id.in_(linked["report"]))))
    complaints = list(db.scalars(select(Complaint).where(Complaint.id.in_(linked["complaint"]))))
    evidence = list(db.scalars(select(Evidence).where(or_(
        Evidence.case_id == case.id, Evidence.report_id.in_(linked["report"]),
        Evidence.complaint_id.in_(linked["complaint"])))))
    notes = list(db.scalars(select(CaseNote).where(CaseNote.case_id == case.id).order_by(CaseNote.created_at)))
    people = {n.author_id for n in notes} | {case.created_by, case.assigned_to} - {None}
    staff = dict(db.execute(select(User.id, User.name).where(User.id.in_(people))).all())

    files = {p for d in detections for p in (d.snapshot_path, d.plate_crop_path)} | {e.file_path for e in evidence}
    files |= {p for a in alerts if a.details for p in a.details.get("pictures", [])}
    files |= {a.details.get("snapshot_path") for a in alerts if a.details} | {c.audio_path for c in complaints}
    data = {"case": _row(case), "timeline": [_row(n) for n in notes], "staff": {str(i): name for i, name in staff.items()},
            "links": [_row(x) for x in links], "alerts": [_row(a) for a in alerts],
            "detections": [_row(d) for d in detections], "reports": [_row(r) for r in reports],
            "complaints": [_row(c) for c in complaints], "evidence": [_row(e) for e in evidence]}
    return data, {f for f in files if f}


def archive_case(db: Session, case: Case, now: datetime) -> Path:
    data, files = _contents(db, case)
    root = media_root()
    rel = Path("archive") / f"{now:%Y}" / f"{case.case_number}.zip"
    out = root / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".part")
    data["missing_files"] = sorted(f for f in files if not (root / f).is_file())
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("case.json", json.dumps(audit.jsonable(data), indent=1, ensure_ascii=False))
        for f in sorted(files - set(data["missing_files"])):
            z.write(root / f, f"files/{f}")
    with part.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    part.replace(out)            # a crash before this leaves only a .part file, and the case stays as it was
    case.archived_at, case.archive_path, case.archive_sha256 = now, rel.as_posix(), digest
    audit.record(db, "case.archived", actor_role="system", resource_type="case", resource_id=case.id,
                 details={"case_number": case.case_number, "sha256": digest, "files": len(files)})
    return out


def due(days: int, now: datetime):
    return (Case.status == CaseStatus.CLOSED, Case.archived_at.is_(None), Case.closed_at < now - timedelta(days=days))


def archive_closed_cases(db: Session, days: int, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    cases = list(db.scalars(select(Case).where(*due(days, now)).order_by(Case.closed_at).limit(BATCH)
                            .with_for_update(skip_locked=True)))
    for case in cases:
        archive_case(db, case, now)
    return len(cases)
