import uuid
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator

from apps.accounts.models import User
from apps.submissions.models import Submission


class ModelTaskType(models.TextChoices):
    DISEASE_DETECTION = 'DISEASE_DETECTION', 'Disease Detection'
    PEST_DETECTION = 'PEST_DETECTION', 'Pest Detection'
    AUDIO_CLASSIFICATION = 'AUDIO_CLASSIFICATION', 'Audio Classification'
    IMAGE_CLASSIFICATION = 'IMAGE_CLASSIFICATION', 'Image Classification'
    CROP_HEALTH = 'CROP_HEALTH', 'Crop Health'


class ModelStatus(models.TextChoices):
    STAGING = 'STAGING', 'Staging'
    ACTIVE = 'ACTIVE', 'Active'
    ARCHIVED = 'ARCHIVED', 'Archived'
    FAILED = 'FAILED', 'Failed'


class MLModel(models.Model):
    """
    A logical model family, e.g. 'maize_leaf_disease_v1'.
    Versions live in ModelVersion; one version is ACTIVE at a time per (task_type, crop).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    task_type = models.CharField(max_length=40, choices=ModelTaskType.choices)
    crop = models.CharField(max_length=80, blank=True, help_text='e.g. maize, beans, coffee')
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ai_ml_model'
        ordering = ['task_type', 'crop', 'name']
        indexes = [
            models.Index(fields=['task_type', 'crop', 'is_active']),
        ]

    def __str__(self):
        return f"MLModel<{self.name} — {self.task_type}>"

    def active_version(self):
        return self.versions.filter(status=ModelStatus.ACTIVE).order_by('-created_at').first()


class ModelVersion(models.Model):
    """
    A concrete set of weights + preprocessing config.
    `weights_path` is relative to settings.ML_MODELS_ROOT (add that setting).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    model = models.ForeignKey(MLModel, on_delete=models.CASCADE, related_name='versions')
    version = models.CharField(max_length=40, help_text='semver e.g. 1.0.3')
    status = models.CharField(
        max_length=20, choices=ModelStatus.choices, default=ModelStatus.STAGING
    )

    weights_path = models.CharField(max_length=500, blank=True,
                                    help_text='Relative path under ML_MODELS_ROOT.')
    weights_sha256 = models.CharField(max_length=64, blank=True, db_index=True)
    input_shape = models.CharField(max_length=60, blank=True, default='224x224x3')
    labels = models.JSONField(default=list, blank=True,
                              help_text='Ordered list of class labels.')
    preprocessing = models.JSONField(default=dict, blank=True,
                                     help_text='e.g. {"resize": [224,224], "normalize": "imagenet"}')

    # Metrics snapshot from training
    metrics = models.JSONField(default=dict, blank=True,
                               help_text='e.g. {"accuracy": 0.93, "f1": 0.91}')

    # Deployment metadata
    deployed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ai_model_version'
        unique_together = ('model', 'version')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['model', 'status']),
        ]

    def __str__(self):
        return f"{self.model.name}@{self.version} ({self.status})"

    def activate(self):
        """Make this the single ACTIVE version for its model."""
        ModelVersion.objects.filter(model=self.model, status=ModelStatus.ACTIVE).update(
            status=ModelStatus.ARCHIVED
        )
        self.status = ModelStatus.ACTIVE
        self.deployed_at = timezone.now()
        self.save(update_fields=['status', 'deployed_at', 'updated_at'])
        return self


class InferenceStatus(models.TextChoices):
    QUEUED = 'QUEUED', 'Queued'
    RUNNING = 'RUNNING', 'Running'
    SUCCEEDED = 'SUCCEEDED', 'Succeeded'
    FAILED = 'FAILED', 'Failed'
    SKIPPED = 'SKIPPED', 'Skipped'


