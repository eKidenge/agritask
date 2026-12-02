import uuid
from decimal import Decimal
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator

from apps.accounts.models import User
from apps.submissions.models import Submission
from apps.tasks.models import Task
from apps.ai_engine.models import InferenceResult, MLModel


# ============================================================
# ENUMS
# ============================================================

class AdvisoryCategory(models.TextChoices):
    DISEASE = 'DISEASE', 'Disease Management'
    PEST = 'PEST', 'Pest Management'
    NUTRITION = 'NUTRITION', 'Soil & Nutrition'
    WATER = 'WATER', 'Irrigation & Water'
    WEATHER = 'WEATHER', 'Weather Advisory'
    PLANTING = 'PLANTING', 'Planting & Spacing'
    HARVEST = 'HARVEST', 'Harvest & Post-Harvest'
    WEEDING = 'WEEDING', 'Weed Management'
    GENERAL = 'GENERAL', 'General Agronomy'


class AdvisoryPriority(models.TextChoices):
    LOW = 'LOW', 'Low'
    MEDIUM = 'MEDIUM', 'Medium'
    HIGH = 'HIGH', 'High'
    CRITICAL = 'CRITICAL', 'Critical'


class SeverityLevel(models.TextChoices):
    NONE = 'NONE', 'None'
    LOW = 'LOW', 'Low'
    MODERATE = 'MODERATE', 'Moderate'
    SEVERE = 'SEVERE', 'Severe'
    CRITICAL = 'CRITICAL', 'Critical'


class ConfidenceBand(models.TextChoices):
    LOW = 'LOW', 'Low (<50%)'
    MEDIUM = 'MEDIUM', 'Medium (50–75%)'
    HIGH = 'HIGH', 'High (75–90%)'
    VERY_HIGH = 'VERY_HIGH', 'Very High (>90%)'


class AdvisoryStatus(models.TextChoices):
    DRAFT = 'DRAFT', 'Draft'
    GENERATED = 'GENERATED', 'Generated'
    DELIVERED = 'DELIVERED', 'Delivered'
    ACKNOWLEDGED = 'ACKNOWLEDGED', 'Acknowledged'
    ACTIONED = 'ACTIONED', 'Actioned'
    DISMISSED = 'DISMISSED', 'Dismissed'
    EXPIRED = 'EXPIRED', 'Expired'


class FeedbackOutcome(models.TextChoices):
    HELPED = 'HELPED', 'Helped'
    DID_NOT_HELP = 'DID_NOT_HELP', 'Did not help'
    NOT_TRIED = 'NOT_TRIED', 'Not tried'
    WRONG = 'NOT_APPLICABLE', 'Wrong / Not applicable'


# ============================================================
# ADVISORY TEMPLATE (content library)
# ============================================================

