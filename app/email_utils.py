
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv

# Load the project's root .env file
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def send_email(to_email: str, subject: str, body: str) -> None:
    host = os.getenv("SMTP_HOST", "smtp.hostinger.com")
    port = int(os.getenv("SMTP_PORT", "465"))
    username = (os.getenv("SMTP_USERNAME") or "").strip()
    password = (os.getenv("SMTP_PASSWORD") or "").replace(" ", "").strip()
    from_email = os.getenv("SMTP_FROM_EMAIL", username)
    from_name = os.getenv("SMTP_FROM_NAME", "KGSI HRM")

    use_ssl = os.getenv("SMTP_USE_SSL", "true").lower() == "true"
    use_starttls = (
        os.getenv("SMTP_STARTTLS", "false").lower() == "true"
    )

    if not username or not password or not from_email:
        raise RuntimeError(
            "SMTP is not configured. Check SMTP_USERNAME, "
            "SMTP_PASSWORD and SMTP_FROM_EMAIL in .env"
        )

    if use_ssl and use_starttls:
        raise RuntimeError(
            "Choose either SSL or STARTTLS, not both."
        )

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"{from_name} <{from_email}>"
    message["To"] = to_email
    message.set_content(body)

    context = ssl.create_default_context()

    if use_ssl:
        with smtplib.SMTP_SSL(
            host, port, context=context, timeout=20
        ) as server:
            server.login(username, password)
            server.send_message(message)

    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()

            if use_starttls:
                server.starttls(context=context)
                server.ehlo()

            server.login(username, password)
            server.send_message(message)
