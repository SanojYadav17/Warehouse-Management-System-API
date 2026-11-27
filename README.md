# BayGrid WMS — API (`wms-api`)

Django REST Framework backend for the 5×5 Warehouse Management System.

- API Repository: https://github.com/SanojYadav17/Warehouse-Management-System-API
- UI Repository: https://github.com/SanojYadav17/Warehouse-Management-System-UI
- Primary Documentation: See `README.md`, `DESIGN.md`, and `AI_USAGE.md` in the UI repository root.

## Supported Runtime

- Python 3.12+ (verified on Python 3.14.6)
- Django 6.0 / Django REST Framework 3.18

## Local Setup

```bash
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

Set demo account environment variables (or copy `.env.example` for local reference) before seeding:

```bash
export EVAL_ADMIN_USERNAME=demo_admin
export EVAL_ADMIN_PASSWORD='<choose-local-password>'
export EVAL_AUDITOR_USERNAME=demo_auditor
export EVAL_AUDITOR_PASSWORD='<choose-local-password>'
export EVAL_TECHNICIAN_USERNAME=demo_technician
export EVAL_TECHNICIAN_PASSWORD='<choose-local-password>'
```

Run migrations, seed idempotent demo data, and start the API server:

```bash
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```

## Environment Variables

| Variable | Purpose | Default |
| --- | --- | --- |
| `SQLITE_PATH` | SQLite file path for local evaluation | `db.sqlite3` |
| `DATABASE_URL` | Optional PostgreSQL URL for hosted deployment | unset |
| `DJANGO_SECRET_KEY` | Django cryptographic secret key | dev fallback |
| `DJANGO_DEBUG` | Enable debug mode (`true`/`false`) | `true` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated allowed hosts | `127.0.0.1,localhost` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated allowed frontend origins | `http://127.0.0.1:5173,http://localhost:5173` |
| `EVAL_ADMIN_USERNAME` / `EVAL_ADMIN_PASSWORD` | Demo admin account credentials | `demo_admin` / required on initial seed |
| `EVAL_AUDITOR_USERNAME` / `EVAL_AUDITOR_PASSWORD` | Demo auditor account credentials | `demo_auditor` / required on initial seed |
| `EVAL_TECHNICIAN_USERNAME` / `EVAL_TECHNICIAN_PASSWORD` | Demo technician account credentials | `demo_technician` / required on initial seed |

## Local vs. Hosted Operation

- **Database**: Local evaluation uses SQLite via `SQLITE_PATH`. Hosted deployments should set `DATABASE_URL` to a persistent managed relational database (e.g., PostgreSQL) so data is not stored on an ephemeral container filesystem.
- **Readiness**: `GET /health/` verifies database connectivity without authentication and returns `200 {"status": "ok"}`.
- **Evaluation config**: `evaluation.json` defines `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `setup_commands` (`python manage.py seed_demo`), and `ready_path` (`/health/`).

## Tests

```bash
python manage.py test warehouse --verbosity 2
```
