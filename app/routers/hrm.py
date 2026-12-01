from datetime import datetime, date, time, timedelta
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import select, and_, delete
from ..email_utils import send_email
from ..database import get_db
from ..models import User, Employee, Attendance, Team, TeamMember, LeaveRequest, Holiday, ChatMessage, ChatAttachment
from ..schemas import ClockInOut, LeaveCreate, TeamCreate, ChatCreate
from .auth import current_user, roles

router = APIRouter(prefix="/api", tags=["HRM"])
MAX_FILE_SIZE = 30 * 1024 * 1024
ALLOWED_FILE_TYPES = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".ppt": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".txt": "text/plain",
}
IST = ZoneInfo("Asia/Kolkata")
def now_ist_naive(): return datetime.now(IST).replace(tzinfo=None)
def today_ist(): return datetime.now(IST).date()

def my_employee(user: User, db: Session):
    emp=db.scalar(select(Employee).where(Employee.user_id==user.id))
    if not emp: raise HTTPException(400,"No employee profile linked to this account")
    return emp

@router.post("/teams")
def create_team(
    payload: TeamCreate,
    user: User = Depends(roles("admin", "hr")),
    db: Session = Depends(get_db),
):
    name = payload.name.strip()
    project_name = payload.project_name.strip() if payload.project_name else None

    if len(name) < 2:
        raise HTTPException(422, "Team name must contain at least 2 characters")

    if db.scalar(select(Team).where(Team.name == name)):
        raise HTTPException(409, "Team name already exists")

    # Validate all employee IDs before creating the team.
    employee_ids = list(dict.fromkeys(
        emp_id.strip() for emp_id in payload.employee_ids if emp_id.strip()
    ))

    employees = []
    for emp_id in employee_ids:
        emp = db.scalar(
            select(Employee).where(
                Employee.emp_id == emp_id,
                Employee.is_active.is_(True),
            )
        )
        if not emp:
            raise HTTPException(404, f"Active employee {emp_id} not found")
        employees.append(emp)

    try:
        team = Team(
            name=name,
            project_name=project_name,
            created_by_user_id=user.id,
        )
        db.add(team)
        db.flush()

        for emp in employees:
            db.add(TeamMember(team_id=team.id, employee_id=emp.id))

        db.commit()
        db.refresh(team)

        return {
            "id": team.id,
            "name": team.name,
            "project_name": team.project_name,
            "members": [
                {"emp_id": e.emp_id, "full_name": e.full_name}
                for e in employees
            ],
        }
    except Exception:
        db.rollback()
        raise


