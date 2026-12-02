import uuid
import hashlib
import os
from django.db import models
from django.utils import timezone
from django.core.validators import FileExtensionValidator

from apps.accounts.models import User
from apps.workers.models import WorkerProfile
from apps.tasks.models import Task


def submission_file_path(instance, filename):
    """Organize files by date + worker."""
    ext = os.path.splitext(filename)[1].lower()
    return f"submissions/{timezone.now():%Y/%m/%d}/worker_{instance.submission.worker_id}/{instance.submission.client_uuid}{ext}"


class SubmissionStatus(models.TextChoices):
    DRAFT = 'DRAFT', 'Draft'
    SYNCED = 'SYNCED', 'Synced'
    VALIDATED = 'VALIDATED', 'Validated'
    INVALID = 'INVALID', 'Invalid'
    UNDER_REVIEW = 'UNDER_REVIEW', 'Under Review'
    ACCEPTED = 'ACCEPTED', 'Accepted'
    REJECTED = 'REJECTED', 'Rejected'


class Submission(models.Model):
    """
    A worker's answer to a task. Holds all text/JSON data; files live in SubmissionFile.
    `client_uuid` enables idempotent offline sync: the mobile app generates it before
    upload; retries with the same UUID are deduplicated.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    client_uuid = models.UUIDField(
        unique=True,
        help_text='Client-generated UUID. Used for idempotent offline sync.',
    )
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='submissions')
    worker = models.ForeignKey(WorkerProfile, on_delete=models.CASCADE, related_name='submissions')

    # Core answer payload
    label_value = models.CharField(max_length=200, blank=True,
                                   help_text='Short categorical answer, e.g. "disease", "healthy".')
    notes = models.TextField(blank=True)
    data = models.JSONField(default=dict, blank=True,
                            help_text='Flexible structured payload (observations, form fields).')

    # GPS at submission time
    worker_lat = models.FloatField(null=True, blank=True)
    worker_lng = models.FloatField(null=True, blank=True)
    gps_accuracy_m = models.FloatField(null=True, blank=True)

    # Status
    status = models.CharField(
        max_length=20, choices=SubmissionStatus.choices, default=SubmissionStatus.SYNCED
    )
    rejection_reason = models.TextField(blank=True)

    # Offline sync metadata
    client_created_at = models.DateTimeField(
        null=True, blank=True,
        help_text='Device timestamp when the worker completed it (may be before sync).',
    )
    synced_at = models.DateTimeField(default=timezone.now)
    offline_attempts = models.PositiveIntegerField(
        default=1, help_text='How many times the client retried before sync.'
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'submissions_submission'
        ordering = ['-synced_at']
        indexes = [
            models.Index(fields=['task', 'status']),
            models.Index(fields=['worker', 'status']),
            models.Index(fields=['synced_at']),
            models.Index(fields=['status']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['task', 'worker'],
                condition=models.Q(status__in=['ACCEPTED', 'UNDER_REVIEW', 'VALIDATED']),
                name='unique_active_submission_per_task_worker',
            ),
        ]

    def __str__(self):
        return f"Submission<{self.task_id} by {self.worker_id} — {self.status}>"


def file_upload_path(instance, filename):
    return submission_file_path(instance, filename)


class SubmissionFileType(models.TextChoices):
    IMAGE = 'IMAGE', 'Image'
    AUDIO = 'AUDIO', 'Audio'
    VIDEO = 'VIDEO', 'Video'
    DOCUMENT = 'DOCUMENT', 'Document'


class SubmissionFile(models.Model):
    """One uploaded file attached to a Submission."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name='files')
    file_type = models.CharField(max_length=20, choices=SubmissionFileType.choices)
    file = models.FileField(
        upload_to=file_upload_path,
        validators=[FileExtensionValidator(
            allowed_extensions=['jpg', 'jpeg', 'png', 'webp', 'm4a', 'mp3', 'wav', 'ogg', 'mp4']
        )],
    )
    original_name = models.CharField(max_length=255, blank=True)

    # Integrity / size
    size_bytes = models.BigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, db_index=True,
                              help_text='SHA-256 of file content for integrity & dedup.')

    # Image dimensions (if image)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)

    # Perceptual hash (populated by quality app later)
    phash = models.CharField(max_length=64, blank=True, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'submissions_submission_file'
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['submission', 'file_type']),
        ]

    def __str__(self):
        return f"{self.file_type}<{self.original_name or self.file.name}>"


class SubmissionMetadata(models.Model):
    """
    Extra context sent by the mobile app: device, network, app version, etc.
    Kept separate so Submission stays lean.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.OneToOneField(
        Submission, on_delete=models.CASCADE, related_name='metadata'
    )
    device_model = models.CharField(max_length=120, blank=True)
    os_version = models.CharField(max_length=60, blank=True)
    app_version = models.CharField(max_length=40, blank=True)
    network_type = models.CharField(max_length=30, blank=True,
                                    help_text='e.g. 2g, 3g, wifi, offline')
    battery_level = models.PositiveSmallIntegerField(null=True, blank=True)
    extra = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'submissions_submission_metadata'

    def __str__(self):
        return f"Metadata for {self.submission_id}"


def compute_sha256(file_field):
    """Compute SHA-256 of a Django FileField without loading into memory."""
    h = hashlib.sha256()
    file_field.seek(0)
    for chunk in file_field.chunks():
        h.update(chunk)
    file_field.seek(0)
    return h.hexdigest()