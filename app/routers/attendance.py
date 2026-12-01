from datetime import datetime, date, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, Employee, Attendance
from .auth import current_user
from ..schemas import ClockInOut

from io import BytesIO
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter


router = APIRouter(prefix="/api/attendance", tags=["Attendance"])

# Change this to your company's timezone if needed.
COMPANY_TZ = ZoneInfo("Asia/Kolkata")

def ensure_weekday(now: datetime):
    if now.weekday() >= 5:
        raise HTTPException(
            status_code=400,
            detail="Attendance is available Monday to Friday only",
        )


def get_attendance_status(now: datetime) -> str:
    current_time = now.time().replace(tzinfo=None)

    if current_time <= time(9, 30):
        return "on_time"
    if current_time < time(10, 0):
        return "late"
    return "half_day"

def get_employee_for_user(db: Session, user: User) -> Employee:
    employee = db.scalar(
        select(Employee).where(Employee.user_id == user.id)
    )

    if not employee:
        raise HTTPException(
            status_code=404,
            detail="No employee profile is linked to this account",
        )

    if not employee.is_active:
        raise HTTPException(status_code=403, detail="Employee account is inactive")

    return employee



def attendance_response(record: Attendance) -> dict:
    duration_minutes = None

    if record.clock_in and record.clock_out:
        duration_minutes = max(
            0,
            int((record.clock_out - record.clock_in).total_seconds() // 60),
        )

    return {
        "id": record.id,
        "employee_id": record.employee_id,
        "work_date": record.work_date.isoformat(),
        "clock_in": record.clock_in.isoformat() if record.clock_in else None,
        "clock_out": record.clock_out.isoformat() if record.clock_out else None,
        "status": record.status,
        "working_minutes": duration_minutes,
        "clock_in_location": {
            "lat": record.clock_in_lat,
            "lng": record.clock_in_lng,
        },
        "clock_out_location": {
            "lat": record.clock_out_lat,
            "lng": record.clock_out_lng,
        },
    }


@router.post("/check-in")
def check_in(
    payload: ClockInOut,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    employee = get_employee_for_user(db, user)

    now = datetime.now(COMPANY_TZ)
    ensure_weekday(now) 
    work_date = now.date()

    record = db.scalar(
        select(Attendance).where(
            Attendance.employee_id == employee.id,
            Attendance.work_date == work_date,
        )
    )

    if record:
        if record.clock_in:
            raise HTTPException(
                status_code=409,
                detail="You have already checked in today",
            )
        record.clock_in = now.replace(tzinfo=None)
        record.status = get_attendance_status(now)
        record.clock_in_lat = payload.latitude
        record.clock_in_lng = payload.longitude
    else:

        record = Attendance(
            employee_id=employee.id,
            work_date=work_date,
            clock_in=now.replace(tzinfo=None),
            clock_in_lat=payload.latitude,
            clock_in_lng=payload.longitude,
            status=get_attendance_status(now),
        )
        db.add(record)

    try:
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Attendance could not be recorded. Please refresh and try again.",
        )

    return {
        "message": "Check-in recorded successfully",
        **attendance_response(record),
    }



@router.post("/check-out")
def check_out(
    payload: ClockInOut,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    employee = get_employee_for_user(db, user)

    now = datetime.now(COMPANY_TZ)
    work_date = now.date()

    # Attendance is available Monday to Friday only
    ensure_weekday(now)

    # Check-out is allowed from 6:00 PM onward
    if now.time().replace(tzinfo=None) < time(18, 0):
        raise HTTPException(
            status_code=400,
            detail="Check-out is available from 6:00 PM onward",
        )

    # Find today's attendance record
    record = db.scalar(
        select(Attendance).where(
            Attendance.employee_id == employee.id,
            Attendance.work_date == work_date,
        )
    )

    if not record or not record.clock_in:
        raise HTTPException(
            status_code=400,
            detail="You must check in before checking out",
        )

    if record.clock_out:
        raise HTTPException(
            status_code=409,
            detail="You have already checked out today",
        )

    if now.replace(tzinfo=None) < record.clock_in:
        raise HTTPException(
            status_code=400,
            detail="Check-out cannot be earlier than check-in",
        )

    record.clock_out = now.replace(tzinfo=None)
    record.clock_out_lat = payload.latitude
    record.clock_out_lng = payload.longitude

    try:
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Check-out could not be recorded. Please try again.",
        )

    return {
        "message": "Check-out recorded successfully",
        **attendance_response(record),
    }

@router.get("/me")
def my_attendance(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    employee = get_employee_for_user(db, user)

    if start_date and end_date and start_date > end_date:
        raise HTTPException(400, "Start date must be before end date")

    statement = select(Attendance).where(
        Attendance.employee_id == employee.id
    )

    # Employees see the past 30 days; after the 10th, the previous month is flushed from their view.
    # (Admin/HR still see everything through GET /api/attendance.)
    today = datetime.now(COMPANY_TZ).date()
    window_start = today - timedelta(days=30)
    if today.day > 10:
        window_start = max(window_start, today.replace(day=1))
    start_date = max(start_date, window_start) if start_date else window_start

    if start_date:
        statement = statement.where(Attendance.work_date >= start_date)

    if end_date:
        statement = statement.where(Attendance.work_date <= end_date)

    records = db.scalars(
        statement.order_by(Attendance.work_date.desc())
    ).all()

    return [attendance_response(record) for record in records]





@router.get("")
def all_attendance(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    employee_id: int | None = Query(default=None),
    emp_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    if user.role not in ("admin", "hr"):
        raise HTTPException(403, "Admin or HR only")

    if start_date and end_date and start_date > end_date:
        raise HTTPException(400, "Start date must be before end date")

    statement = (
        select(Attendance, Employee)
        .join(Employee, Employee.id == Attendance.employee_id)
    )

    if start_date:
        statement = statement.where(Attendance.work_date >= start_date)

    if end_date:
        statement = statement.where(Attendance.work_date <= end_date)

    if employee_id is not None:
        statement = statement.where(Attendance.employee_id == employee_id)

    if emp_id:  # filter by the employee code, for example KGSI-002
        statement = statement.where(func.lower(Employee.emp_id) == emp_id.strip().lower())

    rows = db.execute(
        statement.order_by(
            Attendance.work_date.desc(),
            Attendance.employee_id,
        )
    ).all()

    return [
        {
            **attendance_response(attendance),
            "employee_name": employee.full_name,
            "emp_id": employee.emp_id,
        }
        for attendance, employee in rows
    ]

@router.get("/export")
def export_attendance_excel(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    emp_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    if user.role not in ("admin", "hr"):
        raise HTTPException(403, "Admin or HR only")

    if start_date and end_date and start_date > end_date:
        raise HTTPException(400, "Start date must be before end date")

    statement = (
        select(Attendance, Employee)
        .join(Employee, Employee.id == Attendance.employee_id)
    )

    if start_date:
        statement = statement.where(
            Attendance.work_date >= start_date
        )

    if end_date:
        statement = statement.where(
            Attendance.work_date <= end_date
        )

    if emp_id and emp_id.strip():
        statement = statement.where(
            func.lower(Employee.emp_id) == emp_id.strip().lower()
        )

    rows = db.execute(
        statement.order_by(
            Attendance.work_date.desc(),
            Employee.full_name
        )
    ).all()

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Attendance"

    sheet.append([
        "Employee ID / Name",
        "Clock In",
        "Clock Out",
        "Duration",
        "Day Type",
        "Date",
    ])

    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2457D6")
        cell.alignment = Alignment(horizontal="center")

    for attendance, employee in rows:
        if attendance.clock_in and attendance.clock_out:
            minutes = max(
                0,
                int(
                    (
                        attendance.clock_out - attendance.clock_in
                    ).total_seconds() // 60
                ),
            )
            hours, remaining_minutes = divmod(minutes, 60)
            duration = f"{hours}h {remaining_minutes:02d}m"
        else:
            duration = "Incomplete"

        if attendance.status == "half_day":
            day_type = "Half Day"
        elif attendance.clock_in and attendance.clock_out:
            day_type = "Full Day"
        else:
            day_type = "Incomplete"

        sheet.append([
            f"{employee.emp_id} - {employee.full_name}",
            attendance.clock_in.strftime("%I:%M %p")
            if attendance.clock_in else "—",
            attendance.clock_out.strftime("%I:%M %p")
            if attendance.clock_out else "—",
            duration,
            day_type,
            attendance.work_date,
        ])

    widths = [32, 16, 16, 16, 16, 16]

    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[
            get_column_letter(index)
        ].width = width

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    output = BytesIO()
    workbook.save(output)
    output.seek(0)

    return StreamingResponse(
        output,
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition":
                'attachment; filename="attendance_report.xlsx"'
        },
    )