@router.get("/teams")
def list_teams(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role == "admin":
        teams = db.scalars(select(Team).order_by(Team.name)).all()
    elif user.role == "hr":
        # HR can manage team metadata but cannot read chat content.
        teams = db.scalars(select(Team).order_by(Team.name)).all()
    else:
        emp = my_employee(user, db)
        teams = db.scalars(
            select(Team)
            .join(TeamMember, TeamMember.team_id == Team.id)
            .where(TeamMember.employee_id == emp.id)
            .order_by(Team.name)
        ).all()

    result = []
    for team in teams:
        members = db.execute(
            select(Employee.emp_id, Employee.full_name)
            .join(TeamMember, TeamMember.employee_id == Employee.id)
            .where(TeamMember.team_id == team.id)
            .order_by(Employee.full_name)
        ).all()

        result.append({
            "id": team.id,
            "name": team.name,
            "project_name": team.project_name,
            "members": [
                {"emp_id": emp_id, "full_name": full_name}
                for emp_id, full_name in members
            ],
        })

    return result


from pydantic import BaseModel, Field


class TeamUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    project_name: str | None = Field(default=None, max_length=160)


class TeamMembersUpdate(BaseModel):
    employee_ids: list[str] = Field(default_factory=list)


@router.patch("/teams/{team_id}")
def update_team(
    team_id: int,
    payload: TeamUpdate,
    user: User = Depends(roles("admin", "hr")),
    db: Session = Depends(get_db),
):
    team = db.get(Team, team_id)
    if not team:
        raise HTTPException(404, "Team not found")

    name = payload.name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Team name must contain at least 2 characters")

    duplicate = db.scalar(
        select(Team).where(Team.name == name, Team.id != team_id)
    )
    if duplicate:
        raise HTTPException(409, "Team name already exists")

    team.name = name
    team.project_name = (
        payload.project_name.strip() if payload.project_name else None
    )
    db.commit()

    return {
        "id": team.id,
        "name": team.name,
        "project_name": team.project_name,
    }


@router.put("/teams/{team_id}/members")
def replace_team_members(
    team_id: int,
    payload: TeamMembersUpdate,
    user: User = Depends(roles("admin", "hr")),
    db: Session = Depends(get_db),
):
    team = db.get(Team, team_id)
    if not team:
        raise HTTPException(404, "Team not found")

    employee_ids = list(dict.fromkeys(
        emp_id.strip()
        for emp_id in payload.employee_ids
        if emp_id.strip()
    ))

    added_members = []

    for emp_id in employee_ids:
        employee = db.scalar(
            select(Employee).where(
                Employee.emp_id == emp_id,
                Employee.is_active.is_(True),
            )
        )

        if not employee:
            raise HTTPException(
                404, f"Active employee {emp_id} not found"
            )

        # Check whether the employee is already in this team
        existing_member = db.scalar(
            select(TeamMember).where(
                TeamMember.team_id == team_id,
                TeamMember.employee_id == employee.id,
            )
        )

        # Add only if not already a member
        if not existing_member:
            db.add(
                TeamMember(
                    team_id=team_id,
                    employee_id=employee.id,
                )
            )
            added_members.append({
                "emp_id": employee.emp_id,
                "full_name": employee.full_name,
            })

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "message": "New members added successfully",
        "team_id": team_id,
        "added_members": added_members,
    }

@router.delete("/teams/{team_id}/members")
def remove_team_member(
    team_id: int,
    emp_id: str,
    user: User = Depends(roles("admin", "hr")),
    db: Session = Depends(get_db),
):
    team = db.get(Team, team_id)

    if not team:
        raise HTTPException(404, "Team not found")

    employee = db.scalar(
        select(Employee).where(Employee.emp_id == emp_id)
    )

    if not employee:
        raise HTTPException(404, "Employee not found")

    membership = db.scalar(
        select(TeamMember).where(
            TeamMember.team_id == team_id,
            TeamMember.employee_id == employee.id,
        )
    )

    if not membership:
        raise HTTPException(
            404, "Employee is not a member of this team"
        )

    db.delete(membership)
    db.commit()

    return {
        "message": f"Employee {emp_id} removed from team",
        "team_id": team_id,
        "emp_id": emp_id,
    }

@router.delete("/teams/{team_id}")
def delete_team(
    team_id: int,
    user: User = Depends(roles("admin")),
    db: Session = Depends(get_db),
):
    team = db.get(Team, team_id)

    if not team:
        raise HTTPException(404, "Team not found")

    try:
        # Remove team member assignments first
        db.execute(
            delete(TeamMember).where(
                TeamMember.team_id == team_id
            )
        )

        # Remove chat attachments and messages associated with this team
        team_message_ids = select(ChatMessage.id).where(ChatMessage.team_id == team_id)
        db.execute(
            delete(ChatAttachment).where(
                ChatAttachment.message_id.in_(team_message_ids)
            )
        )
        db.execute(
            delete(ChatMessage).where(
                ChatMessage.team_id == team_id
            )
        )

        # Delete the team
        db.delete(team)
        db.commit()

    except Exception:
        db.rollback()
        raise

    return {
        "message": "Team deleted successfully",
        "team_id": team_id,
    }


