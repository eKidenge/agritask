"""
Immutable, tamper-evident audit log.

Design notes:
  - One table for the whole platform; every app writes here.
  - Rows are append-only. Updates are forbidden by `AuditLog.save()`.
  - `checksum` chains to `prev_checksum`, so tampering breaks the chain
    from the modified row forward. `services.verify_chain()` detects it.
  - `before` / `after` store *only changed fields* for updates
    (a full row would be wasteful and risk PII bloat).
"""
import hashlib
import json
import uuid

from django.db import models
from django.utils import timezone

from apps.accounts.models import User


# ============================================================
# ENUMS
# ============================================================

class AuditAction(models.TextChoices):
    CREATE = 'CREATE', 'Create'
    UPDATE = 'UPDATE', 'Update'
    DELETE = 'DELETE', 'Delete'
    READ = 'READ', 'Read'
    LOGIN = 'LOGIN', 'Login'
    LOGOUT = 'LOGOUT', 'Logout'
    LOGIN_FAILED = 'LOGIN_FAILED', 'Login Failed'
    EXPORT = 'EXPORT', 'Export'
    CONSENT = 'CONSENT', 'Consent Change'
    ACCESS = 'ACCESS', 'Access Attempt'
    CUSTOM = 'CUSTOM', 'Custom'


class AuditSeverity(models.TextChoices):
    INFO = 'INFO', 'Info'
    WARN = 'WARN', 'Warning'
    CRITICAL = 'CRITICAL', 'Critical'


# ============================================================
# AUDIT LOG
# ============================================================

class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # What
    action = models.CharField(max_length=15, choices=AuditAction.choices)
    severity = models.CharField(
        max_length=10, choices=AuditSeverity.choices, default=AuditSeverity.INFO,
    )
    model_label = models.CharField(
        max_length=120, blank=True, db_index=True,
        help_text='e.g. "tasks.Task" — empty for pure domain events.',
    )
    object_pk = models.CharField(max_length=64, blank=True, db_index=True)

    # Who
    actor = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='audit_logs_actor',
    )
    actor_repr = models.CharField(
        max_length=200, blank=True,
        help_text='Frozen snapshot of actor repr (phone/full_name).',
    )

    # Changes
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    changed_fields = models.JSONField(default=list, blank=True)
    extra = models.JSONField(default=dict, blank=True)

    # Request context
    request_id = models.UUIDField(null=True, blank=True, db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    method = models.CharField(max_length=10, blank=True)
    path = models.CharField(max_length=500, blank=True)

    # Integrity chain
    checksum = models.CharField(max_length=64, db_index=True)
    prev_checksum = models.CharField(max_length=64, blank=True, db_index=True)

    # Timestamps (no auto_now — we want frozen time)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'audit_log'
        ordering = ['-occurred_at']
        indexes = [
            models.Index(fields=['model_label', 'object_pk']),
            models.Index(fields=['actor', 'occurred_at']),
            models.Index(fields=['action', 'occurred_at']),
            models.Index(fields=['severity', 'occurred_at']),
            models.Index(fields=['request_id']),
        ]

    def __str__(self):
        return f"Audit<{self.action} {self.model_label}:{self.object_pk} by {self.actor_id}>"

    # ------------------------------------------------------------
    # Immutability
    # ------------------------------------------------------------
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError(
                'AuditLog rows are immutable once written. '
                'Append a new row instead of updating.'
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('AuditLog rows cannot be deleted.')


# ============================================================
# AUDITED MODEL REGISTRY
# ============================================================

class AuditedModel(models.Model):
    """
    Registry of which models have signals wired up. `apps.py` seeds it
    at startup; admins can add/disable rows at runtime. Signals read
    from this table (cached) to decide whether to log.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    model_label = models.CharField(
        max_length=120, unique=True,
        help_text='e.g. "tasks.Task"',
    )
    enabled = models.BooleanField(default=True)
    skip_fields = models.JSONField(
        default=list, blank=True,
        help_text='Fields to omit from before/after diffs (passwords, tokens).',
    )
    log_reads = models.BooleanField(
        default=False,
        help_text='If True, explicit log_read() is allowed for this model.',
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'audit_audited_model'
        ordering = ['model_label']

    def __str__(self):
        return f"Audited<{self.model_label} enabled={self.enabled}>"


# ============================================================
# SENSITIVE READ LOG (fast lookup table)
# ============================================================

class SensitiveRead(models.Model):
    """
    Lightweight companion to AuditLog for high-volume sensitive reads
    (payment ledger scans, export downloads, consent reads). Cheaper
    to query than AuditLog when filtering by domain.
    """
    class Domain(models.TextChoices):
        PAYMENTS = 'PAYMENTS', 'Payments'
        CONSENT = 'CONSENT', 'Consent'
        DATASETS = 'DATASETS', 'Datasets'
        ADVISORY = 'ADVISORY', 'Advisory'
        LEDGER = 'LEDGER', 'Ledger'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    domain = models.CharField(max_length=20, choices=Domain.choices, db_index=True)
    actor = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sensitive_reads',
    )
    resource_id = models.CharField(max_length=64, blank=True, db_index=True)
    request_id = models.UUIDField(null=True, blank=True, db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    audit_log = models.ForeignKey(
        AuditLog, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sensitive_reads',
    )

    class Meta:
        db_table = 'audit_sensitive_read'
        ordering = ['-occurred_at']
        indexes = [
            models.Index(fields=['domain', 'occurred_at']),
            models.Index(fields=['actor', 'occurred_at']),
        ]

    def __str__(self):
        return f"Read<{self.domain}:{self.resource_id} by {self.actor_id}>"