import os, secrets, asyncio
from pathlib import Path
from fastapi import FastAPI, Request, Depends, HTTPException, Form, File, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import select, func, delete
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from dotenv import load_dotenv
from .database import Base, engine, get_db, SessionLocal
from .models import (
    User, Employee, Invitation, Attendance, LeaveRequest,
    Team, Holiday, JobApplication, ChatMessage, ChatAttachment
)
from .security import hash_password
from .routers.auth import router as auth_router, current_user
from .routers.hrm import router as hrm_router
from app.routers import email_routers
from .routers.attendance import router as attendance_router
from .routers.applications import router as applications_router
from .routers.posts import router as posts_router
from app.csrf import CSRFMiddleware
from .schemas import EmployeeUpdate
from .email_utils import send_email

import logging

logger = logging.getLogger(__name__)

load_dotenv()
ROOT=Path(__file__).resolve().parent.parent
app=FastAPI(title=os.getenv('APP_NAME','KGSI HRM'),version='0.1.0',description='KGSI internal HRM API')

app.add_middleware(CSRFMiddleware)

app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("APP_SECRET_KEY", "dev-only-change-me"),
    same_site="lax",
    https_only=os.getenv("COOKIE_HTTPS_ONLY", "false").lower() == "true",
    max_age=60 * 60 * 10,
)
@app.get("/api/csrf-token")
def get_csrf_token(request: Request):
    token = request.session.get("csrf_token")

    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token

    return {"csrf_token": token}

app.include_router(auth_router); app.include_router(hrm_router)
APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"

app.mount(
    "/assets",
    StaticFiles(directory=str(STATIC_DIR / "assets")),
    name="assets"
)

app.mount(
    "/js",
    StaticFiles(directory=str(STATIC_DIR / "js")),
    name="js"
)

app.mount(
    "/static",
    StaticFiles(directory=str(STATIC_DIR)),
    name="static"
)
async def purge_expired_chat():
    """Delete chat messages and attachments older than 72 hours (every 30 minutes)."""
    while True:
        try:
            with SessionLocal() as db:
                cutoff = datetime.now(ZoneInfo('Asia/Kolkata')).replace(tzinfo=None)
                expired_ids = select(ChatMessage.id).where(ChatMessage.expires_at < cutoff)
                db.execute(delete(ChatAttachment).where(ChatAttachment.message_id.in_(expired_ids)))
                db.execute(delete(ChatMessage).where(ChatMessage.expires_at < cutoff))
                db.commit()
        except Exception as e: print('chat purge failed:', e)
        await asyncio.sleep(1800)

@app.on_event('startup')
async def startup():
    Base.metadata.create_all(bind=engine)
    asyncio.create_task(purge_expired_chat())

@app.get('/health')
def health(): return {'status':'ok','service':'KGSI HRM'}

@app.get("/")
def home():
    return RedirectResponse('/login', status_code=303)

@app.get('/index')
def index(): return RedirectResponse('/')

@app.get('/style.css')
def style():
    return FileResponse(
        STATIC_DIR / "style.css",
        media_type="text/css"
    )

@app.get('/careers.css')
def careers_css():
    return FileResponse(
        STATIC_DIR / "careers.css",
        media_type="text/css"
    )


