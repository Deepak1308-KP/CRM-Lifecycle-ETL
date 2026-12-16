# Furnishka CRM Lifecycle Management Platform

The platform presents the existing CRM lifecycle ETL warehouse through a role-aware web interface. The Python ETL remains the source of lifecycle scores, routes, team assignments, rejects, and MySQL snapshots. Django provides authenticated APIs over those records; React/Vite presents the resulting dashboard and work views.

## 🔐 Evaluation Login Credentials

The following credentials can be used by the evaluator to access the CRM application.

| Field | Login Details |
|---|---|
| **Login URL** | `http://127.0.0.1:5173` |
| **Role** | Administrator |
| **Email** | `deepakkp988@gmail.com` |
| **Password** | `admin@123` |

**Important:** Start the Django backend and React frontend before attempting to log in. These are local development credentials and will work only in the configured environment. Keep this repository private while the credentials are present. Change the password after evaluation.

## Architecture

- **Frontend:** React, Vite, React Router, Recharts, Lucide React, plain CSS (`frontend/`).
- **Backend:** Django 5.2, Django REST Framework, Simple JWT (`backend/`).
- **Warehouse:** Existing MySQL 8 database and ETL-owned schema, accessed with PyMySQL.
- **ETL:** Existing Pandas/SQLAlchemy pipeline (`src/`); no parallel ETL implementation is used by the API trigger.
- **Analytics:** Existing MySQL queries in `sql/analytics.sql`; API substitutes the latest successful run's date and rule/scoring versions before running those queries.

The backend adds Django authentication tables and the role/team tables. It does not own or recreate CRM warehouse tables. Team User data restrictions are enforced by API SQL scope from the authenticated account's database team assignment.

## Setup

Use Python 3.11+, Node.js/npm, and the existing MySQL 8 warehouse. Create local environment files from the examples; keep both local `.env` files private and do not commit them.

### ETL environment

```powershell
cd D:\crm-lifecycle-etl-assignment
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure the existing MySQL credentials in the root `.env`. Run the existing ETL when needed:

```powershell
python -m src.main --as-of-date 2026-11-16
```

### Django API

```powershell
cd D:\crm-lifecycle-etl-assignment\backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set a private `DJANGO_SECRET_KEY` in `backend\.env`. Django loads the root ETL `.env` for the existing MySQL connection and the backend `.env` for its signing key.

Apply additive Django migrations and provision the first Admin interactively:

```powershell
python manage.py check
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

The migrations seed the lifecycle teams and add Django-owned authentication tables. They do not reset or drop the warehouse. `createsuperuser` asks for the Admin email/password.

### React frontend

In a second terminal:

```powershell
cd D:\crm-lifecycle-etl-assignment\frontend
npm install
npm run dev
```

Vite proxies `/api` requests to Django on `127.0.0.1:8000`. Production deployment needs HTTPS and an equivalent same-origin API proxy.

## Features

- Admin dashboard metrics and Recharts lifecycle/team views from the latest successful snapshot.
- Searchable and paginated canonical leads, plus lead detail and related activity, opportunity, order and ticket records.
- Actionable queue views with server-enforced team scope and priority ordering.
- ETL run history, row-count details, sanitized local pipeline logs, and Admin-only trigger for the existing ETL pipeline. A MySQL advisory lock blocks overlapping CLI or API invocations.
- Reject/quarantine browser with source/reason filters.
- Lifecycle and the five assignment analytics queries from `sql/analytics.sql`.
- JWT login, token refresh/logout, and Admin user/team assignment.
- Authorized CRM search backed by MySQL.
- Persisted notifications with read/unread functionality.
- Account settings and role/team-aware greetings based on local time.

Lead source fields are read-only in this interface: the ETL owns and refreshes them from source exports, and no approved lead override/audit model exists. Use the upstream CRM to change lead data.

## Tests and Checks

From the project root, with the ETL environment active:

```powershell
python -m pytest -q
```

From `backend/`, with the Django environment active and a MySQL user permitted to create/drop the test database:

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test -v 2
```

From `frontend/`:

```powershell
npm run lint
npm run build
```

## Business Rules and Operational Notes

Lifecycle and scoring assumptions are documented in [`docs/lifecycle_design.md`](docs/lifecycle_design.md) and [`docs/decisions.md`](docs/decisions.md). Production scheduling and failure recovery are in [`docs/production_runbook.md`](docs/production_runbook.md). SQL outputs and the original selected snapshot results are recorded in [`sql/analytics_results.md`](sql/analytics_results.md).

Analytics APIs use the latest successful MySQL ETL run and its date/version keys. Data pages show empty or error states if a snapshot is unavailable. The dashboard's recent activity is derived from actual ETL run history; there is not a separate CRM user-activity event log.

Never place `.env` files, database credentials, JWT secrets, or raw source CSV exports in a public repository. The existing root `.gitignore` excludes local `.env` files and raw source CSVs.