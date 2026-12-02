import uuid
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator

from apps.accounts.models import User
from apps.submissions.models import Submission
from apps.tasks.models import Task


class CheckType(models.TextChoices):
    GPS = 'GPS', 'GPS Verification'
    DUPLICATE = 'DUPLICATE', 'Duplicate Detection'
    IMAGE_QUALITY = 'IMAGE_QUALITY', 'Image Quality'
    CONSENSUS = 'CONSENSUS', 'Consensus'
    METADATA = 'METADATA', 'Metadata Completeness'
    MANUAL = 'MANUAL', 'Manual Review'


class CheckStatus(models.TextChoices):
    PENDING = 'PENDING', 'Pending'
    PASSED = 'PASSED', 'Passed'
    FAILED = 'FAILED', 'Failed'
    WARNING = 'WARNING', 'Warning'
    SKIPPED = 'SKIPPED', 'Skipped'


class QualityCheck(models.Model):
    """
    One individual check performed on a submission.
    A submission gets multiple QualityCheck rows (GPS, duplicate, image, etc.).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(
        Submission, on_delete=models.CASCADE, related_name='quality_checks'
    )
    check_type = models.CharField(max_length=20, choices=CheckType.choices)
    status = models.CharField(
        max_length=20, choices=CheckStatus.choices, default=CheckStatus.PENDING
    )

    # Numeric result (e.g. distance in metres, hamming distance, sharpness score)
    score = models.FloatField(null=True, blank=True)
    # Human-readable detail (e.g. "Distance 3.2 km > 5 km limit")
    detail = models.TextField(blank=True)
    # Structured payload for debugging / audit
    raw_data = models.JSONField(default=dict, blank=True)

    is_blocking = models.BooleanField(
        default=True,
        help_text='If True and status=FAILED, the submission cannot be accepted.'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'quality_quality_check'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['submission', 'check_type']),
            models.Index(fields=['status']),
        ]

    def __str__(self):
        return f"{self.check_type}<{self.submission_id}> — {self.status}"


class QualityScore(models.Model):
    """
    Aggregate quality score for a submission. One-to-one with Submission.
    Recomputed whenever checks are re-run.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.OneToOneField(
        Submission, on_delete=models.CASCADE, related_name='quality_score'
    )

    # Weighted 0–100 score
    total_score = models.FloatField(
        default=0.0, validators=[MinValueValidator(0), MaxValueValidator(100)]
    )

    # Pass / fail decision
    is_passed = models.BooleanField(default=False)
    blocking_failures = models.PositiveIntegerField(default=0)
    warnings = models.PositiveIntegerField(default=0)

    # Per-check breakdown (denormalized for fast reads)
    gps_status = models.CharField(max_length=20, blank=True)
    duplicate_status = models.CharField(max_length=20, blank=True)
    image_status = models.CharField(max_length=20, blank=True)
    consensus_status = models.CharField(max_length=20, blank=True)

    computed_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'quality_quality_score'
        ordering = ['-computed_at']
        indexes = [
            models.Index(fields=['is_passed']),
            models.Index(fields=['total_score']),
        ]

    def __str__(self):
        return f"Score<{self.submission_id}> = {self.total_score:.1f} ({'PASS' if self.is_passed else 'FAIL'})"


class QualityReview(models.Model):
    """
    Manual review record. Kept separate from QualityCheck (which is automated)
    so supervisors can override or annotate automated decisions.
    """
    DECISION_CHOICES = [
        ('approve', 'Approve'),
        ('reject', 'Reject'),
        ('request_redo', 'Request Redo'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(
        Submission, on_delete=models.CASCADE, related_name='manual_reviews'
    )
    reviewer = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='quality_reviews'
    )
    decision = models.CharField(max_length=20, choices=DECISION_CHOICES)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'quality_quality_review'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['submission', 'decision'])]

    def __str__(self):
        return f"Review<{self.submission_id}> by {self.reviewer.phone} — {self.decision}"


class QualityRule(models.Model):
    """
    Configurable thresholds per task category. Admin can tune without redeploying.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(
        'tasks.TaskCategory', on_delete=models.CASCADE, related_name='quality_rules'
    )
    rule_name = models.CharField(max_length=80)
    value = models.FloatField()
    is_active = models.BooleanField(default=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'quality_quality_rule'
        unique_together = ('category', 'rule_name')

    def __str__(self):
        return f"{self.category.name}:{self.rule_name}={self.value}"