@app.get("/api/employees/pending-invitations")
def pending_invitations(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ("admin", "hr"):
        raise HTTPException(status_code=403, detail="Admin or HR only")

    now = datetime.utcnow()

    employees = db.scalars(
        select(Employee)
        .where(
            Employee.is_active == True,
            Employee.user_id.is_(None),
        )
        .order_by(Employee.full_name)
    ).all()

    results = []

    for employee in employees:
        invitation = db.scalar(
            select(Invitation)
            .where(
                Invitation.emp_id == employee.emp_id,
                Invitation.used_at.is_(None),
            )
            .order_by(Invitation.created_at.desc())
        )

        results.append({
            "id": invitation.id if invitation else None,
            "employee_id": employee.id,
            "emp_id": employee.emp_id,
            "full_name": employee.full_name,
            "email": employee.email,
            "role": invitation.role if invitation else "employee",
            "status": (
                "Expired"
                if invitation and invitation.expires_at < now
                else "Pending"
                if invitation
                else "Invitation Required"
            ),
            "expires_at": (
                invitation.expires_at.isoformat()
                if invitation
                else None
            ),
        })

    return results




@app.post("/api/employees/{employee_id}/resend-invitation")
def resend_invitation_by_employee_id(
    employee_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    if user.role not in ("admin", "hr"):
        raise HTTPException(status_code=403, detail="Admin or HR only")

    employee = db.get(Employee, employee_id)
    if not employee or not employee.is_active:
        raise HTTPException(status_code=404, detail="Active employee not found")

    # An activated employee should not receive an activation invitation.
    if employee.user_id is not None:
        raise HTTPException(
            status_code=409,
            detail="This employee has already activated their account",
        )

    invitation = db.scalar(
        select(Invitation)
        .where(Invitation.emp_id == employee.emp_id)
        .order_by(Invitation.created_at.desc())
    )

    if invitation and invitation.used_at is not None:
        invitation = None

    if invitation is None:
        invitation = Invitation(
            token_hash="pending-" + secrets.token_urlsafe(32),
            email=employee.email.strip().lower(),
            emp_id=employee.emp_id,
            full_name=employee.full_name,
            role="employee",
            expires_at=datetime.utcnow() + timedelta(hours=24),
        )
        db.add(invitation)

    raw = secrets.token_urlsafe(32)
    import hashlib
    invitation.token_hash = hashlib.sha256(raw.encode()).hexdigest()
    invitation.email = employee.email.strip().lower()
    invitation.full_name = employee.full_name
    invitation.expires_at = datetime.utcnow() + timedelta(hours=24)

    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not renew employee invitation")
        raise HTTPException(status_code=500, detail="Could not renew invitation")

    base = os.getenv("APP_BASE_URL", str(request.base_url).rstrip("/"))
    invite_url = f"{base}/activate?token={raw}"

    body = (
        f"Hello {employee.full_name},\n\n"
        "Here is your renewed KGSI HRM account invitation.\n\n"
        f"Employee ID: {employee.emp_id}\n\n"
        "Activate your account and set your password using this link:\n\n"
        f"{invite_url}\n\n"
        "This link expires in 24 hours and can only be used once.\n\n"
        "Regards,\nKGSI HRM"
    )

    try:
        send_email(
            to_email=employee.email.strip().lower(),
            subject="KGSI HRM - Renewed Employee Invitation",
            body=body,
        )
    except Exception:
        logger.exception("Employee invitation email failed")
        raise HTTPException(
            status_code=502,
            detail="Invitation was renewed, but the email could not be sent. Please retry.",
        )

    return {
        "message": "Renewed invitation email sent successfully",
        "emp_id": employee.emp_id,
        "email": employee.email,
        "expires_in_hours": 24,
    }


@app.get("/employees", response_class=HTMLResponse)
def employees_page(request: Request, db: Session = Depends(get_db)):
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None

    if not user or not user.is_active:
        return RedirectResponse("/login", status_code=303)

    if user.role not in ("admin", "hr"):
        raise HTTPException(403, "Admin or HR only")

    return FileResponse(APP_DIR / "templates" / "employees.html")


@app.get("/teams", response_class=HTMLResponse)
def teams_page(request: Request, db: Session = Depends(get_db)):
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None

    if not user or not user.is_active:
        return RedirectResponse("/login", status_code=303)

    if user.role not in ("admin", "hr", "employee"):
        raise HTTPException(403, "Permission denied")

    return FileResponse(APP_DIR / "templates" / "teams.html")

@app.get("/attendance", response_class=HTMLResponse)
def attendance_page(
    request: Request,
    db: Session = Depends(get_db),
):
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None

    if not user or not user.is_active:
        return RedirectResponse("/login", status_code=303)

    if user.role not in ("admin", "hr"):
        raise HTTPException(403, "Admin or HR only")

    return FileResponse(
        APP_DIR / "templates" / "attendance.html",
        media_type="text/html",
    )

app.include_router(email_routers.router); app.include_router(applications_router); app.include_router(posts_router)
app.include_router(attendance_router)
@app.get('/login',response_class=HTMLResponse)
def login_page(): return FileResponse(APP_DIR / "templates" / "login.html")

@app.get('/activate',response_class=HTMLResponse)
def activate_page(): return FileResponse(APP_DIR / "templates" / "activate.html")

@app.get('/admin',response_class=HTMLResponse)
def admin_page(request:Request,db:Session=Depends(get_db)):
    uid=request.session.get('user_id'); user=db.get(User,uid) if uid else None
    if not user or user.role!='admin': return RedirectResponse('/login',status_code=303)
    return FileResponse(APP_DIR / "templates" / "dashboard.html")

@app.get('/hr',response_class=HTMLResponse)
def hr_page(request:Request,db:Session=Depends(get_db)):
    uid=request.session.get('user_id'); user=db.get(User,uid) if uid else None
    if not user or user.role!='hr': return RedirectResponse('/login',status_code=303)
    return FileResponse(APP_DIR / "templates" / "dashboard.html")


@app.get('/employee',response_class=HTMLResponse)
def employee_page(request:Request,db:Session=Depends(get_db)):
    uid=request.session.get('user_id'); user=db.get(User,uid) if uid else None
    if not user or user.role!='employee': return RedirectResponse('/login',status_code=303)
    return FileResponse(APP_DIR / "templates" / "dashboard.html")

@app.get('/api/dashboard/summary')
def dashboard_summary(user:User=Depends(current_user),db:Session=Depends(get_db)):
    if user.role not in ('admin','hr'): raise HTTPException(403,'Admin or HR only')
    return {'active_employees':db.scalar(select(func.count(Employee.id)).where(Employee.is_active==True)) or 0,
            'teams':db.scalar(select(func.count(Team.id))) or 0,
            'pending_leaves':db.scalar(select(func.count(LeaveRequest.id)).where(LeaveRequest.status=='pending')) or 0,
            'today_attendance':db.scalar(select(func.count(Attendance.id)).where(Attendance.work_date==datetime.now(ZoneInfo('Asia/Kolkata')).date())) or 0}


@app.get('/api/employees')
def employees(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ('admin', 'hr'):
        raise HTTPException(403, 'Admin or HR only')

    rows = db.execute(
        select(Employee, User.role)
        .outerjoin(User, Employee.user_id == User.id)
        .where(Employee.is_active == True)
        .order_by(Employee.full_name)
    ).all()

    return [
        {
            'id': e.id,
            'emp_id': e.emp_id,
            'full_name': e.full_name,
            'email': e.email,
            'department': e.department,
            'designation': e.designation,
            'role': role or 'Pending Activation',
        }
        for e, role in rows
    ]

@app.patch("/api/employees/{employee_id}")
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ("admin", "hr"):
        raise HTTPException(403, "Admin or HR only")

    employee = db.get(Employee, employee_id)
    if not employee or not employee.is_active:
        raise HTTPException(404, "Active employee not found")

    linked_user = (
        db.get(User, employee.user_id)
        if employee.user_id
        else None
    )

    if payload.role is not None:
        if payload.role not in ("employee", "hr"):
            raise HTTPException(
                400,
                "Role must be employee or hr"
            )

    # Protect administrator accounts.
    if linked_user and linked_user.role == "admin":
        raise HTTPException(
            403,
            "Administrator accounts cannot be edited here"
        )

    # HR cannot modify another privileged account.
    if (
        user.role == "hr"
        and linked_user
        and linked_user.role == "hr"
        and linked_user.id != user.id
    ):
        raise HTTPException(
            403,
            "Only an admin can edit another HR account"
        )

    # Only administrators can change account roles.
    if user.role != "admin" and payload.role is not None:
        existing_role = (
            linked_user.role
            if linked_user
            else None
        )
        if payload.role != existing_role:
            if linked_user or payload.role != "employee":
                raise HTTPException(
                    403,
                    "Only an admin can change account roles"
                )
    email = str(payload.email).strip().lower()
    full_name = payload.full_name.strip()

    if len(full_name) < 2:
        raise HTTPException(422, "Full name must contain at least 2 characters")

    # Reject email conflicts with other employee records.
    duplicate_employee = db.scalar(
        select(Employee).where(
            Employee.email == email,
            Employee.id != employee.id,
        )
    )
    if duplicate_employee:
        raise HTTPException(409, "Email is already assigned to another employee")

    # Reject email conflicts with another login account.
    duplicate_user = db.scalar(
        select(User).where(User.email == email)
    )
    if duplicate_user and duplicate_user.id != employee.user_id:
        raise HTTPException(409, "Email is already used by another account")

    try:
        old_email = employee.email.lower()
        email_changed = old_email != email

        employee.full_name = full_name
        employee.email = email
        employee.department = (
            payload.department.strip() if payload.department else None
        )
        employee.designation = (
            payload.designation.strip() if payload.designation else None
        )

        # Keep an activated user's login details consistent.
        if linked_user:
            linked_user.email = email
            if payload.role is not None:
                linked_user.role = payload.role

        # Keep the latest unused invitation consistent with the employee.
        pending_invitations = db.scalars(
            select(Invitation).where(
                Invitation.emp_id == employee.emp_id,
                Invitation.used_at.is_(None),
            )
        ).all()

        if email_changed:
            # Old links should no longer be usable after an email change.
            for invitation in pending_invitations:
                invitation.used_at = datetime.utcnow()
        else:
            for invitation in pending_invitations:
                invitation.email = email
                invitation.full_name = full_name
                if payload.role is not None:
                    invitation.role = payload.role

        db.commit()

    except Exception:
        db.rollback()
        logger.exception("Employee update failed")
        raise HTTPException(500, "Could not update employee")

    return {
        "message": "Employee updated successfully",
        "id": employee.id,
        "emp_id": employee.emp_id,
        "full_name": employee.full_name,
        "email": employee.email,
        "department": employee.department,
        "designation": employee.designation,
        "role": linked_user.role if linked_user else payload.role,
        "email_changed": email_changed,
    }

@app.delete('/api/employees/{employee_id}')
def delete_employee(
    employee_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role != "admin":
        raise HTTPException(403, "Admin only")

    employee = db.get(Employee, employee_id)

    if not employee:
        raise HTTPException(404, "Employee not found")

    try:
        # Delete records belonging exclusively to this employee.
        db.query(Attendance).filter(
            Attendance.employee_id == employee.id
        ).delete(synchronize_session=False)

        db.query(LeaveRequest).filter(
            LeaveRequest.employee_id == employee.id
        ).delete(synchronize_session=False)

        # Delete the linked login account, if one exists.
        if employee.user_id:
            account = db.get(User, employee.user_id)

            if account:
                db.delete(account)

        # Delete the employee record.
        db.delete(employee)

        # Save all changes together.
        db.commit()

        return {
            "message": "Employee and associated records deleted successfully",
            "emp_id": employee.emp_id,
        }

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "Deletion failed because related records may still exist. "
                "No changes were saved. Check database relationships."
            ),
        )

@app.get('/careers',response_class=HTMLResponse)
def careers_page():
    return FileResponse(APP_DIR / "templates" / "careers.html")

@app.post('/submit-application',response_class=HTMLResponse)
async def submit_application(
    job_role: str = Form(...), full_name: str = Form(...), phone: str = Form(...),
    email: str = Form(...), education: str = Form(...), resume: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    import uuid
    from pathlib import Path as P
    from fastapi.responses import HTMLResponse
    from sqlalchemy.exc import SQLAlchemyError
    allowed={'.pdf','.doc','.docx'}
    suffix=P(resume.filename or '').suffix.lower()
    if suffix not in allowed: raise HTTPException(400,'Resume must be PDF, DOC or DOCX')
    if not full_name.strip() or not email.strip() or not phone.strip(): raise HTTPException(400,'Please complete required fields')
    content=await resume.read(5*1024*1024+1)
    if len(content)>5*1024*1024: raise HTTPException(413,'Resume must be 5 MB or smaller')
    upload_dir= ROOT /'uploads'/'resumes'; upload_dir.mkdir(parents=True,exist_ok=True)
    filename=f'{uuid.uuid4().hex}{suffix}'
    (upload_dir/filename).write_bytes(content)
    try:
        row=JobApplication(job_role=job_role[:160],full_name=full_name.strip()[:160],email=email.strip().lower(),phone=phone.strip()[:30],education=education.strip()[:200],resume_filename=filename)
        db.add(row); db.commit()
    except Exception:
        (upload_dir/filename).unlink(missing_ok=True); db.rollback()
        raise HTTPException(500,'Application could not be saved')
    return HTMLResponse('<!doctype html><html><meta charset="utf-8"><title>Application submitted</title><body style="font-family:Arial;padding:48px"><h1>Application submitted successfully</h1><p>Thank you for applying to KGSI Solutions.</p><a href="/">Return to HRM</a></body></html>')


# ---- Pages added for NexoraHR features (role checks happen here; data checks happen in the API)
def _page(name, allowed):
    def view(request: Request, db: Session = Depends(get_db)):
        uid = request.session.get("user_id"); user = db.get(User, uid) if uid else None
        if not user or not user.is_active: return RedirectResponse("/login", status_code=303)
        if user.role not in allowed: return RedirectResponse(f"/{user.role}", status_code=303)
        return FileResponse(APP_DIR / "templates" / name, media_type="text/html")
    return view
app.get("/applications", response_class=HTMLResponse)(_page("applications.html", ("admin", "hr")))
app.get("/leaves", response_class=HTMLResponse)(_page("leaves.html", ("admin", "hr", "employee")))
app.get("/holidays", response_class=HTMLResponse)(_page("holidays.html", ("admin", "hr", "employee")))
app.get("/chat", response_class=HTMLResponse)(_page("chat.html", ("admin", "hr", "employee")))
