from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from sqlalchemy import select
from ..database import get_db
from ..models import User, Employee, Invitation
from ..schemas import LoginIn, EmployeeCreate, ActivateIn
from ..security import verify_password, hash_password
import hashlib, secrets, os
import logging
from ..email_utils import send_email
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["authentication"])

def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    uid = request.session.get("user_id")
    if not uid: raise HTTPException(401, "Please log in")
    user = db.get(User, uid)
    if not user or not user.is_active: raise HTTPException(401, "Account inactive")
    return user

def roles(*allowed):
    def check(user: User = Depends(current_user)):
        if user.role not in allowed: raise HTTPException(403, "Permission denied")
        return user
    return check

@router.post("/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["csrf_token"] = secrets.token_urlsafe(32)
    return {"message":"Login successful", "role":user.role, "redirect":f"/{user.role}"}

@router.post("/logout")
def logout(request: Request):
    request.session.clear(); return {"message":"Logged out"}

@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    emp = db.scalar(select(Employee).where(Employee.user_id == user.id))
    return {"id":user.id,"email":user.email,"role":user.role,"employee_id":emp.emp_id if emp else None,"name":emp.full_name if emp else None}


@router.post("/employees/invite")
def invite_employee(
    payload: EmployeeCreate,
    request: Request,
    db: Session = Depends(get_db),
    admin_hr: User = Depends(roles("admin", "hr")),
):
    if payload.role not in ("employee", "hr"):
        raise HTTPException(400, "Role must be employee or hr")

    email = payload.email.lower().strip()
    emp_id = payload.emp_id.strip()

    if (
        db.scalar(select(User).where(User.email == email))
        or db.scalar(
            select(Employee).where(
                (Employee.email == email) | (Employee.emp_id == emp_id)
            )
        )
    ):
        raise HTTPException(409, "Email or employee ID already exists")

    employee = Employee(
        emp_id=emp_id,
        full_name=payload.full_name,
        email=email,
        department=payload.department,
        designation=payload.designation,
        is_active=True,
    )

    db.add(employee)

    try:
        db.flush()

        raw = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw.encode()).hexdigest()

        invitation = Invitation(
            token_hash=token_hash,
            email=email,
            emp_id=emp_id,
            full_name=payload.full_name,
            role=payload.role,
            expires_at=datetime.utcnow() + timedelta(hours=24),
        )

        db.add(invitation)
        db.commit()

    except Exception as exc:
        logger.exception("Renewed employee invitation email failed")
        raise HTTPException(
            status_code=502,
            detail=(
                "The invitation was renewed, but the email could not "
                "be sent. Check the local Uvicorn terminal for details."
            ),
        ) from exc

    base = os.getenv(
        "APP_BASE_URL",
        str(request.base_url).rstrip("/"),
    )
    invite_url = f"{base}/activate?token={raw}"

    body = (
        f"Hello {payload.full_name},\n\n"
        "Welcome to KGSI HRM!\n\n"
        f"Your Employee ID: {emp_id}\n"
        f"Your role: {payload.role}\n\n"
        "Your account invitation is ready. Use the secure link below "
        "to activate your account and set your password:\n\n"
        f"{invite_url}\n\n"
        "This invitation expires in 24 hours and can only be used once.\n\n"
        "If you were not expecting this invitation, please contact HR.\n\n"
        "Regards,\nKGSI HRM"
    )

    try:
        send_email(
            to_email=email,
            subject="KGSI HRM - Employee Account Invitation",
            body=body,
        )
    except Exception:
        # The employee and invitation are already saved.
        # Do not expose SMTP details or the activation token in the response.
        raise HTTPException(
            status_code=502,
            detail=(
                "Employee invitation was created, but the email could "
                "not be sent. Please retry sending the invitation."
            ),
        )

    return {
        "message": "Employee created and invitation email sent successfully",
        "emp_id": emp_id,
        "email": email,
        "expires_in_hours": 24,
    }

@router.post("/activate")
def activate_account(payload: ActivateIn, request: Request, db: Session = Depends(get_db)):
    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == token_hash))
    if not invitation or invitation.used_at or invitation.expires_at < datetime.utcnow(): raise HTTPException(400, "Invitation is invalid, expired, or already used")
    user = User(email=invitation.email,password_hash=hash_password(payload.password),role=invitation.role,is_active=True)
    db.add(user); db.flush()
    employee = db.scalar(select(Employee).where(Employee.emp_id == invitation.emp_id))
    employee.user_id = user.id; invitation.used_at = datetime.utcnow()
    db.commit()
    return {"message":"Account activated. You can now log in."}



@router.post("/employees/resend-invitation")
def resend_employee_invitation(
    email: str,
    request: Request,
    db: Session = Depends(get_db),
    admin_hr: User = Depends(roles("admin", "hr")),
):
    email = email.strip().lower()

    # Find the latest invitation for this email.
    invitation = db.scalar(
        select(Invitation)
        .where(
            Invitation.email == email,
            Invitation.used_at.is_(None),
        )
        .order_by(Invitation.expires_at.desc())
    )

    if not invitation:
        raise HTTPException(
            404,
            "No unused invitation found for this email address",
        )

    # Generate a new, single-use token.
    raw = secrets.token_urlsafe(32)
    invitation.token_hash = hashlib.sha256(raw.encode()).hexdigest()
    invitation.expires_at = datetime.utcnow() + timedelta(hours=24)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    base = os.getenv(
        "APP_BASE_URL",
        str(request.base_url).rstrip("/"),
    )
    invite_url = f"{base}/activate?token={raw}"

    body = (
        f"Hello {invitation.full_name},\n\n"
        "Here is your renewed KGSI HRM account invitation.\n\n"
        f"Employee ID: {invitation.emp_id}\n\n"
        "Activate your account and set your password using this link:\n\n"
        f"{invite_url}\n\n"
        "This link expires in 24 hours and can only be used once.\n\n"
        "Regards,\nKGSI HRM"
    )

    try:
        send_email(
            to_email=email,
            subject="KGSI HRM - Renewed Employee Invitation",
            body=body,
        )
    except Exception:
        logger.exception("Renewed employee invitation email failed")
        raise HTTPException(
            502,
            "The invitation was renewed, but the email could not be sent. Please retry.",
        )

    return {
        "message": "Renewed invitation email sent successfully",
        "email": email,
        "expires_in_hours": 24,
    }