class InferenceJob(models.Model):
    """
    One inference run for one submission on one model version.
    Idempotent by (submission, model_version) — re-enqueuing returns the same job.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(
        Submission, on_delete=models.CASCADE, related_name='inference_jobs'
    )
    model_version = models.ForeignKey(
        ModelVersion, on_delete=models.PROTECT, related_name='jobs'
    )
    status = models.CharField(
        max_length=20, choices=InferenceStatus.choices, default=InferenceStatus.QUEUED
    )
    queued_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    celery_task_id = models.CharField(max_length=64, blank=True)

    class Meta:
        db_table = 'ai_inference_job'
        unique_together = ('submission', 'model_version')
        ordering = ['-queued_at']
        indexes = [
            models.Index(fields=['status', 'queued_at']),
            models.Index(fields=['submission', 'status']),
        ]

    def __str__(self):
        return f"InferenceJob<{self.submission_id} / {self.model_version_id} — {self.status}>"

    def mark_running(self):
        self.status = InferenceStatus.RUNNING
        self.started_at = timezone.now()
        self.save(update_fields=['status', 'started_at'])

    def mark_succeeded(self):
        self.status = InferenceStatus.SUCCEEDED
        self.finished_at = timezone.now()
        self.save(update_fields=['status', 'finished_at'])

    def mark_failed(self, message):
        self.status = InferenceStatus.FAILED
        self.error_message = (message or '')[:4000]
        self.finished_at = timezone.now()
        self.save(update_fields=['status', 'error_message', 'finished_at'])


class InferenceResult(models.Model):
    """
    The output of a successful InferenceJob: top-k predictions + extras.
    Exactly one per job.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.OneToOneField(
        InferenceJob, on_delete=models.CASCADE, related_name='result'
    )
    top_label = models.CharField(max_length=120, blank=True)
    top_confidence = models.FloatField(
        default=0.0, validators=[MinValueValidator(0.0), MaxValueValidator(1.0)]
    )
    predictions = models.JSONField(default=list, blank=True,
        help_text='[{label, confidence, bbox?}, ...] top-k')
    raw_output = models.JSONField(default=dict, blank=True,
        help_text='Optional: class probabilities, detected objects, etc.')
    latency_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ai_inference_result'
        ordering = ['-created_at']

    def __str__(self):
        return f"Result<{self.top_label} {self.top_confidence:.2f}>"


class ConfidenceThreshold(models.Model):
    """
    Per-model minimum confidence to auto-accept an inference result.
    Below threshold → routed to active learning.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    model = models.ForeignKey(MLModel, on_delete=models.CASCADE, related_name='thresholds')
    label = models.CharField(max_length=120, blank=True,
                             help_text='Blank = default for all labels.')
    min_confidence = models.FloatField(
        default=0.75, validators=[MinValueValidator(0.0), MaxValueValidator(1.0)]
    )
    min_top2_gap = models.FloatField(
        default=0.15, validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
        help_text='Minimum gap between top-1 and top-2 confidence.'
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'ai_confidence_threshold'
        unique_together = ('model', 'label')

    def __str__(self):
        return f"Threshold<{self.model.name}/{self.label or 'default'} = {self.min_confidence}>"


class ALStatus(models.TextChoices):
    PENDING = 'PENDING', 'Pending Label'
    LABELED = 'LABELED', 'Labeled'
    REJECTED = 'REJECTED', 'Rejected'


class ActiveLearningSample(models.Model):
    """
    Low-confidence or flagged inference results queued for human labeling.
    When labeled, the sample can be exported by the datasets app for retraining.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(
        Submission, on_delete=models.CASCADE, related_name='al_samples'
    )
    model_version = models.ForeignKey(
        ModelVersion, on_delete=models.PROTECT, related_name='al_samples'
    )
    inference_job = models.ForeignKey(
        InferenceJob, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='al_samples',
    )
    reason = models.CharField(max_length=200, blank=True,
                              help_text='e.g. low_confidence, close_top2')
    status = models.CharField(max_length=20, choices=ALStatus.choices, default=ALStatus.PENDING)

    suggested_label = models.CharField(max_length=120, blank=True)
    suggested_confidence = models.FloatField(null=True, blank=True)

    true_label = models.CharField(max_length=120, blank=True)
    labeled_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='al_labels'
    )
    labeled_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'ai_active_learning_sample'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
            models.Index(fields=['model_version', 'status']),
        ]

    def __str__(self):
        return f"ALSample<{self.submission_id} — {self.status}>"

    def label(self, label, user=None, note=''):
        self.true_label = label
        self.status = ALStatus.LABELED
        self.labeled_by = user
        self.labeled_at = timezone.now()
        self.note = note or self.note
        self.save()
        return self