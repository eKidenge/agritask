
---

## 3. `docs/database_schema.md`

```markdown
# Database Schema

All primary keys are `UUIDField` unless noted. Every model inherits from
`apps.core.models.BaseModel` (id, created_at, updated_at) unless noted.
Table names are explicit (`db_table`).

## Conventions

- **UUID PKs** — safe to expose; no enumeration.
- **`created_at` / `updated_at`** — auto on every model.
- **Soft delete** — optional (`SoftDeleteModel`), used by a few domain models.
- **Indexes** — declared in `Meta.indexes`; every foreign key is indexed.
- **Constraints** — unique + check constraints declared in `Meta.constraints`.

## accounts

**`accounts_user`**
| Column | Type | Notes |
|---|---|---|
| id | UUID PK | |
| phone | varchar(15) unique | login identifier |
| email | varchar(254) null | |
| full_name | varchar(150) | |
| role | varchar(20) | FARMER/WORKER/ORGANIZATION/FIELD_SUPERVISOR/ADMIN/ANALYST |
| roles | JSON | array; includes `role` |
| is_active | boolean | |
| is_staff | boolean | |
| is_phone_verified | boolean | |
| password | varchar | PBKDF2 hash |
| date_joined | timestamptz | |
| last_login | timestamptz | |
| last_login_ip | inet | |
| updated_at | timestamptz | |

**`accounts_user_session`**
| Column | Type | Notes |
|---|---|---|
| id | UUID PK | |
| user_id | UUID FK → accounts_user | |
| refresh_token_jti | varchar(255) unique | revocation handle |
| device_info | varchar(255) | |
| ip_address | inet | |
| is_active | boolean | |
| created_at | timestamptz | |
| revoked_at | timestamptz null | |

**`accounts_otp`**
| Column | Type | Notes |
|---|---|---|
| id | UUID PK | |
| user_id | UUID FK | |
| purpose | varchar(20) | LOGIN/VERIFY_PHONE/RESET_PASSWORD |
| code_hash | varchar(128) | SHA-256 |
| attempts | smallint | |
| max_attempts | smallint | default 5 |
| consumed_at | timestamptz | |
| expires_at | timestamptz | |
| created_at | timestamptz | |

**`accounts_organization_profile`**
| Column | Type | Notes |
|---|---|---|
| id | UUID PK | |
| user_id | UUID FK | one-to-one |
| legal_name | varchar(200) | |
| org_type | varchar(20) | COOP/NGO/AGRI/GOV/RESEARCH/OTHER |
| registration_number | varchar(80) | |
| kra_pin | varchar(40) | |
| county, sub_county | varchar(60) | |
| contact_person_name | varchar(120) | |
| contact_person_phone | varchar(20) | |
| is_verified | boolean | |
| verified_at | timestamptz | |

## workers

**`workers_worker_profile`** — one per WORKER user
- location fields (`county`, `ward`, `latitude`, `longitude`)
- `verification_status` (unverified/pending/verified/rejected)
- `is_available`, `max_concurrent_tasks`
- denormalized: `rating_avg`, `rating_count`, `tasks_completed`, `tasks_rejected`, `total_earned_kes`

**`workers_worker_skill`** — unique on `(worker, category)`
- `category` (TextChoices: CROP_SCOUTING, IMAGE_CAPTURE, …), `proficiency`

**`workers_worker_rating`** — unique on `(worker, rater, task_id)`
- `score` (1–5), `comment`, loose `task_id` UUID

**`workers_worker_availability`** — weekly slots
- `day_of_week` (0–6), `start_time`, `end_time`, `is_active`

## agriculture

**`agri_crop`** — `slug` unique, `category`, `common_varieties` JSON
**`agri_crop_variety`** — unique on `(crop, slug)`
**`agri_location`** — unique on `(county, sub_county, ward)`
**`agri_season`** — unique on `(name, starts_on)`; `kind` LR/SR/DRY/IRR
**`agri_observation`** — `observation_type`, `severity`, refs crop/season/location/farm

## tasks

**`tasks_task_category`** — `name` and `slug` unique

**`tasks_task`**
- `title`, `description`, `category_id` FK
- `created_by_id` FK → accounts_user
- location: `latitude`, `longitude`, `county`, `ward`, `village`, `geofence_radius_m`
- economics: `reward_kes`, `estimated_minutes`, `priority`
- scheduling: `available_from`, `due_at`
- lifecycle: `status` + timestamp columns per stage (`published_at`, `started_at`, `submitted_at`, `reviewed_at`, `approved_at`, `paid_at`, `completed_at`)
- assignment: `assigned_to_id` FK → worker_profile, `assigned_at`
- rejection: `rejection_reason`

**`tasks_task_requirement`** — unique on `(task, requirement_type, value)`
`requirement_type ∈ {skill, min_rating, county, max_distance_km, language}`

**`tasks_task_assignment`** — history log (task, worker, assigned_by, assigned_at, unassigned_at)

## submissions

**`submissions_submission`** — one per task attempt, `worker_id` FK, `submitted_at`
**`submissions_file`** — `kind` (image/audio/video), `file`, `sha256`, `metadata` JSON
**`submissions_metadata`** — GPS, device, timestamps, quality hints

## quality

**`quality_review`** — one per submission, `verdict`, `reviewer_id`, `reviewed_at`
**`quality_check`** — individual check (duplicate, gps, image, consensus) + result
**`quality_score`** — denormalized composite score per submission

## ai_engine

**`ml_model`** — logical model (disease, pest, audio)
**`model_version`** — unique on `(model, version)`; `status`, `artefact_path`, `sha256`
**`inference_job`** — queued inference with `status`, `queued_at`
**`inference_result`** — outputs + confidence per job
**`active_learning_sample`** — low-confidence samples for retraining
**`confidence_threshold`** — per (model, label) tuning

## advisory

**`advisory`** — `submission_id`, `category`, `priority`, `status`, `valid_until`
**`advisory_feedback`** — per advisory, `helpful` boolean, `comment`
**`advisory_template`**, **`advisory_translation`** — templated multilingual content
**`advisory_generation_run`** — batch job audit
**`weather_snapshot`**, **`weather_alert`** — cached weather for advisory generation

## payments

**`pay_wallet`** — one per user; `balance`, `pending_in`, `pending_out`, `is_frozen`

**`pay_payment`** — every money event
- `idempotency_key` unique
- `provider` (MPESA/WALLET/MANUAL), `purpose` (TASK_ESCROW/WORKER_PAYOUT/REFUND/TOPUP/WITHDRAWAL)
- `status` (INITIATED/PENDING/SUCCEEDED/FAILED/CANCELLED/REFUNDED)
- `amount`, `fee_amount`, `net_amount`
- `provider_ref`, `provider_receipt`, `phone`
- `raw_request`, `raw_response` (JSON)
- Unique constraints:
  - `unique_active_escrow_per_task`
  - `unique_active_payout_per_task_worker`

**`pay_payout`** — one-to-one with Payment; `status` (QUEUED/PROCESSING/PAID/FAILED/REVERSED)

**`pay_mpesa_callback`** — raw callback log (`kind`, `provider_ref`, `payload`, `processed`)

**`pay_ledger_account`** — `code` unique (e.g. `USER_WALLET:<uuid>`, `ESCROW:KES`)
**`pay_ledger_entry`** — `idempotency_key` unique; one per journal entry
**`pay_ledger_line`** — one per (entry, account, direction, amount). Balance = Σ debits − Σ credits.

**`pay_reconciliation_run`** — daily mismatch report

## notifications

**`notif_notification`** — one outbound message; `dedup_key` unique
**`notif_template`** — `(event_type, channel, language, version)` unique
**`notif_preference`** — `(user, event_type, channel)` unique
**`notif_quiet_hours`** — one per user
**`notif_device_token`** — push destinations
**`notif_digest_preference`**, **`notif_digest_run`** — digest scheduling

## datasets

**`ds_consent`** — `(user, purpose, version)` unique; `status` GRANTED/REVOKED/EXPIRED
**`ds_dataset`** — `slug` unique; `access_tier`, `anonymization_level`
**`ds_dataset_version`** — `(dataset, number)` unique; `manifest` JSON; `status`
**`ds_provenance_node`** — DAG node (SOURCE/FILTER/TRANSFORM/MERGE/ANONYMIZE)
**`ds_export_job`** — one per materialized export; `sha256`, `file_path`
**`ds_access_log`** — per download

## analytics

**`ana_daily_metric`** — `(metric_key, metric_date, dimension_type, dimension_id)` unique
**`ana_entity_snapshot`** — `(entity_type, entity_id)` unique
**`ana_event`** — append-only event log
**`ana_report_definition`**, **`ana_report_run`** — saved reports

## audit

**`audit_log`** — immutable, chained checksums (`checksum`, `prev_checksum`)
- `action` (CREATE/UPDATE/DELETE/READ/LOGIN/LOGOUT/EXPORT/CONSENT/CUSTOM)
- `model_label`, `object_pk`, `before`, `after`, `changed_fields`, `extra`
- `request_id`, `ip`, `user_agent`, `method`, `path`
- `occurred_at`, `created_at`

**`audit_sensitive_read`** — companion for high-volume reads (payments, consent, datasets)
**`audit_audited_model`** — registry of models with signal hooks

## Indexes worth knowing

- `pay_payment` — `(status, purpose)`, `(user, status)`, `(task, purpose)`, `(worker, purpose)`, `provider_ref`
- `tasks_task` — `(status, priority)`, `(category, status)`, `(county, status)`, `(assigned_to, status)`, `available_from`
- `ana_daily_metric` — `(metric_key, metric_date)`, `(dimension_type, dimension_id, metric_date)`
- `audit_log` — `(model_label, object_pk)`, `(actor, occurred_at)`, `(action, occurred_at)`, `(severity, occurred_at)`, `request_id`