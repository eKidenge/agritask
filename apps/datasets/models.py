"""
Datasets = governed collections of AgriTask data used for ML training,
research partnerships, and public releases.

Three concerns are modeled explicitly:

  1. CONSENT — what each data subject has agreed to.
  2. PROVENANCE — where every dataset came from and how it was derived.
  3. DATASET VERSIONS — immutable manifests of what's in each export.

Exports are then reproducible: a DatasetVersion points at a manifest
(hashes + row counts), and an ExportJob materializes it under
a policy that anonymization.py enforces.
"""
import uuid
from decimal import Decimal

from django.db import models
from django.utils import timezone

from apps.accounts.models import User


# ============================================================
# ENUMS
# ============================================================

class ConsentPurpose(models.TextChoices):
    ML_TRAINING = 'ML_TRAINING', 'Machine Learning Training'
    RESEARCH = 'RESEARCH', 'Academic Research'
    PUBLIC_RELEASE = 'PUBLIC_RELEASE', 'Public Release (anonymized)'
    ANALYTICS = 'ANALYTICS', 'Internal Analytics'


class ConsentStatus(models.TextChoices):
    GRANTED = 'GRANTED', 'Granted'
    REVOKED = 'REVOKED', 'Revoked'
    EXPIRED = 'EXPIRED', 'Expired'


class DataSource(models.TextChoices):
    SUBMISSIONS = 'SUBMISSIONS', 'Submissions (photos, audio, GPS)'
    OBSERVATIONS = 'OBSERVATIONS', 'Field Observations'
    ADVISORIES = 'ADVISORIES', 'Advisories'
    TASKS = 'TASKS', 'Tasks'
    USERS = 'USERS', 'User Profiles'
    PAYMENTS = 'PAYMENTS', 'Payments'


class DatasetStatus(models.TextChoices):
    DRAFT = 'DRAFT', 'Draft'
    BUILDING = 'BUILDING', 'Building'
    READY = 'READY', 'Ready'
    FROZEN = 'READY_FROZEN', 'Frozen (immutable)'
    DEPRECATED = 'DEPRECATED', 'Deprecated'


class ExportFormat(models.TextChoices):
    CSV = 'CSV', 'CSV'
    JSONL = 'JSONL', 'JSON Lines'
    PARQUET = 'PARQUET', 'Parquet'


class ExportStatus(models.TextChoices):
    QUEUED = 'QUEUED', 'Queued'
    RUNNING = 'RUNNING', 'Running'
    COMPLETED = 'COMPLETED', 'Completed'
    FAILED = 'FAILED', 'Failed'
    CANCELLED = 'CANCELLED', 'Cancelled'


class AnonymizationLevel(models.TextChoices):
    NONE = 'NONE', 'None (internal use only)'
    PSEUDONYMIZE = 'PSEUDONYMIZE', 'Pseudonymize (stable hash IDs)'
    STRIP_PII = 'STRIP_PII', 'Strip PII (remove identifiers)'
    FULL = 'FULL', 'Full (aggregate / k-anonymous)'


class AccessTier(models.TextChoices):
    INTERNAL = 'INTERNAL', 'Internal'
    PARTNER = 'PARTNER', 'Partner / University'
    PUBLIC = 'PUBLIC', 'Public Release'


# ============================================================
# CONSENT
# ============================================================

class ConsentRecord(models.Model):
    """
    One record per (user, purpose). Versioned — bump `version` when the
    consent form text changes; the app can then prompt for re-consent.
    Revocation is soft (status=REVOKED) so the audit trail survives.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='consent_records',
    )
    purpose = models.CharField(max_length=30, choices=ConsentPurpose.choices)
    status = models.CharField(
        max_length=15, choices=ConsentStatus.choices, default=ConsentStatus.GRANTED,
    )
    version = models.CharField(max_length=20, default='v1')
    granted_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    evidence = models.JSONField(
        default=dict, blank=True,
        help_text='IP, user-agent, signed statement text hash, etc.',
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ds_consent'
        ordering = ['-granted_at']
        indexes = [
            models.Index(fields=['user', 'purpose', 'status']),
            models.Index(fields=['purpose', 'status']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'purpose', 'version'],
                name='unique_consent_per_user_purpose_version',
            ),
        ]

    def __str__(self):
        return f"Consent<{self.user_id} {self.purpose} {self.status}>"

    def is_active(self):
        if self.status != ConsentStatus.GRANTED:
            return False
        if self.expires_at and self.expires_at <= timezone.now():
            return False
        return True

    def revoke(self, reason=''):
        self.status = ConsentStatus.REVOKED
        self.revoked_at = timezone.now()
        self.notes = (self.notes + f'\n[revoked] {reason}').strip()
        self.save(update_fields=['status', 'revoked_at', 'notes', 'updated_at'])


# ============================================================
# DATASETS + VERSIONS
# ============================================================

class Dataset(models.Model):
    """
    Logical dataset. Physical content lives in DatasetVersion + ExportJob.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.TextField(blank=True)
    source_types = models.JSONField(
        default=list,
        help_text='List of DataSource values, e.g. ["SUBMISSIONS","OBSERVATIONS"].',
    )
    access_tier = models.CharField(
        max_length=15, choices=AccessTier.choices, default=AccessTier.INTERNAL,
    )
    anonymization_level = models.CharField(
        max_length=15, choices=AnonymizationLevel.choices,
        default=AnonymizationLevel.PSEUDONYMIZE,
    )
    required_purposes = models.JSONField(
        default=list,
        help_text='ConsentPurpose values a user must have GRANTED to be included.',
    )
    owner = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='owned_datasets',
    )
    status = models.CharField(
        max_length=15, choices=DatasetStatus.choices, default=DatasetStatus.DRAFT,
    )
    license = models.CharField(max_length=120, blank=True)
    citation = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ds_dataset'
        ordering = ['-created_at']

    def __str__(self):
        return f"Dataset<{self.slug} v{self.current_version_number()}>"

    def current_version_number(self):
        v = self.versions.order_by('-number').first()
        return v.number if v else 0

    def next_version_number(self):
        return self.current_version_number() + 1


