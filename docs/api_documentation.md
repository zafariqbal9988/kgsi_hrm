# API quick reference

Base URL for local development: `http://127.0.0.1:8000`
Interactive docs: `/docs`

- `POST /api/auth/login` — email/password login; sets session cookie.
- `POST /api/auth/logout` — clear session.
- `GET /api/auth/me` — current account.
- `POST /api/auth/employees/invite` — Admin/HR creates employee invitation (development response includes URL).
- `POST /api/auth/activate?token=...&password=...` — activate invite.
- `GET /api/employees` — Admin/HR employee list.
- `POST /api/attendance/clock-in` — JSON `{ "latitude": 17.5, "longitude": 78.4 }`.
- `POST /api/attendance/clock-out` — same coordinate body; available from 18:00 onward.
- `GET /api/attendance/me` — current employee's recent attendance.
- `GET /api/attendance` — Admin/HR attendance list with location coordinates.
- `POST /api/teams` — Admin/HR creates a team and assigns employee database IDs.
- `GET /api/teams` — Admin sees all teams; employees see assigned teams; HR receives metadata only.
- `POST /api/teams/{team_id}/chat` and `GET /api/teams/{team_id}/chat` — assigned team members only; HR blocked; messages filtered by 72-hour expiry.
- `POST /api/leaves` — employee submits leave request.
- `GET /api/leaves` — own requests for employees, all requests for Admin/HR.
- `POST /api/leaves/{leave_id}/decision?decision=approved` — Admin/HR decision.
- `GET /api/holidays` — upcoming holidays.
- `POST /api/holidays?name=...&holiday_date=YYYY-MM-DD` — Admin/HR creates a holiday.
- `GET /api/dashboard/summary` — Admin/HR counts.

This document describes the starter routes as implemented. Review and test all endpoints before production use.