class AdvisoryTemplate(models.Model):
    """
    Reusable, versioned content keyed by (category, trigger_label).
    The rules engine selects templates by trigger labels from inference results.
    Supports multiple languages via AdvisoryTranslation.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=120, unique=True)
    category = models.CharField(max_length=20, choices=AdvisoryCategory.choices)
    trigger_label = models.CharField(
        max_length=120, db_index=True,
        help_text='Inference label this template responds to, e.g. "blight", "aphid".'
    )
    crop = models.CharField(max_length=80, blank=True, db_index=True)
    title = models.CharField(max_length=200)
    body = models.TextField(
        help_text='Markdown supported. Can reference {{crop}}, {{label}}, {{confidence}}.'
    )
    priority = models.CharField(
        max_length=10, choices=AdvisoryPriority.choices, default=AdvisoryPriority.MEDIUM
    )
    severity = models.CharField(
        max_length=10, choices=SeverityLevel.choices, default=SeverityLevel.MODERATE
    )
    min_confidence = models.FloatField(
        default=0.60, validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
        help_text='Template applies only if inference confidence ≥ this value.'
    )
    validity_days = models.PositiveIntegerField(
        default=14, help_text='How long the generated advisory stays valid.'
    )
    actions = models.JSONField(
        default=list, blank=True,
        help_text='Ordered list of step strings: [{"step":1,"text":"..."}]'
    )
    references = models.JSONField(
        default=list, blank=True,
        help_text='Links / citations for the advisory.'
    )
    is_active = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'advisory_template'
        ordering = ['category', 'crop', 'trigger_label']
        indexes = [
            models.Index(fields=['category', 'trigger_label', 'is_active']),
            models.Index(fields=['crop', 'is_active']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['slug', 'version'], name='unique_advisory_template_slug_version'
            ),
        ]

    def __str__(self):
        return f"Template<{self.slug} v{self.version} — {self.trigger_label}>"

    def effective_body(self, language='en'):
        if language == 'en':
            return self.body, self.title
        tr = self.translations.filter(language=language).first()
        if tr:
            return tr.body, tr.title
        return self.body, self.title


class AdvisoryTranslation(models.Model):
    """Localized content for an AdvisoryTemplate (Swahili, Kikuyu, Luo, etc.)."""
    LANGUAGES = [
        ('en', 'English'),
        ('sw', 'Kiswahili'),
        ('ki', 'Kikuyu'),
        ('luo', 'Dholuo'),
        ('kam', 'Kamba'),
        ('luy', 'Luhya'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    template = models.ForeignKey(
        AdvisoryTemplate, on_delete=models.CASCADE, related_name='translations'
    )
    language = models.CharField(max_length=8, choices=LANGUAGES)
    title = models.CharField(max_length=200)
    body = models.TextField()
    actions = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'advisory_translation'
        unique_together = ('template', 'language')

    def __str__(self):
        return f"{self.template.slug} [{self.language}]"


# ============================================================
# ADVISORY (generated, per-submission)
# ============================================================

class Advisory(models.Model):
    """
    A concrete advisory generated for a specific submission.
    One submission can yield multiple advisories (disease + pest + water).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(
        Submission, on_delete=models.CASCADE, related_name='advisories'
    )
    task = models.ForeignKey(
        Task, null=True, blank=True, on_delete=models.SET_NULL, related_name='advisories'
    )
    inference_result = models.ForeignKey(
        InferenceResult, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='advisories'
    )
    template = models.ForeignKey(
        AdvisoryTemplate, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='advisories'
    )

    category = models.CharField(max_length=20, choices=AdvisoryCategory.choices)
    priority = models.CharField(
        max_length=10, choices=AdvisoryPriority.choices, default=AdvisoryPriority.MEDIUM
    )
    severity = models.CharField(
        max_length=10, choices=SeverityLevel.choices, default=SeverityLevel.MODERATE
    )
    confidence_band = models.CharField(
        max_length=12, choices=ConfidenceBand.choices, default=ConfidenceBand.MEDIUM
    )
    status = models.CharField(
        max_length=20, choices=AdvisoryStatus.choices, default=AdvisoryStatus.GENERATED
    )

    crop = models.CharField(max_length=80, blank=True)
    detected_label = models.CharField(max_length=120, blank=True)
    detected_confidence = models.FloatField(null=True, blank=True)

    title = models.CharField(max_length=200)
    body = models.TextField()
    actions = models.JSONField(default=list, blank=True)
    references = models.JSONField(default=list, blank=True)
    language = models.CharField(max_length=8, default='en')

    # Validity window
    valid_from = models.DateTimeField(default=timezone.now)
    valid_until = models.DateTimeField(null=True, blank=True)

    # Delivery + engagement
    delivered_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    actioned_at = models.DateTimeField(null=True, blank=True)
    dismissed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'advisory_advisory'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['submission', 'status']),
            models.Index(fields=['category', 'priority']),
            models.Index(fields=['status', 'valid_until']),
            models.Index(fields=['crop', 'category']),
        ]

    def __str__(self):
        return f"Advisory<{self.category}/{self.detected_label or 'n/a'} — {self.status}>"

    def is_expired(self):
        return bool(self.valid_until and self.valid_until < timezone.now())

    def mark_delivered(self):
        self.status = AdvisoryStatus.DELIVERED
        self.delivered_at = timezone.now()
        self.save(update_fields=['status', 'delivered_at', 'updated_at'])

    def mark_acknowledged(self):
        self.status = AdvisoryStatus.ACKNOWLEDGED
        self.acknowledged_at = timezone.now()
        self.save(update_fields=['status', 'acknowledged_at', 'updated_at'])

    def mark_actioned(self):
        self.status = AdvisoryStatus.ACTIONED
        self.actioned_at = timezone.now()
        self.save(update_fields=['status', 'actioned_at', 'updated_at'])

    def mark_dismissed(self):
        self.status = AdvisoryStatus.DISMISSED
        self.dismissed_at = timezone.now()
        self.save(update_fields=['status', 'dismissed_at', 'updated_at'])


