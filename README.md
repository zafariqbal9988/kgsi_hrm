# KGSI HRM FastAPI Starter

## 1. Prerequisites
- Python 3.11 or newer recommended
- MySQL 8.x

## 2. Create the database and a restricted MySQL user
Run in MySQL as a database administrator (replace the password):

```sql
CREATE DATABASE kgsi_hrm CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'kgsi_hrm_user'@'localhost' IDENTIFIED BY 'REPLACE_WITH_A_STRONG_PASSWORD';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON kgsi_hrm.* TO 'kgsi_hrm_user'@'localhost';
FLUSH PRIVILEGES;
```

## 3. Configure environment
Copy `.env.example` to `.env`. Set `DATABASE_URL` with the new restricted user and set a long random `APP_SECRET_KEY`. Do not commit `.env`.

## 4. Install and run (Windows PowerShell)
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m scripts.create_first_admin
uvicorn app.main:app --reload
```
If running the setup script complains about module paths, run `python -m scripts.create_first_admin` from this project's root folder.

Open HRM at `http://127.0.0.1:8000/`, login at `/login`, API docs at `/docs`, and health check at `/health`.

## 5. Important before production
- Configure HTTPS and `COOKIE_HTTPS_ONLY=true`.
- Configure SMTP and change invitations to email-only delivery.
- Add CSRF protection, rate limiting, audit logging, migrations (Alembic), scheduled deletion of expired chat rows, and automated tests.
- Do not use the development invitation URL response in production.
- The root redirects to HRM login. The careers page and submission backend remain for recruitment.

## 6. Added in this version (NexoraHR features merged in)
- **Job applications (Admin and HR):** `/applications` lists everyone who applied on the careers page, with resume download, notes, and a decision: *Call for interview* (optional date/time) or *No interview*. API: `GET /api/applications`, `/summary`, `/{id}/resume`, `POST /{id}/decision`.
- **Posts:** Admin/HR post announcements on the dashboard, everyone reads them (`/api/posts`).
- **Team chat page** `/chat`: visible to Admin, HR and that team's members; messages are deleted after 72 hours (cleanup runs every 30 minutes).
- **Leave management** `/leaves`, **Holidays** `/holidays` (employees see upcoming only; Admin/HR can add and remove).
- **Employee attendance:** last 30 days; after the 10th, last month leaves the employee's list. Admin/HR keep all records.
- Shared sidebar for new pages and the dashboard (`static/js/shell.js`), employees don't see staff-only links.

### If your MySQL database already exists
New tables (`posts`) are created automatically, but existing tables are not altered. Run once:
```sql
ALTER TABLE job_applications
  ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'new',
  ADD COLUMN admin_notes VARCHAR(1000) NULL,
  ADD COLUMN interview_at DATETIME NULL,
  ADD COLUMN reviewed_by_user_id INT NULL,
  ADD COLUMN reviewed_at DATETIME NULL,
  ADD INDEX ix_job_applications_status (status);
```


For a local SQLite demo, copy .env.example to .env and skip MySQL setup. Existing database.sql is retained for MySQL. Original .env and dev.db are excluded; create a new admin.
