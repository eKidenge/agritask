# AgriTask Architecture

## Overview

AgriTask is a **Django 5 monolith** organized into 15 apps. Each app owns one
bounded context and exposes its own `models.py`, `services.py`, `views.py`,
`urls.py`, `serializers.py`, `admin.py`, and `tests/`. Cross-app writes go
through the target app's `services.py` — never directly through another app's
models.

+--------------------------------------------------------------+
| API clients |
| (web, mobile, partner integrations) |
+-------------------------------+------------------------------+
| HTTPS / JWT
v
+--------------------------------------------------------------+
| Django + DRF layer |
| /api/v1/accounts /farmers /workers /agriculture ... |
| JWT auth | role permissions | drf-spectacular schema |
+-------------------------------+------------------------------+
|
+-----------------------+-----------------------+
| | |
v v v
+-----------+ +-----------+ +-----------+
| Domain | | Domain | | Domain |
| apps | | apps | | apps |
| farmers | | workers | | tasks |
| crops | | quality | | payments |
| advisory | | ai_engine | | notifs |
+-----------+ +-----------+ +-----------+
| | |
+-----------+-----------+-----------+-----------+
| |
v v
+---------------+ +---------------+
| PostgreSQL | | media / S3 |
| (SQLite dev) | | (local dev) |
+---------------+ +---------------+

## App inventory

| App | Depends on | Owns |
|---|---|---|
| `core` | — | BaseModel, shared permissions, pagination, exceptions |
| `accounts` | `core` | `User`, `Role`, `UserSession`, `OTPCode`, `OrganizationProfile` |
| `farmers` | `accounts`, `agriculture` | `FarmerProfile`, `Farm` |
| `workers` | `accounts` | `WorkerProfile`, `WorkerSkill`, `WorkerRating`, `WorkerAvailability` |
| `agriculture` | `core` | `Crop`, `CropVariety`, `Location`, `Season`, `Observation` |
| `tasks` | `accounts`, `workers`, `agriculture`, `farmers` | `Task`, `TaskCategory`, `TaskRequirement`, `TaskAssignment` |
| `submissions` | `tasks`, `workers` | `Submission`, `SubmissionFile`, `SubmissionMetadata` |
| `quality` | `submissions` | `QualityReview`, `QualityCheck`, `QualityScore` |
| `ai_engine` | `submissions` | `MLModel`, `ModelVersion`, `InferenceJob`, `InferenceResult` |
| `advisory` | `submissions`, `ai_engine`, `agriculture` | `Advisory`, `AdvisoryFeedback`, `WeatherSnapshot`, `WeatherAlert` |
| `payments` | `tasks`, `accounts` | `Wallet`, `Payment`, `Payout`, `MpesaCallback`, `LedgerAccount`, `LedgerEntry`, `LedgerLine`, `ReconciliationRun` |
| `notifications` | `accounts` | `Notification`, `NotificationTemplate`, `NotificationPreference`, `QuietHours`, `DeviceToken`, `DigestPreference`, `DigestRun` |
| `datasets` | `submissions`, `accounts` | `ConsentRecord`, `Dataset`, `DatasetVersion`, `ProvenanceNode`, `ExportJob`, `DatasetAccessLog` |
| `analytics` | everything (read-only) | `DailyMetric`, `EntitySnapshot`, `AnalyticsEvent`, `ReportDefinition`, `ReportRun` |
| `audit` | everything (signals) | `AuditLog`, `SensitiveRead`, `AuditedModel` |

## Dependency direction
core
|
v
accounts --> farmers --> agriculture
| |
v v
workers --> tasks --> submissions --> quality --> ai_engine --> advisory
| |
v v
payments <----------- (approval triggers payout)
|
v
notifications
|
v
datasets --> analytics --> audit


No app depends on a downstream app's models. If it needs to notify about a
write, it imports `apps.notifications.services`, not `apps.notifications.models`.

## Request lifecycle
Client ──► Middleware (audit context, CORS, auth)
──► DRF view (permissions, serializers)
──► services.py (transaction boundary)
──► models (save → audit signal fires)
──► post-save hooks (notifications, payments) via services
──► Response (serialized)


Transaction boundaries are always in `services.py`, never in views.

## Authentication

- **JWT** (SimpleJWT): access + refresh tokens.
- Header: `Authorization: Bearer <access>`.
- Access TTL: 60 minutes; Refresh TTL: 7 days.
- `UserSession` optionally tracks token `jti` for revocation.

## Async & background

- **Default**: synchronous. Payout trigger, notification fan-out, AI
  inference, and daily reconciliation all run inline.
- **Ready for Celery**: each `tasks.py` in each app contains function
  stubs that can be wrapped in `@shared_task` without signature changes.

## Storage

- **Dev**: `MEDIA_ROOT = BASE_DIR / 'media'` (local).
- **Prod**: S3-compatible (`DEFAULT_FILE_STORAGE` swap).
- Submission files, worker photos, crop images, ML model artefacts — all
  under `media/` in dev.

## Security considerations

- Role checks in every mutating endpoint (`apps.core.permissions`).
- Audit log: append-only, chained SHA-256 checksums (tamper-evident).
- PII is only exposed via `/me/`; dataset exports require consent + policy level.
- Rate limits, IP allow-listing, and CORS are configured in `settings.py`.