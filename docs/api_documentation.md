# AgriTask API Documentation

Base URL: `/api/v1/`
Auth: `Authorization: Bearer <ACCESS_TOKEN>` (except where noted)
Schema: `/api/schema/` (drf-spectacular)
Interactive: `/api/docs/` (if Swagger UI enabled)

All responses are JSON. Errors follow:

```json
{
  "detail": "Human readable message",
  "errors": { "field": ["…"] },
  "code": ""
}

Authentication
Method	Path	Body	Notes
POST	/accounts/register/	{phone, full_name, role, county, password?}	Public. Returns {user, access, refresh}
POST	/accounts/login/request-code/	{phone}	Public. Sends SMS OTP
POST	/accounts/login/verify-code/	{phone, code}	Public. Returns {user, access, refresh}
POST	/accounts/login/password/	{phone, password}	Public
POST	/accounts/token/refresh/	{refresh}	Refresh token
GET	/accounts/me/	—	Current user
PATCH	/accounts/me/	editable fields	Update self
POST	/accounts/me/password/	{current_password, new_password}	
GET	/accounts/me/organization/	—	ORGANIZATION only
PATCH	/accounts/me/organization/	organization fields	
Farmers
Method	Path	Notes
GET/PATCH	/farmers/me/	Profile
GET/POST	/farmers/farms/	List / create farm
GET/PATCH/DELETE	/farmers/farms/{uuid}/	Detail
POST	/farmers/profiles/{uuid}/verify/	Admin only
Workers
Method	Path	Notes
GET/POST/PATCH	/workers/me/	Profile
GET/POST	/workers/me/skills/	Skills CRUD
PATCH/DELETE	/workers/me/skills/{uuid}/	
GET/POST	/workers/me/availability/	Availability slots
PATCH/DELETE	/workers/me/availability/{uuid}/	
GET	/workers/	Directory (FARMER / ORGANIZATION / ADMIN)
GET	/workers/{uuid}/	Public detail
GET	/workers/{uuid}/ratings/	Ratings list
POST	/workers/{uuid}/ratings/submit/	FARMER / ORGANIZATION / FIELD_SUPERVISOR / ADMIN
POST	/workers/{uuid}/verify/ | /reject/	Admin or FIELD_SUPERVISOR
Agriculture
Method	Path	Notes
GET	/agriculture/crops/	Crop catalog
GET	/agriculture/crops/{slug}/	Crop detail
GET	/agriculture/crops/{slug}/varieties/	CropVariety list
GET	/agriculture/seasons/	Active seasons
GET	/agriculture/locations/	County / sub-county / ward lookup
GET/POST	/agriculture/observations/	Field observations
POST	/agriculture/bootstrap/	Admin seed (crops + seasons + counties)
Tasks
Method	Path	Body	Notes
GET/POST	/tasks/	task create payload	Role-aware list; FARMER creates
GET/PATCH/DELETE	/tasks/{uuid}/		Owner only for writes
GET	/tasks/categories/		
POST	/tasks/{uuid}/publish/		DRAFT → AVAILABLE
POST	/tasks/{uuid}/assign/	{worker, note?}	Owner / admin
POST	/tasks/{uuid}/start/		Assigned worker
POST	/tasks/{uuid}/submit/		Assigned worker
POST	/tasks/{uuid}/approve/		Owner / admin; triggers payout
POST	/tasks/{uuid}/reject/	{reason}	Owner / admin
POST	/tasks/{uuid}/cancel/		Owner / admin
GET	/tasks/{uuid}/candidates/	?limit=	Ranked workers
Submissions
Method	Path	Notes
GET/POST	/submissions/	Submit for a task
GET	/submissions/{uuid}/	Detail
POST	/submissions/{uuid}/files/	Multipart upload
POST	/submissions/offline-sync/	Batch queue replay
Quality
Method	Path	Notes
POST	/quality/reviews/	Trigger review for a submission
GET	/quality/reviews/{uuid}/	Result + scores
AI Engine
Method	Path	Notes
POST	/ai_engine/inference/	Queue inference for a submission
GET	/ai_engine/inference/{uuid}/	Status + results
GET	/ai_engine/models/	Registered models
POST	/ai_engine/models/	Admin: register model
Advisory
Method	Path	Notes
POST	/advisory/generate/	{submission} → creates advisory
GET	/advisory/	List advisories for current user
GET	/advisory/{uuid}/	Detail
POST	/advisory/{uuid}/feedback/	Up/down vote + comment
Payments
Method	Path	Body	Notes
GET	/payments/wallet/me/		Current wallet
POST	/payments/wallet/topup/	{amount, phone}	STK Push
POST	/payments/wallet/withdraw/	{amount}	B2C
POST	/payments/escrow/initiate/	{task}	Owner funds task
POST	/payments/payouts/initiate/	{task, worker}	Admin / owner
GET	/payments/		List own payments
GET	/payments/{uuid}/		Detail
GET	/payments/payouts/		Own worker payouts
POST	/payments/mpesa/stk/callback/	—	Safaricom → us (no auth)
POST	/payments/mpesa/b2c/result/	—	Safaricom → us
POST	/payments/mpesa/b2c/timeout/	—	Safaricom → us
GET	/payments/mpesa/callbacks/		Admin audit
GET	/payments/ledger/accounts/		Admin
GET	/payments/ledger/entries/		Admin
POST	/payments/reconciliation/run/	{period_start, period_end}	Admin
GET	/payments/reconciliation/		Admin
Notifications
Method	Path	Notes
GET	/notifications/	Own inbox (?channel=&status=&event_type=&unread=1)
GET	/notifications/{uuid}/	Detail
POST	/notifications/read/	{ids: [uuid]}
GET/POST	/notifications/preferences/	Per-event per-channel opt-in
GET/PUT	/notifications/quiet-hours/	Quiet window
GET/POST	/notifications/devices/	Device tokens
DELETE	/notifications/devices/{uuid}/	
GET/PUT	/notifications/digest/preference/	
GET	/notifications/digest/runs/	
GET/POST	/notifications/admin/templates/	Admin
POST	/notifications/admin/process/	Admin: flush queue
POST	/notifications/admin/digests/run/	Admin
Datasets
Method	Path	Notes
GET/POST	/datasets/consent/me/	Grant consent
POST	/datasets/consent/revoke/	
GET	/datasets/consent/matrix/	Per-purpose status
GET/POST	/datasets/	List / create dataset
GET	/datasets/{slug}/	Detail + versions
POST	/datasets/{slug}/build/	Build new version
GET	/datasets/versions/{uuid}/	Version + provenance + exports
POST	/datasets/versions/{uuid}/freeze/	Admin: freeze
POST	/datasets/versions/{uuid}/exports/	{format, anonymization}
GET	/datasets/exports/{uuid}/	Export detail
GET	/datasets/exports/{uuid}/download/	Stream file
GET	/datasets/access-log/	Admin
Analytics
Method	Path	Notes
GET	/analytics/trend/	?metric=&days=&dimension_type=&dimension_id=
GET	/analytics/totals/	?start=&end=&metric=
GET	/analytics/categories/top/	
GET	/analytics/dashboards/admin/	Admin
GET	/analytics/dashboards/worker/{uuid}/	
GET	/analytics/dashboards/farmer/{uuid}/	
GET	/analytics/snapshots/	
POST	/analytics/snapshots/refresh/	Admin
POST	/analytics/admin/backfill/	Admin
GET/POST	/analytics/reports/	Admin
POST	/analytics/reports/run/	Admin
GET	/analytics/events/	Admin
Audit
Audit is admin-only via Django admin (/admin/audit/auditlog/) unless
you added the optional REST endpoints. There is no public API for audit.