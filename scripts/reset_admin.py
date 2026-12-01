import getpass
from sqlalchemy import select
from app.database import Base, engine, SessionLocal
from app.models import User, Employee
from app.security import hash_password

Base.metadata.create_all(bind=engine)

db = SessionLocal()

try:
    user = db.scalar(
        select(User).where(User.role == "admin")
    )

    if not user:
        print("No existing admin found. Run the original create admin script.")
        raise SystemExit(1)

    print("Existing admin found. Updating credentials.")

    email = input("New admin email: ").strip().lower()
    name = input("New admin full name: ").strip()
    emp_id = input("New employee ID: ").strip()

    password = getpass.getpass("New password (minimum 10 characters): ")
    confirm = getpass.getpass("Confirm password: ")

    if password != confirm:
        raise SystemExit("Passwords do not match.")

    if len(password) < 10:
        raise SystemExit("Password must be at least 10 characters.")

    if not email or not name or not emp_id:
        raise SystemExit("All fields are required.")

    existing = db.scalar(
        select(User).where(User.email == email, User.id != user.id)
    )

    if existing:
        raise SystemExit("This email already belongs to another user.")

    user.email = email
    user.password_hash = hash_password(password)
    user.role = "admin"
    user.is_active = True

    employee = db.scalar(
        select(Employee).where(Employee.user_id == user.id)
    )

    if employee:
        employee.email = email
        employee.full_name = name
        employee.emp_id = emp_id
        employee.designation = "Administrator"
        employee.is_active = True

    db.commit()

    print("Admin credentials successfully updated.")

except Exception:
    db.rollback()
    raise

finally:
    db.close()