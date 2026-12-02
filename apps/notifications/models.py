import uuid
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator

from apps.accounts.models import User


# ============================================================
# ENUMS
# ============================================================

class Channel(models.TextChoices):
    SMS = 'SMS', 'SMS'
    EMAIL = 'EMAIL', 'Email'
    PUSH = 'PUSH', 'Push'
    IN_APP = 'IN_APP', 'In-App'


class EventType(models.TextChoices):
    TASK_ASSIGNED = 'TASK_ASSIGNED', 'Task Assigned'
    TASK_STARTED = 'TASK_STARTED', 'Task Started'
    TASK_SUBMITTED = 'TASK_SUBMITTED', 'Task Submitted'
    TASK_APPROVED = 'TASK_APPROVED', 'Task Approved'
    TASK_REJECTED = 'TASK_REJECTED', 'Task Rejected'
    SUBMISSION_REVIEWED = 'SUBMISSION_REVIEWED', 'Submission Reviewed'
    ADVISORY_GENERATED = 'ADVISORY_GENERATED', 'Advisory Generated'
    ADVISORY_ACTIONED = 'ADVISORY_ACTIONED', 'Advisory Actioned'
    PAYMENT_ESCROW_FUNDED = 'PAYMENT_ESCROW_FUNDED', 'Escrow Funded'
    PAYMENT_SUCCEEDED = 'PAYMENT_SUCCEEDED', 'Payment Succeeded'
    PAYMENT_FAILED = 'PAYMENT_FAILED', 'Payment Failed'
    PAYOUT_PAID = 'PAYOUT_PAID', 'Payout Paid'
    PAYOUT_FAILED = 'PAYOUT_FAILED', 'Payout Failed'
    WALLET_TOPUP = 'WALLET_TOPUP', 'Wallet Top-up'
    WALLET_WITHDRAWAL = 'WALLET_WITHDRAWAL', 'Wallet Withdrawal'
    WORKER_VERIFIED = 'WORKER_VERIFIED', 'Worker Verified'
    WORKER_REJECTED = 'WORKER_REJECTED', 'Worker Rejected'
    ACCOUNT_WELCOME = 'ACCOUNT_WELCOME', 'Welcome'
    WEATHER_ALERT = 'WEATHER_ALERT', 'Weather Alert'


class Priority(models.TextChoices):
    LOW = 'LOW', 'Low'
    NORMAL = 'NORMAL', 'Normal'
    HIGH = 'HIGH', 'High'
    CRITICAL = 'CRITICAL', 'Critical'


class NotificationStatus(models.TextChoices):
    QUEUED = 'QUEUED', 'Queued'
    SENDING = 'SENDING', 'Sending'
    SENT = 'SENT', 'Sent'
    DELIVERED = 'DELIVERED', 'Delivered'
    FAILED = 'FAILED', 'Failed'
    CANCELLED = 'CANCELLED', 'Cancelled'
    SUPPRESSED = 'SUPPRESSED', 'Suppressed'


# ============================================================
# TEMPLATES (versioned, multilingual)
# ============================================================

class NotificationTemplate(models.Model):
    """
    Content keyed by (event_type, channel, language). Multiple versions
    supported; only `is_active=True` is used. Placeholders use {{var}} syntax.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event_type = models.CharField(max_length=40, choices=EventType.choices)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    language = models.CharField(
        max_length=8, default='en',
        help_text='ISO code: en, sw, ki, luo, kam, luy',
    )
    title = models.CharField(max_length=200, blank=True,
                             help_text='Used for push & in-app titles.')
    subject = models.CharField(max_length=200, blank=True,
                               help_text='Email subject line.')
    body = models.TextField(help_text='Text body. Supports {{var}} placeholders.')
    body_html = models.TextField(blank=True, help_text='Optional HTML (email only).')
    push_payload = models.JSONField(
        default=dict, blank=True,
        help_text='Extra push data (deep links, icons).',
    )
    priority = models.CharField(
        max_length=10, choices=Priority.choices, default=Priority.NORMAL
    )
    is_active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'notif_template'
        ordering = ['event_type', 'channel', 'language', '-version']
        indexes = [
            models.Index(fields=['event_type', 'channel', 'language', 'is_active']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['event_type', 'channel', 'language', 'version'],
                name='unique_notif_template_event_channel_lang_version',
            ),
        ]

    def __str__(self):
        return f"Template<{self.event_type}/{self.channel}/{self.language} v{self.version}>"


# ============================================================
# USER PREFERENCES
# ============================================================

class NotificationPreference(models.Model):
    """
    Per-user, per-event, per-channel opt-in. Defaults are created lazily.
    Quiet hours suppress non-critical SMS/push.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='notification_preferences'
    )
    event_type = models.CharField(max_length=40, choices=EventType.choices)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'notif_preference'
        unique_together = ('user', 'event_type', 'channel')
        indexes = [models.Index(fields=['user', 'event_type'])]

    def __str__(self):
        state = 'on' if self.enabled else 'off'
        return f"Pref<{self.user_id} {self.event_type}/{self.channel}={state}>"