def ensure_chat_access(db: Session, user: User, team_id: int):
    """Admin, HR and that team's members may use a team's chat."""
    if not db.get(Team, team_id): raise HTTPException(404, "Team not found")
    emp = my_employee(user, db)
    if user.role not in ('admin', 'hr'):
        if not db.scalar(select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.employee_id == emp.id)):
            raise HTTPException(403, "Only team members can use this chat")
    return emp

@router.post('/teams/{team_id}/chat')
def send_chat(team_id:int,payload:ChatCreate,user:User=Depends(current_user),db:Session=Depends(get_db)):
    emp=ensure_chat_access(db,user,team_id)
    now=now_ist_naive(); msg=ChatMessage(team_id=team_id,sender_employee_id=emp.id,message=payload.message,created_at=now,expires_at=now+timedelta(hours=72)); db.add(msg); db.commit()
    return {"id":msg.id,"message":msg.message,"created_at":msg.created_at,"expires_at":msg.expires_at}


@router.post("/teams/{team_id}/chat/upload")
def upload_chat_file(
    team_id: int,
    file: UploadFile = File(...),
    message: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    emp = ensure_chat_access(db, user, team_id)

    file_name = Path((file.filename or "").replace("\\", "/")).name
    if not file_name or len(file_name) > 255:
        raise HTTPException(status_code=400, detail="Invalid filename")

    extension = Path(file_name).suffix.lower()
    if extension not in ALLOWED_FILE_TYPES:
        raise HTTPException(status_code=400, detail="File type is not supported")

    clean_message = message.strip()
    if len(clean_message) > 5000:
        raise HTTPException(status_code=422, detail="Message is too long")

    content = file.file.read(MAX_FILE_SIZE + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="Maximum file size is 30 MB")

    now = now_ist_naive()
    expires_at = now + timedelta(hours=72)
    content_type = ALLOWED_FILE_TYPES[extension]

    try:
        msg = ChatMessage(
            team_id=team_id,
            sender_employee_id=emp.id,
            message=clean_message,
            created_at=now,
            expires_at=expires_at,
        )
        db.add(msg)
        db.flush()

        attachment = ChatAttachment(
            message_id=msg.id,
            file_name=file_name,
            file_type=content_type,
            file_size=len(content),
            file_data=content,
            created_at=now,
        )
        db.add(attachment)
        db.commit()
        db.refresh(msg)
        db.refresh(attachment)
    except Exception:
        db.rollback()
        raise

    return {
        "id": msg.id,
        "message": msg.message,
        "created_at": msg.created_at,
        "expires_at": msg.expires_at,
        "attachment": {
            "id": attachment.id,
            "file_name": attachment.file_name,
            "file_type": attachment.file_type,
            "file_size": attachment.file_size,
            "download_url": f"/api/teams/{team_id}/chat/files/{attachment.id}",
        },
    }


@router.get("/teams/{team_id}/chat/files/{attachment_id}")
def download_chat_file(
    team_id: int,
    attachment_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    ensure_chat_access(db, user, team_id)
    now = now_ist_naive()
    attachment = db.scalar(
        select(ChatAttachment)
        .join(ChatMessage, ChatMessage.id == ChatAttachment.message_id)
        .where(
            ChatAttachment.id == attachment_id,
            ChatMessage.team_id == team_id,
            ChatMessage.expires_at > now,
        )
    )
    if not attachment:
        raise HTTPException(status_code=404, detail="File not found or expired")

    encoded_name = quote(attachment.file_name, safe="")
    return Response(
        content=attachment.file_data,
        media_type=attachment.file_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/teams/{team_id}/chat")
def read_chat(team_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ensure_chat_access(db, user, team_id)
    now = now_ist_naive()
    rows = db.execute(
        select(ChatMessage, Employee)
        .join(Employee, Employee.id == ChatMessage.sender_employee_id)
        .where(
            ChatMessage.team_id == team_id,
            ChatMessage.expires_at > now,
        )
        .order_by(ChatMessage.created_at.asc())
        .limit(300)
    ).all()

    message_ids = [msg.id for msg, _ in rows]
    attachments_by_message = {}
    if message_ids:
        attachments = db.scalars(
            select(ChatAttachment).where(ChatAttachment.message_id.in_(message_ids))
        ).all()
        for file in attachments:
            attachments_by_message.setdefault(file.message_id, []).append({
                "id": file.id,
                "file_name": file.file_name,
                "file_type": file.file_type,
                "file_size": file.file_size,
                "download_url": f"/api/teams/{team_id}/chat/files/{file.id}",
            })

    result = []
    for msg, emp in rows:
        result.append({
            "id": msg.id,
            "sender_employee_id": msg.sender_employee_id,
            "sender_name": emp.full_name,
            "emp_id": emp.emp_id,
            "message": msg.message,
            "created_at": msg.created_at,
            "expires_at": msg.expires_at,
            "attachments": attachments_by_message.get(msg.id, []),
        })
    return result

@router.post('/leaves')
def apply_leave(payload:LeaveCreate,user:User=Depends(current_user),db:Session=Depends(get_db)):
    if payload.end_date < payload.start_date: raise HTTPException(400,"End date must be on or after start date")
    emp=my_employee(user,db); row=LeaveRequest(employee_id=emp.id,start_date=payload.start_date,end_date=payload.end_date,reason=payload.reason); db.add(row); db.commit(); return {"id":row.id,"status":row.status}

@router.get('/leaves')
def list_leaves(user:User=Depends(current_user),db:Session=Depends(get_db)):
    if user.role in ('admin','hr'): rows=db.scalars(select(LeaveRequest).order_by(LeaveRequest.created_at.desc())).all()
    else:
        emp=my_employee(user,db); rows=db.scalars(select(LeaveRequest).where(LeaveRequest.employee_id==emp.id).order_by(LeaveRequest.created_at.desc())).all()
    names={e.id:(e.emp_id,e.full_name) for e in db.scalars(select(Employee)).all()}
    return [{"id":r.id,"employee_id":r.employee_id,"emp_id":names.get(r.employee_id,("",""))[0],"employee_name":names.get(r.employee_id,("",""))[1],"start_date":r.start_date,"end_date":r.end_date,"reason":r.reason,"status":r.status} for r in rows]

@router.post('/leaves/{leave_id}/decision')
def decide_leave(leave_id:int,decision:str,user:User=Depends(roles('admin','hr')),db:Session=Depends(get_db)):
    if decision not in ('approved','rejected'): raise HTTPException(400,"Decision must be approved or rejected")
    row=db.get(LeaveRequest,leave_id)
    if not row: raise HTTPException(404,"Leave request not found")
    row.status=decision; row.reviewed_by_user_id=user.id; row.reviewed_at=datetime.utcnow(); db.commit(); return {"id":row.id,"status":row.status}

@router.get('/holidays')
def holidays(all:bool=False,user:User=Depends(current_user),db:Session=Depends(get_db)):
    q=select(Holiday).order_by(Holiday.holiday_date)
    if not (all and user.role in ('admin','hr')): q=q.where(Holiday.holiday_date>=today_ist())  # employees see upcoming only
    return [{"id":h.id,"name":h.name,"date":h.holiday_date,"description":h.description} for h in db.scalars(q).all()]

@router.post('/holidays')
def add_holiday(name:str,holiday_date:date,description:str|None=None,user:User=Depends(roles('admin','hr')),db:Session=Depends(get_db)):
    h=Holiday(name=name,holiday_date=holiday_date,description=description); db.add(h); db.commit(); return {"id":h.id,"name":h.name,"date":h.holiday_date}


@router.delete('/holidays/{holiday_id}')
def delete_holiday(holiday_id:int,user:User=Depends(roles('admin','hr')),db:Session=Depends(get_db)):
    h=db.get(Holiday,holiday_id)
    if not h: raise HTTPException(404,"Holiday not found")
    db.delete(h); db.commit(); return {"message":"Holiday deleted"}