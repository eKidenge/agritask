"""
Agriculture domain primitives:
  - Crop          : canonical crop catalog (Maize, Beans, …)
  - Season        : named growing season per county / crop
  - Location      : canonical county/sub-county/ward lookup
  - Observation   : field-level observation event (pest/disease/weather)
All keyed by stable slugs so external data can be imported idempotently.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class Crop(BaseModel):
    """Canonical crop in the platform catalog."""
    class Category(models.TextChoices):
        CEREAL = 'CEREAL', 'Cereal'
        LEGUME = 'LEGUME', 'Legume'
        VEGETABLE = 'VEGETABLE', 'Vegetable'
        FRUIT = 'FRUIT', 'Fruit'
        TUBER = 'TUBER', 'Tuber'
        CASH = 'CASH', 'Cash Crop'
        FODDER = 'FODDER', 'Fodder'

    slug = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=120)
    scientific_name = models.CharField(max_length=200, blank=True)
    category = models.CharField(max_length=20, choices=Category.choices)
    common_varieties = models.JSONField(default=list, blank=True)
    growing_days_min = models.PositiveSmallIntegerField(default=0)
    growing_days_max = models.PositiveSmallIntegerField(default=0)
    suitable_counties = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'agri_crop'
        ordering = ['name']
        indexes = [
            models.Index(fields=['category', 'is_active']),
        ]

    def __str__(self):
        return self.name


class Location(BaseModel):
    """
    Canonical location lookup. One row per (county, sub_county, ward).
    Referenced by farms and observations; kept distinct from FarmerProfile
    free-text fields so analytics can join cleanly.
    """
    county = models.CharField(max_length=60, db_index=True)
    sub_county = models.CharField(max_length=60, blank=True)
    ward = models.CharField(max_length=60, blank=True)
    county_code = models.CharField(max_length=10, blank=True)
    latitude = models.DecimalField(max_digits=10, decimal_places=7,
                                   null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7,
                                    null=True, blank=True)
    agro_ecological_zone = models.CharField(max_length=60, blank=True)

    class Meta:
        db_table = 'agri_location'
        ordering = ['county', 'sub_county', 'ward']
        constraints = [
            models.UniqueConstraint(
                fields=['county', 'sub_county', 'ward'],
                name='unique_location_path',
            ),
        ]

    def __str__(self):
        parts = [self.county]
        if self.sub_county:
            parts.append(self.sub_county)
        if self.ward:
            parts.append(self.ward)
        return ' / '.join(parts)


class Season(BaseModel):
    """
    A named growing season. Distinct from `submitted_at` on submissions —
    Season is what the farmer/agronomist refers to ("Long Rains 2026").
    """
    class Kind(models.TextChoices):
        LONG_RAINS = 'LR', 'Long Rains'
        SHORT_RAINS = 'SR', 'Short Rains'
        DRY = 'DRY', 'Dry Season'
        IRRIGATED = 'IRR', 'Irrigated'

    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=5, choices=Kind.choices)
    starts_on = models.DateField()
    ends_on = models.DateField()
    counties = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'agri_season'
        ordering = ['-starts_on']
        indexes = [models.Index(fields=['kind', 'is_active'])]
        constraints = [
            models.UniqueConstraint(
                fields=['name', 'starts_on'], name='unique_season_name_start',
            ),
        ]

    def __str__(self):
        return f'{self.name} ({self.get_kind_display()})'


class Observation(BaseModel):
    """
    A field-level observation event: pest sighting, disease symptom,
    weather reading, soil sample, etc. Distinct from a Submission
    (which is a task answer) — Observation is domain data.

    `reported_by` may be a farmer, worker, or agronomist.
    """
    class Type(models.TextChoices):
        PEST = 'PEST', 'Pest Sighting'
        DISEASE = 'DISEASE', 'Disease Symptom'
        WEATHER = 'WEATHER', 'Weather Reading'
        SOIL = 'SOIL', 'Soil Sample'
        GROWTH = 'GROWTH', 'Growth Stage'
        OTHER = 'OTHER', 'Other'

    class Severity(models.TextChoices):
        LOW = 'LOW', 'Low'
        MODERATE = 'MODERATE', 'Moderate'
        HIGH = 'HIGH', 'High'
        CRITICAL = 'CRITICAL', 'Critical'

    observation_type = models.CharField(max_length=10, choices=Type.choices)
    severity = models.CharField(
        max_length=10, choices=Severity.choices, default=Severity.MODERATE,
    )

    crop = models.ForeignKey(
        Crop, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='observations',
    )
    season = models.ForeignKey(
        Season, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='observations',
    )
    location = models.ForeignKey(
        Location, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='observations',
    )

    farm = models.ForeignKey(
        'farmers.Farm', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='observations',
    )

    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='observations',
    )

    observed_at = models.DateTimeField()

    latitude = models.DecimalField(max_digits=10, decimal_places=7,
                                   null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7,
                                    null=True, blank=True)

    description = models.TextField(blank=True)
    attachments = models.JSONField(
        default=list, blank=True,
        help_text='List of {url, kind} dicts.',
    )
    meta = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = 'agri_observation'
        ordering = ['-observed_at']
        indexes = [
            models.Index(fields=['observation_type', 'severity']),
            models.Index(fields=['crop', 'observed_at']),
            models.Index(fields=['location', 'observed_at']),
        ]

    def __str__(self):
        return f'Observation<{self.get_observation_type_display()} @ {self.observed_at:%Y-%m-%d}>'