# CRM API setup

This Django REST API provides email/password login, JWT refresh/logout, profile settings, persisted notifications, Admin user and team management, and read-only access to the existing ETL warehouse. It adds Django-owned account, preference, and notification tables; CRM warehouse tables remain unmanaged and are queried read-only. The Admin ETL trigger invokes the existing `src.pipeline` module and holds its MySQL advisory lock for the duration of the run.

## Requirements

- Python 3.11 or newer
- MySQL 8.0.20 or newer (the current database is MySQL 8.0.46)
- The CRM ETL MySQL database and tables already created by the ETL project
- Node.js/npm for the separate Vite frontend

Django is pinned to 5.2.20 because Django 6.1 requires MySQL 8.4, newer than the existing MySQL server.

## Install on Windows PowerShell

```powershell
cd D:\crm-lifecycle-etl-assignment\backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Keep the shared MySQL host, port, username, password and database in the project root `.env` so Django and ETL use the same warehouse. The backend `.env` MySQL entries are fallback values when a root `.env` is absent. Set `DJANGO_SECRET_KEY` in `backend\.env` to a private random value. For example, generate a value locally with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Do not commit `.env`. `.env.example` contains placeholders only. Process environment values take precedence over both files; otherwise the root `.env` supplies shared database settings and `backend\.env` supplies the Django secret.

The target database must already exist. Create it using the organization's approved MySQL process before applying Django migrations. The configured user needs privileges to create and update Django-owned tables in that database.

## Migrate and create the first Admin

```powershell
python manage.py check
python manage.py migrate
python manage.py createsuperuser
```

The migration seeds the nine lifecycle teams. `createsuperuser` prompts for email and password; Django stores a salted password hash. The custom user manager assigns the `admin` CRM role and no team. Do not create users by directly editing SQL.

## Run services

In the backend terminal:

```powershell
python manage.py runserver 127.0.0.1:8000
```

In another terminal:

```powershell
cd D:\crm-lifecycle-etl-assignment\frontend
npm install
npm run dev
```

Vite proxies `/api` to Django on `127.0.0.1:8000`. Production hosting must provide an equivalent same-origin reverse proxy or configure secure CORS and API base URLs before deployment.

## API endpoints

- `POST /api/auth/token/` — email/password login; returns access and refresh JWTs.
- `POST /api/auth/token/refresh/` — rotates a refresh token and returns a new access/refresh pair.
- `GET /api/auth/me/` — authenticated profile, authoritative role and team.
- `GET/PATCH /api/auth/settings/` — current user's display name, theme and notification preferences. Role/team fields are rejected.
- `POST /api/auth/change-password/` — password update requiring the current password and Django password validation.
- `POST /api/auth/logout/` — blacklist the authenticated user's refresh token.
- `GET /api/search/?q={term}` — lead search using the same canonical lead and team scope as the leads API.
- `GET /api/notifications/` — current user's notifications and unread count; `POST /api/notifications/{id}/read/` and `/api/notifications/read-all/` update only that user's records.
- `GET /api/dashboard/` — Admin-only metrics and most recent recorded pipeline activity.
- `GET /api/leads/`, `/api/leads/{lead_id}/`, and `GET /api/queues/` — authenticated, paginated views. Team User scope is derived from the database user record; client-supplied team filters are ignored for Team Users. Suppressed leads are excluded from Team User results.
- `GET /api/lifecycle/`, `/api/etl-runs/`, `/api/etl-runs/{run_id}/`, `/api/etl-runs/logs/`, `/api/data-quality/`, `/api/analytics/summary/` — Admin role only.
- `POST /api/etl-runs/trigger/` — Admin-only synchronous execution of the existing ETL pipeline. MySQL `GET_LOCK` prevents overlapping API or CLI runs.
- `/api/users/` — Admin-only user creation and role/team assignment.
- `GET /api/teams/` — Admin-only team list.

Lead source fields are intentionally read-only in this UI. They are loaded from upstream extracts and overwritten by the ETL on each run; no separate lead-override/audit model or approved edit policy exists. Use the source CRM for updates.

JWT access tokens expire after 15 minutes and refresh tokens after 8 hours. The browser keeps tokens in session storage and refreshes once after an expired access token. The server reloads the user role and team from MySQL on each authenticated request; JWT claims and request parameters cannot grant another team's access.

Notifications are materialized from completed records in the existing `etl_runs` warehouse table. The migration records a rollout watermark so historical ETL runs do not appear as new unread alerts. Admin users receive global run and data-quality events. Team queue-change events are delivered to Admin users and users assigned to the affected team, and recipient preferences are respected. The first successful run establishes the comparison baseline; a queue notification requires a later successful run with a changed actionable count. No synthetic notifications are generated.

## Tests

```powershell
python manage.py test -v 2
```

Django tests use a temporary MySQL test database named from the configured database (for this project, `test_crm_lifecycle`). The MySQL user must be able to create and drop that test database. No SQLite fallback is configured.

## Security and scope

Set `DJANGO_DEBUG=false` outside local development, provide a strong secret key, and restrict `DJANGO_ALLOWED_HOSTS`. Terminate TLS at the application proxy. Provision Admin accounts through `createsuperuser` or an existing Admin; no initial credentials are included. The CRM endpoints are read-only and do not change ETL or raw CSV data.
