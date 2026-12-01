import getpass
from sqlalchemy import select
from app.database import Base, engine, SessionLocal
from app.models import User, Employee
from app.security import hash_password

Base.metadata.create_all(bind=engine)
db=SessionLocal()
try:
    if db.scalar(select(User).where(User.role=='admin')):
        raise SystemExit('An Admin account already exists. Refusing to create another.')
    email=input('Admin email: ').strip().lower()
    name=input('Admin full name: ').strip()
    emp_id=input('Admin employee ID (e.g. KGSI-001): ').strip()
    password=getpass.getpass('Password (minimum 10 characters): ')
    confirm=getpass.getpass('Confirm password: ')
    if password != confirm: raise SystemExit('Passwords do not match')
    if len(password)<10: raise SystemExit('Password must be at least 10 characters')
    if not email or not name or not emp_id:
        raise SystemExit("Email, name and employee ID are required")
    if db.scalar(select(User).where(User.email==email)): raise SystemExit('Email already exists')
    user=User(email=email,password_hash=hash_password(password),role='admin',is_active=True)
    db.add(user); db.flush()
    db.add(Employee(user_id=user.id,emp_id=emp_id,full_name=name,email=email,designation='Administrator',is_active=True))
    db.commit(); print('Initial Admin created. Keep credentials private.')
finally: db.close()
