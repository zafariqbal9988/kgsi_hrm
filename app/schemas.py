from datetime import date
from pydantic import BaseModel, EmailStr, Field, ConfigDict

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class EmployeeCreate(BaseModel):
    emp_id: str = Field(min_length=2, max_length=40)
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    role: str = "employee"
    department: str | None = None
    designation: str | None = None

class ClockInOut(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

class LeaveCreate(BaseModel):
    start_date: date
    end_date: date
    reason: str = Field(min_length=3, max_length=2000)

class TeamCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    project_name: str | None = Field(default=None, max_length=160)
    employee_ids: list[str] = Field(default_factory=list)

class ChatCreate(BaseModel):
    message: str = Field(min_length=1, max_length=3000)

class ActivateIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=10, max_length=200)

from pydantic import BaseModel, Field

class TeamMembersUpdate(BaseModel):
    employee_ids: list[str] = Field(default_factory=list)

class EmployeeUpdate(BaseModel):
    full_name: str = Field(
        min_length=2,
        max_length=160
    )
    email: EmailStr
    department: str | None = Field(
        default=None,
        max_length=100
    )
    designation: str | None = Field(
        default=None,
        max_length=100
    )
    role: str | None = None
