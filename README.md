# AgriTask AI — Climate-Smart Agriculture Micro-Task Marketplace

AgriTask is a Django + DRF backend that powers a marketplace where **farmers** post agricultural data-collection micro-tasks (crop scouting, pest surveys, image capture, soil sampling) and **workers** complete them in the field. Submissions flow through **quality checks**, **AI inference**, and **agricultural advisory**, and approved work triggers **M-Pesa payouts**.

The whole platform is designed as a **15-app Django project** with a task lifecycle, escrow/payout ledger, notification fan-out, consented datasets with provenance, per-day analytics, and an immutable audit trail.

---

## Table of contents

1. [What each app does](#what-each-app-does)
2. [Core workflow](#core-workflow)
3. [Task lifecycle](#task-lifecycle)
4. [Tech stack](#tech-stack)
5. [Getting started](#getting-started)
6. [Environment variables](#environment-variables)
7. [API overview](#api-overview)
8. [Testing](#testing)
9. [Roles & permissions](#roles--permissions)
10. [Payments (M-Pesa)](#payments-m-pesa)
11. [Datasets, consent & anonymisation](#datasets-consent--anonymisation)
12. [Analytics & audit](#analytics--audit)
13. [Project structure](#project-structure)
14. [Roadmap](#roadmap)
15. [Contributing](#contributing)
16. [License](#license)

---

## What each app does

| Django app | Responsibility |
|---|---|
| `core` | Shared utilities, permissions, base models and common functionality |
| `accounts` | Authentication, registration, roles and user management |
| `farmers` | Farmer profiles, farms and farm ownership |
| `workers` | Agricultural gig workers, skills, ratings and availability |
| `agriculture` | Crops, varieties, locations, seasons and field observations |
| `tasks` | Creation, publication, discovery, assignment and management of microtasks |
| `submissions` | Uploading images, audio, GPS data and task responses |
| `quality` | Submission verification, duplicate detection, GPS validation and quality scoring |
| `ai_engine` | AI image analysis, disease detection, pest identification and audio analysis |
| `advisory` | Agricultural recommendations, crop health reports and risk assessments |
| `payments` | Worker wallets, task rewards, M-Pesa integration and transaction records |
| `notifications` | SMS, email, push notifications and task alerts |
| `datasets` | Validated datasets, consent, anonymisation and data exports |
| `analytics` | Platform statistics, task performance, worker activity and dashboards |
| `audit` | Records of important user and system activities |

---

## Core workflow
Farmer / Organisation → Creates an agricultural data-collection task

Task Marketplace → Workers discover and accept available tasks

Data Collection → Worker submits crop images, audio, GPS and observations

Quality Assurance → Image quality, GPS, duplicates and submission consistency

AI Engine → Analyses agricultural data, generates predictions with confidence

Agricultural Insights → Crop health insights and actionable recommendations

Worker Rewards → Approved tasks trigger worker rewards via the payment system


---

## Task lifecycle
DRAFT
│
▼
PUBLISHED
│
▼
AVAILABLE
│
▼
ASSIGNED
│
▼
IN_PROGRESS
│
▼
SUBMITTED
│
▼
UNDER_REVIEW
│
├──▶ REJECTED (can be re-published to AVAILABLE)
│
▼
APPROVED
│
▼
PAYMENT_PENDING
│
▼
PAID
│
▼
COMPLETED


All transitions are enforced in the model (`Task.transition_to` / `Task.assign`). Views call service functions (`apps.tasks.services`) which trigger payments and notifications in the right order.

---

## Tech stack

| Component | Technology |
|---|---|
| Backend | Django 5.x |
| API | Django REST Framework |
| Database | SQLite (dev) — PostgreSQL ready |
| Authentication | SimpleJWT (access + refresh) |
| API docs | drf-spectacular |
| Payments | Safaricom Daraja API (M-Pesa STK + B2C) — *stubbed by default* |
| AI/ML | PyTorch, OpenCV, scikit-learn (models optional; stub inference works) |
| Image storage | Local `media/` (S3-ready) |
| Background jobs | Synchronous by default; Celery/Redis ready |
| Testing | Django `manage.py test` |
| Deployment | WSGI / Gunicorn ready |

---

## Getting started

### Prerequisites

- Python **3.11+**
- Git

### Setup (Windows / macOS / Linux)

```bash
# 1. Clone
git clone https://github.com/eKidenge/agritask.git
cd agritask

# 2. Create & activate a virtualenv
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Apply migrations
python manage.py makemigrations
python manage.py migrate

# 5. Seed reference data (optional but recommended)
python manage.py shell -c "from apps.agriculture.crops import seed_staples; seed_staples()"

# 6. Create a superuser
python manage.py createsuperuser

# 7. Run
python manage.py runserver

API root: http://127.0.0.1:8000/api/v1/

Django admin: http://127.0.0.1:8000/admin/

OpenAPI schema: http://127.0.0.1:8000/api/schema/

Health check
python manage.py check
Expected: System check identified no issues (0 silenced).

Environment variables
AgriTask runs out of the box with zero configuration (SQLite + stub M-Pesa + stub AI + stub SMS). Override via a .env file or exported shell variables for anything real.

Copy .env.example to .env and fill in what you need:
# Django
DEBUG=True
SECRET_KEY=change-me-in-prod
ALLOWED_HOSTS=localhost,127.0.0.1

# Database (PostgreSQL example)
# DATABASE_URL=postgres://user:pass@localhost:5432/agritask

# M-Pesa (Safaricom Daraja)
MPESA_ENV=stub                      # stub | sandbox | production
MPESA_CONSUMER_KEY=
MPESA_CONSUMER_SECRET=
MPESA_SHORTCODE=174379
MPESA_PASSKEY=
MPESA_CALLBACK_URL=https://yourdomain/payments/mpesa/stk/callback/
MPESA_B2C_INITIATOR=
MPESA_B2C_SECURITY_CREDENTIAL=
MPESA_B2C_SHORTCODE=174379
MPESA_B2C_CALLBACK_URL=https://yourdomain/payments/mpesa/b2c/result/

# Payments
PAYOUT_MODE=wallet                   # wallet | mpesa
PLATFORM_FEE_PCT=0.10

# Notifications
SMS_ENV=stub                         # stub | africastalking
AT_USERNAME=
AT_API_KEY=
AT_SENDER_ID=

# Datasets
DATASET_HASH_SALT=change-me-in-prod

Important: if you leave MPESA_ENV=stub, no real money moves and escrow/payout settle immediately inside the app. Good for demos and tests.

API overview
Base URL: /api/v1/

Prefix	Purpose
/accounts/	Registration, OTP login, password login, profile, org profile
/farmers/	Farmer profile, farms
/workers/	Worker profile, skills, availability, ratings
/agriculture/	Crops, varieties, seasons, locations, observations
/tasks/	Categories, tasks, lifecycle endpoints, matching
/submissions/	Submit + review submissions
/quality/	Quality review runs
/ai_engine/	Inference jobs, model registry
/advisory/	Generate + list advisories
/payments/	Wallet, escrow, payouts, M-Pesa callbacks, ledger
/notifications/	Inbox, preferences, devices, digests
/datasets/	Datasets, versions, consent, exports
/analytics/	Trends, totals, dashboards, reports
/audit/	Audit log (admin only)
Key lifecycle endpoints:
POST /api/v1/tasks/                    create task (FARMER)
POST /api/v1/tasks/{id}/publish/       DRAFT → AVAILABLE
POST /api/v1/tasks/{id}/assign/        AVAILABLE → ASSIGNED {worker}
POST /api/v1/tasks/{id}/start/         ASSIGNED → IN_PROGRESS (worker)
POST /api/v1/tasks/{id}/submit/        IN_PROGRESS → UNDER_REVIEW (worker)
POST /api/v1/tasks/{id}/approve/       UNDER_REVIEW → APPROVED → PAYMENT_PENDING (owner)
POST /api/v1/tasks/{id}/reject/        UNDER_REVIEW → REJECTED {reason}
GET  /api/v1/tasks/{id}/candidates/    Ranked worker candidates

Authentication header:
Authorization: Bearer <ACCESS_TOKEN>
Testing
python manage.py test
Or per app:
python manage.py test apps.workers
python manage.py test apps.payments
python manage.py test apps.audit

Covered so far:

App	Test files
apps.payments	test_escrow_payout.py, test_ledger.py
apps.quality	full test suite
apps.ai_engine	full test suite
apps.advisory	full test suite
apps.audit	test_audit_logs.py
apps.datasets	test_anonymization.py, test_consent.py, test_data.py
apps.analytics	test_metrics.py, test_reports.py, test_services.py, test_aggregations.py, test_dashboards.py, test_api.py, test_models.py
Worker and task test files are stubbed and next on the roadmap.

Roles & permissions
Roles are stored in apps.accounts.models.Role (a TextChoices class) and mirrored in apps.core.constants.ROLES.

text
FARMER | WORKER | ORGANIZATION | FIELD_SUPERVISOR | ADMIN | ANALYST
A user has one primary role (User.role).

A user can also hold multiple roles via User.roles (JSON array). This supports, e.g., a worker who also farms.

User.has_role(*roles) checks both.

Profile records (FarmerProfile, WorkerProfile, OrganizationProfile) are auto-created by signal on signup.

Permissions live in:

apps/core/permissions.py — IsAdminRole, IsFarmerRole, IsWorkerRole, IsOrganizationRole, IsFieldSupervisorRole, IsAnalystRole, IsOwnerOrAdmin, ReadOnlyOrAdmin

apps/accounts/permissions.py — short aliases (IsWorker, IsFarmer, …) plus composites (IsWorkerOrSupervisor, IsFarmerOrOrganization)

Payments (M-Pesa)
apps.payments implements a double-entry ledger with:

Wallets (cached balance; ledger is source of truth)

Escrow (farmer funds a task)

Payouts (worker is paid on approval)

Fee split (PLATFORM_FEE_PCT, default 10%)

M-Pesa callbacks (STK Push, B2C Result, B2C Timeout) with idempotency + signature/IP checks

Reconciliation runs (ReconciliationRun — verified daily)

By default MPESA_ENV=stub and PAYOUT_MODE=wallet. No real money. To go live, set the MPESA_* env vars to your Daraja credentials and set MPESA_ENV=production + PAYOUT_MODE=mpesa.

Datasets, consent & anonymisation
apps.datasets handles data governance:

Consent — ConsentRecord per (user, purpose, version). Purposes: ML_TRAINING, RESEARCH, PUBLIC_RELEASE, ANALYTICS.

Datasets — Dataset with access_tier (INTERNAL / PARTNER / PUBLIC) and anonymization_level.

Versions — DatasetVersion with a provenance DAG (ProvenanceNode) and a canonical dag_hash.

Exports — ExportJob materialises CSV / JSONL / Parquet. Every export passes through anonymization.apply_rows and is SHA-256 verified on download.

Anonymisation levels (in apps.datasets.anonymization):


NONE  →  PSEUDONYMIZE  →  STRIP_PII  →  FULL
Access tiers enforce minimum levels (PUBLIC requires at least STRIP_PII, PARTNER requires at least PSEUDONYMIZE).

Analytics & audit
Analytics (apps.analytics) aggregates into DailyMetric rows keyed by (metric_key, date, dimension). Use:


python manage.py shell -c "from apps.analytics import services; services.backfill_from_history(max_days=90)"
to seed. Read via /api/v1/analytics/trend/, /totals/, /dashboards/admin/, /reports/.

Audit (apps.audit) writes an immutable, tamper-evident AuditLog with chained SHA-256 checksums:


checksum[n] = sha256(prev_checksum[n] || canonical(row[n]))
Verification:


python manage.py shell -c "from apps.audit.services import verify_chain; print(verify_chain())"
Every model write is logged via Django signals; sensitive reads (payments ledger, consent, dataset export downloads) additionally write a SensitiveRead companion row.

Project structure

agritask/
├── manage.py
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── pytest.ini
├── Makefile
├── agritask/             # project settings, urls, api_urls, wsgi/asgi
├── apps/
│   ├── core/
│   ├── accounts/
│   ├── farmers/
│   ├── workers/
│   ├── agriculture/
│   ├── tasks/
│   ├── submissions/
│   ├── quality/
│   ├── ai_engine/
│   ├── advisory/
│   ├── payments/
│   ├── notifications/
│   ├── datasets/
│   ├── analytics/
│   └── audit/
├── templates/
├── static/
├── media/
├── ml_models/
├── scripts/
└── docs/
Roadmap
☑ 15-app backend, all migrated
☑ Task lifecycle with strict state machine
☑ Worker matching (apps.tasks.matching)
☑ Submissions + quality checks
☑ AI inference stubs + model registry
☑ Advisory + weather stubs
☑ Payments: wallet, escrow, payout, M-Pesa callbacks, double-entry ledger
☑ Notifications: templates, prefs, quiet hours, digests
☑ Datasets: consent, provenance, anonymisation, exports
☑ Analytics: daily rollups, dashboards, reports
☑ Audit: chained immutable log
☑ Dual roles (User.roles array)
☑ CropVariety, WorkerRating, OrganizationProfile, OTPCode
□ PostgreSQL switch (settings + psycopg2-binary)
□ Celery + Redis (background jobs)
□ PostGIS (geospatial queries)
□ S3 storage (media files)
□ Real ML model loading (disease/pest/audio)
□ Mobile client
Contributing
Fork the repo

Create a feature branch: git checkout -b feat/your-feature

Commit your changes: git commit -am 'feat: add your feature'

Push: git push origin feat/your-feature

Open a pull request

Please run python manage.py test before submitting a PR.

License
See LICENSE at the repo root.

Acknowledgements
Safaricom Daraja API for M-Pesa

Africa's Talking for SMS

PyTorch / OpenCV / scikit-learn for the ML pipeline

All contributors and field partners testing the platform


---

Save it as `README.md` at the root of `eKidenge/agritask`. It's self-contained, describes every app you have, gives getting-started instructions that work on Windows (your environment), references `.env.example`, and lists the exact roadmap items you flagged as deferred (Postgres, Celery, PostGIS, S3, real ML models).

Commit message suggestion:
docs: add complete project README