class AdvisoryFeedback(models.Model):
    """Farmer/worker feedback on a generated advisory — closes the loop."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    advisory = models.OneToOneField(
        Advisory, on_delete=models.CASCADE, related_name='feedback'
    )
    submitted_by = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='advisory_feedback'
    )
    outcome = models.CharField(max_length=20, choices=FeedbackOutcome.choices)
    rating = models.PositiveSmallIntegerField(
        null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'advisory_feedback'
        ordering = ['-created_at']

    def __str__(self):
        return f"Feedback<{self.advisory_id} — {self.outcome}>"


# ============================================================
# WEATHER
# ============================================================

class WeatherSource(models.TextChoices):
    OPENWEATHER = 'OPENWEATHER', 'OpenWeather'
    KENYA_MET = 'KENYA_MET', 'Kenya Met Department'
    TOMORROW_IO = 'TOMORROW_IO', 'Tomorrow.io'
    MANUAL = 'MANUAL', 'Manual Entry'
    STUB = 'STUB', 'Stub / Test'


class WeatherSnapshot(models.Model):
    """
    Cached weather for a location+date. Fetched by weather.py; never re-fetched
    within the cache TTL (default 3h).
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    latitude = models.FloatField()
    longitude = models.FloatField()
    county = models.CharField(max_length=120, blank=True, db_index=True)
    ward = models.CharField(max_length=120, blank=True)

    source = models.CharField(
        max_length=20, choices=WeatherSource.choices, default=WeatherSource.STUB
    )
    fetched_at = models.DateTimeField(default=timezone.now)
    forecast_date = models.DateField(db_index=True)

    temp_c_min = models.FloatField(null=True, blank=True)
    temp_c_max = models.FloatField(null=True, blank=True)
    humidity_pct = models.FloatField(null=True, blank=True)
    rainfall_mm = models.FloatField(null=True, blank=True)
    wind_kph = models.FloatField(null=True, blank=True)
    condition = models.CharField(max_length=80, blank=True)

    raw_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'advisory_weather_snapshot'
        ordering = ['-forecast_date', '-fetched_at']
        indexes = [
            models.Index(fields=['county', 'forecast_date']),
            models.Index(fields=['latitude', 'longitude', 'forecast_date']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['latitude', 'longitude', 'forecast_date', 'source'],
                name='unique_weather_per_loc_date_source',
            ),
        ]

    def __str__(self):
        return f"Weather<{self.county or self.latitude:.2f},{self.longitude:.2f} {self.forecast_date}>"


class WeatherAlert(models.Model):
    """
    Derived alert from weather (e.g. heavy rain warning, drought, frost).
    Consumed by risk analysis to raise task priority or issue advisories.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    snapshot = models.ForeignKey(
        WeatherSnapshot, on_delete=models.CASCADE, related_name='alerts'
    )
    alert_type = models.CharField(
        max_length=40,
        choices=[
            ('HEAVY_RAIN', 'Heavy rain'),
            ('DROUGHT', 'Drought / dry spell'),
            ('FROST', 'Frost risk'),
            ('HEAT_STRESS', 'Heat stress'),
            ('WIND', 'High wind'),
            ('HUMIDITY', 'High humidity / fungal risk'),
        ],
    )
    severity = models.CharField(
        max_length=10, choices=SeverityLevel.choices, default=SeverityLevel.MODERATE
    )
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'advisory_weather_alert'
        ordering = ['-created_at']

    def __str__(self):
        return f"Alert<{self.alert_type} {self.severity}>"


# ============================================================
# RISK ASSESSMENT
# ============================================================

class RiskAssessment(models.Model):
    """
    A computed risk score for a (submission/task/farm) context.
    Combines: inference severity + weather alerts + crop stage + history.
    Score 0–100; band derived.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(
        Submission, null=True, blank=True, on_delete=models.CASCADE,
        related_name='risk_assessments'
    )
    task = models.ForeignKey(
        Task, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='risk_assessments'
    )
    county = models.CharField(max_length=120, blank=True, db_index=True)
    ward = models.CharField(max_length=120, blank=True)
    crop = models.CharField(max_length=80, blank=True)

    score = models.FloatField(
        default=0.0, validators=[MinValueValidator(0.0), MaxValueValidator(100.0)]
    )
    severity = models.CharField(
        max_length=10, choices=SeverityLevel.choices, default=SeverityLevel.LOW
    )
    factors = models.JSONField(
        default=dict, blank=True,
        help_text='Breakdown: {"disease": 40, "weather": 25, "history": 10}'
    )
    recommendation = models.TextField(blank=True)
    computed_at = models.DateTimeField(default=timezone.now)
    valid_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'advisory_risk_assessment'
        ordering = ['-computed_at']
        indexes = [
            models.Index(fields=['county', 'crop', 'computed_at']),
            models.Index(fields=['severity']),
        ]

    def __str__(self):
        return f"Risk<{self.county}/{self.crop} {self.score:.1f} — {self.severity}>"

    @staticmethod
    def band_for(score):
        if score >= 80:
            return SeverityLevel.CRITICAL
        if score >= 60:
            return SeverityLevel.SEVERE
        if score >= 35:
            return SeverityLevel.MODERATE
        if score > 0:
            return SeverityLevel.LOW
        return SeverityLevel.NONE


# ============================================================
# GENERATION LOG (audit / deduplication)
# ============================================================

class AdvisoryGenerationRun(models.Model):
    """
    Tracks each rule-engine invocation so we can deduplicate and audit
    exactly which templates triggered and why.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(
        Submission, on_delete=models.CASCADE, related_name='advisory_runs'
    )
    inference_result = models.ForeignKey(
        InferenceResult, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='advisory_runs'
    )
    triggered_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    rules_evaluated = models.JSONField(
        default=list, blank=True,
        help_text='[{"template":"blight_maize_v1","matched":true,"reason":"..."}]'
    )
    duration_ms = models.PositiveIntegerField(default=0)
    run_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'advisory_generation_run'
        ordering = ['-run_at']

    def __str__(self):
        return f"Run<{self.submission_id} @ {self.run_at:%Y-%m-%d %H:%M}>"