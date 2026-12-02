import uuid
from decimal import Decimal

from django.db import models
from django.utils import timezone

from apps.accounts.models import User


# ============================================================
# ENUMS
# ============================================================

class MetricKey(models.TextChoices):
    TASKS_CREATED = 'tasks.created', 'Tasks Created'
    TASKS_ASSIGNED = 'tasks.assigned', 'Tasks Assigned'
    TASKS_COMPLETED = 'tasks.completed', 'Tasks Completed'
    TASKS_REJECTED = 'tasks.rejected', 'Tasks Rejected'
    SUBMISSIONS_RECEIVED = 'submissions.received', 'Submissions Received'
    SUBMISSIONS_APPROVED = 'submissions.approved', 'Submissions Approved'
    WORKERS_REGISTERED = 'workers.registered', 'Workers Registered'
    WORKERS_VERIFIED = 'workers.verified', 'Workers Verified'
    ADVISORIES_GENERATED = 'advisories.generated', 'Advisories Generated'
    ADVISORIES_ACTIONED = 'advisories.actioned', 'Advisories Actioned'
    ESCROW_FUNDED_KES = 'payments.escrow_funded_kes', 'Escrow Funded (KES)'
    PAYOUTS_PAID_KES = 'payments.payouts_paid_kes', 'Payouts Paid (KES)'
    FEES_COLLECTED_KES = 'payments.fees_collected_kes', 'Fees Collected (KES)'
    WALLET_TOPUP_KES = 'payments.wallet_topup_kes', 'Wallet Top-ups (KES)'
    WALLET_WITHDRAWAL_KES = 'payments.wallet_withdrawal_kes', 'Wallet Withdrawals (KES)'
    PAYMENTS_SUCCEEDED = 'payments.succeeded', 'Payments Succeeded'
    PAYMENTS_FAILED = 'payments.failed', 'Payments Failed'
    PAYOUTS_FAILED = 'payouts.failed', 'Payouts Failed'
    NOTIF_SENT = 'notifications.sent', 'Notifications Sent'
    NOTIF_FAILED = 'notifications.failed', 'Notifications Failed'


class Dimension(models.TextChoices):
    GLOBAL = 'GLOBAL', 'Global'
    FARMER = 'FARMER', 'Farmer'
    WORKER = 'WORKER', 'Worker'
    TASK_CATEGORY = 'TASK_CATEGORY', 'Task Category'
    COUNTY = 'COUNTY', 'County'


class MetricUnit(models.TextChoices):
    COUNT = 'COUNT', 'Count'
    KES = 'KES', 'Kenyan Shilling'
    PERCENT = 'PERCENT', 'Percent'


class EntityType(models.TextChoices):
    FARMER = 'FARMER', 'Farmer'
    WORKER = 'WORKER', 'Worker'
    CATEGORY = 'CATEGORY', 'Task Category'


class EventName(models.TextChoices):
    USER_SIGNUP = 'user.signup', 'User Signup'
    TASK_CREATED = 'task.created', 'Task Created'
    TASK_ASSIGNED = 'task.assigned', 'Task Assigned'
    TASK_SUBMITTED = 'task.submitted', 'Task Submitted'
    TASK_APPROVED = 'task.approved', 'Task Approved'
    TASK_REJECTED = 'task.rejected', 'Task Rejected'
    PAYMENT_INITIATED = 'payment.initiated', 'Payment Initiated'
    PAYMENT_SUCCESS = 'payment.success', 'Payment Success'
    PAYMENT_FAILED = 'payment.failed', 'Payment Failed'
    ADVISORY_VIEWED = 'advisory.viewed', 'Advisory Viewed'
    ADVISORY_ACTIONED = 'advisory.actioned', 'Advisory Actioned'


# ============================================================
# DAILY METRIC ROLLUPS
# ============================================================

class DailyMetric(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    metric_key = models.CharField(max_length=60, choices=MetricKey.choices)
    metric_date = models.DateField(db_index=True)
    dimension_type = models.CharField(
        max_length=20, choices=Dimension.choices, default=Dimension.GLOBAL,
    )
    dimension_id = models.CharField(max_length=64, blank=True, db_index=True)
    value = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal('0.00'))
    unit = models.CharField(
        max_length=10, choices=MetricUnit.choices, default=MetricUnit.COUNT,
    )
    computed_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ana_daily_metric'
        ordering = ['-metric_date', 'metric_key']
        indexes = [
            models.Index(fields=['metric_key', 'metric_date']),
            models.Index(fields=['dimension_type', 'dimension_id', 'metric_date']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['metric_key', 'metric_date', 'dimension_type', 'dimension_id'],
                name='unique_daily_metric',
            ),
        ]

    def __str__(self):
        return f"Metric<{self.metric_key}@{self.metric_date} {self.value} {self.unit}>"


# ============================================================
# ENTITY SNAPSHOTS
# ============================================================

class EntitySnapshot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entity_type = models.CharField(max_length=20, choices=EntityType.choices)
    entity_id = models.CharField(max_length=64, db_index=True)
    label = models.CharField(max_length=200, blank=True)

    tasks_total = models.PositiveIntegerField(default=0)
    tasks_completed = models.PositiveIntegerField(default=0)
    tasks_rejected = models.PositiveIntegerField(default=0)
    submissions_approved = models.PositiveIntegerField(default=0)

    gross_kes = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal('0.00'))
    net_kes = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal('0.00'))
    fees_kes = models.DecimalField(max_digits=16, decimal_places=2, default=Decimal('0.00'))

    avg_task_hours = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    approval_rate = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('0.00'))

    last_activity_at = models.DateTimeField(null=True, blank=True)
    refreshed_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ana_entity_snapshot'
        ordering = ['-refreshed_at']
        indexes = [models.Index(fields=['entity_type', 'entity_id'])]
        constraints = [
            models.UniqueConstraint(
                fields=['entity_type', 'entity_id'], name='unique_entity_snapshot',
            ),
        ]

    def __str__(self):
        return f"Snapshot<{self.entity_type}:{self.entity_id}>"


# ============================================================
# EVENT LOG
# ============================================================

class AnalyticsEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_name = models.CharField(max_length=40, choices=EventName.choices, db_index=True)
    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='analytics_events',
    )
    entity_type = models.CharField(max_length=40, blank=True)
    entity_id = models.CharField(max_length=64, blank=True, db_index=True)
    props = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ana_event'
        ordering = ['-occurred_at']
        indexes = [
            models.Index(fields=['event_name', 'occurred_at']),
            models.Index(fields=['user', 'event_name']),
        ]

    def __str__(self):
        return f"Event<{self.event_name} {self.entity_id or '—'}>"


# ============================================================
# REPORT PRESETS
# ============================================================

class ReportDefinition(models.Model):
    """
    Stored, named report for admin dashboards / cron.
    `spec` is a JSON dict describing metric_keys, range, dimension.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    spec = models.JSONField(default=dict)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ana_report_definition'
        ordering = ['name']

    def __str__(self):
        return f"Report<{self.name}>"


class ReportRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    definition = models.ForeignKey(
        ReportDefinition, on_delete=models.CASCADE, related_name='runs',
    )
    period_start = models.DateField()
    period_end = models.DateField()
    payload = models.JSONField(default=dict)
    ran_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='report_runs',
    )
    ran_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ana_report_run'
        ordering = ['-ran_at']

    def __str__(self):
        return f"Run<{self.definition.name} {self.period_start}..{self.period_end}>"