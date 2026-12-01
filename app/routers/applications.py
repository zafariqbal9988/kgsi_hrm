"""Careers applications for Admin/HR: review candidates and decide interview / no interview."""
import re
from datetime import datetime
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import User, JobApplication
from .auth import roles

router = APIRouter(prefix="/api/applications", tags=["Careers (Admin/HR)"])
RESUMES = Path(__file__).resolve().parent.parent.parent / "uploads" / "resumes"
staff = roles("admin", "hr")

class Decision(BaseModel):
    decision: Literal["interview", "no_interview"]
    notes: str | None = Field(default=None, max_length=1000)
    interview_at: datetime | None = None  # optional interview date/time

def to_dict(a: JobApplication, reviewer: str | None = None):
    return {"id": a.id, "job_role": a.job_role, "full_name": a.full_name, "email": a.email, "phone": a.phone, "education": a.education,
            "applied_at": a.created_at, "status": a.status, "notes": a.admin_notes, "interview_at": a.interview_at,
            "reviewed_by": reviewer, "reviewed_at": a.reviewed_at, "resume_url": f"/api/applications/{a.id}/resume"}

@router.get("/summary")
def summary(_: User = Depends(staff), db: Session = Depends(get_db)):
    rows = dict(db.execute(select(JobApplication.status, func.count()).group_by(JobApplication.status)).all())
    return {"new": rows.get("new", 0), "interview": rows.get("interview", 0), "no_interview": rows.get("no_interview", 0), "total": sum(rows.values())}

@router.get("")
def list_applications(status: Literal["new", "interview", "no_interview"] | None = None, _: User = Depends(staff), db: Session = Depends(get_db)):
    q = select(JobApplication).order_by(JobApplication.created_at.desc())
    if status: q = q.where(JobApplication.status == status)
    names = {u.id: u.email for u in db.scalars(select(User)).all()}
    return [to_dict(a, names.get(a.reviewed_by_user_id)) for a in db.scalars(q).all()]

@router.get("/{app_id}/resume")
def download_resume(app_id: int, _: User = Depends(staff), db: Session = Depends(get_db)):
    a = db.get(JobApplication, app_id)
    path = RESUMES / (a.resume_filename if a else "")
    if not a or Path(a.resume_filename).name != a.resume_filename or not path.is_file(): raise HTTPException(404, "Resume file not found")
    nice = re.sub(r"[^A-Za-z0-9_-]+", "_", a.full_name) + path.suffix
    return FileResponse(path, filename=nice)

@router.post("/{app_id}/decision")
def decide(app_id: int, b: Decision, user: User = Depends(staff), db: Session = Depends(get_db)):
    a = db.get(JobApplication, app_id)
    if not a: raise HTTPException(404, "Application not found")
    a.status, a.admin_notes = b.decision, (b.notes or None)
    a.interview_at = b.interview_at if b.decision == "interview" else None
    a.reviewed_by_user_id, a.reviewed_at = user.id, datetime.utcnow(); db.commit()
    return to_dict(a, user.email)
