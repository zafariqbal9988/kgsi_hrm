
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr

from ..models import User
from .auth import roles
from ..email_utils import send_email

router = APIRouter(prefix="/api/email", tags=["Email"])


class EmailTestRequest(BaseModel):
    to_email: EmailStr


@router.post("/test")
def test_email(
    payload: EmailTestRequest,
    user: User = Depends(roles("admin", "hr")),
):
    try:
        send_email(
            to_email=str(payload.to_email),
            subject="KGSI HRM - Email Test",
            body=(
                "Hello,\n\n"
                "Your KGSI HRM email configuration is working.\n\n"
                "Regards,\nKGSI HRM"
            ),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Email sending failed: {type(exc).__name__}",
        )

    return {"message": "Test email sent successfully"}