class QuietHours(models.Model):
    """
    User's do-not-disturb window. Non-critical notifications queue until end.
    Times are local (Africa/Nairobi by default via USE_TZ).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='quiet_hours'
    )
    enabled = models.BooleanField(default=False)
    start_time = models.TimeField(default='22:00')
    end_time = models.TimeField(default='07:00')
    allow_critical = models.BooleanField(
        default=True, help_text='Critical notifications bypass quiet hours.'
    )
    timezone = models.CharField(max_length=64, default='Africa/Nairobi')

    class Meta:
        db_table = 'notif_quiet_hours'

    def __str__(self):
        return f"Quiet<{self.user_id} {self.start_time}–{self.end_time}>"

    def is_quiet_now(self, now=None):
        if not self.enabled:
            return False
        now = now or timezone.localtime()
        t = now.time()
        if self.start_time <= self.end_time:
            return self.start_time <= t <= self.end_time
        # overnight window (e.g. 22:00 → 07:00)
        return t >= self.start_time or t <= self.end_time


# ============================================================
# NOTIFICATIONS (the queue + log)
# ============================================================

class Notification(models.Model):
    """
    A single outbound message to a single user on a single channel.
    A logical event fans out to N notifications (N users × M channels).
    Idempotent by `dedup_key` (usually f"{event_type}:{user_id}:{channel}:{context_id}").
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dedup_key = models.CharField(max_length=160, unique=True)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='notifications'
    )
    event_type = models.CharField(max_length=40, choices=EventType.choices)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    priority = models.CharField(
        max_length=10, choices=Priority.choices, default=Priority.NORMAL
    )
    status = models.CharField(
        max_length=15, choices=NotificationStatus.choices,
        default=NotificationStatus.QUEUED
    )
    template = models.ForeignKey(
        NotificationTemplate, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='notifications',
    )

    # Rendered content (frozen at queue time; no re-render on retry)
    title = models.CharField(max_length=200, blank=True)
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField(blank=True)
    body_html = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)

    # Delivery tracking
    to_address = models.CharField(
        max_length=255, blank=True,
        help_text='Phone (SMS), email address, or device token (push).'
    )
    provider_ref = models.CharField(max_length=120, blank=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    max_retries = models.PositiveIntegerField(default=3)
    next_retry_at = models.DateTimeField(null=True, blank=True)

    # Context (for deep links & audit)
    context_type = models.CharField(max_length=40, blank=True,
                                    help_text='task, submission, advisory, payment, payout')
    context_id = models.CharField(max_length=64, blank=True)
    scheduled_for = models.DateTimeField(default=timezone.now)
    quiet_hours_applied = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'notif_notification'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'status']),
            models.Index(fields=['status', 'scheduled_for']),
            models.Index(fields=['event_type', 'channel']),
            models.Index(fields=['channel', 'status']),
            models.Index(fields=['context_type', 'context_id']),
        ]

    def __str__(self):
        return f"Notif<{self.event_type}/{self.channel} → {self.user_id} [{self.status}]>"

    def mark_sending(self):
        self.status = NotificationStatus.SENDING
        self.save(update_fields=['status', 'updated_at'])

    def mark_sent(self, provider_ref=''):
        self.status = NotificationStatus.SENT
        self.sent_at = timezone.now()
        self.provider_ref = provider_ref or self.provider_ref
        self.save(update_fields=['status', 'sent_at', 'provider_ref', 'updated_at'])

    def mark_delivered(self):
        self.status = NotificationStatus.DELIVERED
        self.delivered_at = timezone.now()
        self.save(update_fields=['status', 'delivered_at', 'updated_at'])

    def mark_failed(self, reason='', schedule_retry=True):
        self.failure_reason = (reason or '')[:2000]
        self.retry_count += 1
        if schedule_retry and self.retry_count < self.max_retries:
            self.status = NotificationStatus.QUEUED
            # exponential backoff: 2^retry minutes
            self.next_retry_at = timezone.now() + timezone.timedelta(
                minutes=2 ** self.retry_count
            )
            self.scheduled_for = self.next_retry_at
        else:
            self.status = NotificationStatus.FAILED
        self.save(update_fields=[
            'status', 'failure_reason', 'retry_count', 'next_retry_at',
            'scheduled_for', 'updated_at',
        ])

    def mark_cancelled(self):
        self.status = NotificationStatus.CANCELLED
        self.save(update_fields=['status', 'updated_at'])

    def suppress(self, reason=''):
        self.status = NotificationStatus.SUPPRESSED
        self.failure_reason = reason or self.failure_reason
        self.save(update_fields=['status', 'failure_reason', 'updated_at'])


# ============================================================
# DEVICE TOKENS (for push)
# ============================================================

class DeviceToken(models.Model):
    """
    Push destination registered by the mobile app.
    One user can have many devices; oldest tokens are pruned on failure.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='device_tokens'
    )
    token = models.CharField(max_length=500, unique=True)
    platform = models.CharField(
        max_length=10,
        choices=[('android', 'Android'), ('ios', 'iOS'), ('web', 'Web')],
        default='android',
    )
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'notif_device_token'
        ordering = ['-last_seen_at']
        indexes = [models.Index(fields=['user', 'is_active'])]

    def __str__(self):
        return f"Token<{self.user_id} {self.platform} …{self.token[-8:]}>"


# ============================================================
# DIGESTS
# ============================================================

class DigestRun(models.Model):
    """
    One execution of the daily/weekly digest job per user.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='digest_runs'
    )
    period_start = models.DateTimeField()
    period_end = models.DateTimeField()
    notification_count = models.PositiveIntegerField(default=0)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.EMAIL)
    status = models.CharField(
        max_length=15, choices=NotificationStatus.choices,
        default=NotificationStatus.QUEUED,
    )
    sent_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'notif_digest_run'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'period_start'])]

    def __str__(self):
        return f"Digest<{self.user_id} {self.period_start:%Y-%m-%d}>"


class DigestPreference(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='digest_preference'
    )
    enabled = models.BooleanField(default=False)
    frequency = models.CharField(
        max_length=10,
        choices=[('daily', 'Daily'), ('weekly', 'Weekly')],
        default='daily',
    )
    send_time = models.TimeField(default='07:00')
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.EMAIL)

    class Meta:
        db_table = 'notif_digest_preference'

    def __str__(self):
        return f"DigestPref<{self.user_id} {self.frequency}>"