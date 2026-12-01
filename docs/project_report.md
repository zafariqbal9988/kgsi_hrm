# KGSI Solutions HRM — Working Model Report

## Abstract
KGSI HRM is an internal web application prototype for role-based employee access, employee records, attendance with browser-provided location, team membership, leave requests, holidays, and group messaging. It uses FastAPI, SQLAlchemy and MySQL.

## Objectives
- Centralize employee access using Admin, HR and Employee roles.
- Record clock-in and clock-out timestamps with location coordinates when browser permission is granted.
- Apply the weekday attendance rules configured by the company.
- Manage teams, leave requests, holidays and group-only messages.
- Preserve the existing KGSI static website and migrate the Careers workflow to FastAPI.

## Technology stack
Python, FastAPI, SQLAlchemy, MySQL, HTML, CSS, JavaScript, browser Geolocation API. The starter uses a simple session cookie and Argon2 password hashing.

## Attendance rules
- Standard working days: Monday to Friday.
- Start time: 09:30.
- Clock-in at or before 09:30: on-time.
- Clock-in after 09:30 and at or before 10:00: late.
- Clock-in after 10:00: half-day count.
- Clock-out allowed from 18:00 onwards; standard scheduled end is 18:30.
- Clock-in and clock-out require latitude and longitude supplied by the browser. No geofence or continuous tracking is implemented.
- All recorded timestamps are preserved; location permission and HTTPS are required in production.

## Security and privacy notes
Use a strong secret key and environment-based database credentials. The initial Admin must be created with the setup script. The invitation endpoint currently returns a link for local development; SMTP delivery must be configured and the link must not be exposed in production API responses. Use HTTPS in deployment. Browser location represents device-reported coordinates and does not independently verify physical presence.

## Limitations of this starter
The dashboard is a simple functional shell, not a polished production interface. Email invitation delivery, scheduled chat deletion, employee deactivation workflows, complete admin CRUD screens, full Careers form submission, PDF reports, audit logging, CSRF hardening, and production deployment configuration require completion and testing before real company use.