class DatasetVersion(models.Model):
    """
    Immutable snapshot manifest. Once READY_FROZEN, no edits.
    `manifest` is a dict:
        {
          'sources': {source_type: {'rows': N, 'sha256': '...'}},
          'filters': {...},
          'consent_check': {...},
          'anonymization': 'PSEUDONYMIZE',
          'totals': {'rows': N, 'size_bytes': N}
        }
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dataset = models.ForeignKey(
        Dataset, on_delete=models.CASCADE, related_name='versions',
    )
    number = models.PositiveIntegerField()
    status = models.CharField(
        max_length=15, choices=DatasetStatus.choices, default=DatasetStatus.BUILDING,
    )
    manifest = models.JSONField(default=dict, blank=True)
    row_count = models.PositiveIntegerField(default=0)
    size_bytes = models.BigIntegerField(default=0)
    built_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='built_dataset_versions',
    )
    built_at = models.DateTimeField(null=True, blank=True)
    frozen_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ds_dataset_version'
        ordering = ['-number']
        unique_together = ('dataset', 'number')
        indexes = [
            models.Index(fields=['dataset', 'status']),
        ]

    def __str__(self):
        return f"Version<{self.dataset.slug} v{self.number} {self.status}>"

    def freeze(self):
        self.status = DatasetStatus.FROZEN
        self.frozen_at = timezone.now()
        self.save(update_fields=['status', 'frozen_at'])


# ============================================================
# PROVENANCE
# ============================================================

class ProvenanceNode(models.Model):
    """
    A node in the provenance DAG. Either a leaf (raw source) or a derived
    artifact (preprocessing step, merge, filter).
    """
    class NodeType(models.TextChoices):
        SOURCE = 'SOURCE', 'Source'
        FILTER = 'FILTER', 'Filter'
        TRANSFORM = 'TRANSFORM', 'Transform'
        MERGE = 'MERGE', 'Merge'
        ANONYMIZE = 'ANONYMIZE', 'Anonymize'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(
        DatasetVersion, on_delete=models.CASCADE, related_name='provenance_nodes',
    )
    node_type = models.CharField(max_length=15, choices=NodeType.choices)
    label = models.CharField(max_length=200)
    spec = models.JSONField(
        default=dict, blank=True,
        help_text='Step parameters (filters, hashing salt version, etc.).',
    )
    parents = models.ManyToManyField(
        'self', symmetrical=False, related_name='children', blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ds_provenance_node'
        ordering = ['created_at']

    def __str__(self):
        return f"Node<{self.node_type} {self.label}>"


# ============================================================
# EXPORTS
# ============================================================

class ExportJob(models.Model):
    """
    Materialized export of one DatasetVersion in one format under one
    anonymization policy. Path is relative to MEDIA_ROOT/datasets_exports/.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(
        DatasetVersion, on_delete=models.CASCADE, related_name='exports',
    )
    format = models.CharField(max_length=10, choices=ExportFormat.choices)
    anonymization = models.CharField(
        max_length=15, choices=AnonymizationLevel.choices,
        default=AnonymizationLevel.PSEUDONYMIZE,
    )
    status = models.CharField(
        max_length=15, choices=ExportStatus.choices, default=ExportStatus.QUEUED,
    )
    requested_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='dataset_exports',
    )
    file_path = models.CharField(max_length=500, blank=True)
    file_size_bytes = models.BigIntegerField(default=0)
    row_count = models.PositiveIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ds_export_job'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['version', 'status']),
            models.Index(fields=['requested_by', 'status']),
        ]

    def __str__(self):
        return f"Export<{self.version_id} {self.format} {self.status}>"


# ============================================================
# ACCESS LOG
# ============================================================

class DatasetAccessLog(models.Model):
    """
    One row per download. Needed for DPIA + consent audits.
    """
    class Action(models.TextChoices):
        VIEW = 'VIEW', 'View Metadata'
        DOWNLOAD = 'DOWNLOAD', 'Download Export'
        REQUEST = 'REQUEST', 'Access Requested'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dataset = models.ForeignKey(
        Dataset, on_delete=models.CASCADE, related_name='access_logs',
    )
    version = models.ForeignKey(
        DatasetVersion, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='access_logs',
    )
    export = models.ForeignKey(
        ExportJob, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='access_logs',
    )
    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='dataset_access_logs',
    )
    action = models.CharField(max_length=10, choices=Action.choices)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ds_access_log'
        ordering = ['-occurred_at']
        indexes = [
            models.Index(fields=['dataset', 'occurred_at']),
            models.Index(fields=['user', 'occurred_at']),
        ]

    def __str__(self):
        return f"Access<{self.dataset_id} {self.action} {self.user_id}>"