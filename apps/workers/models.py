import uuid
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone

from apps.accounts.models import User


class WorkerProfile(models.Model):
    """
    Role-specific profile for WORKER users.
    One-to-one with User; a user can be both FARMER and WORKER
    by having both a FarmerProfile and a WorkerProfile.
    """
    VERIFICATION_CHOICES = [
        ('unverified', 'Unverified'),
        ('pending', 'Pending'),
        ('verified', 'Verified'),
        ('rejected', 'Rejected'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='worker_profile'
    )
    bio = models.TextField(blank=True)
    village = models.CharField(max_length=120, blank=True)
    ward = models.CharField(max_length=120, blank=True)
    county = models.CharField(max_length=120, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    # Trust / verification
    verification_status = models.CharField(
        max_length=20, choices=VERIFICATION_CHOICES, default='unverified'
    )
    national_id_number = models.CharField(max_length=20, blank=True)
    photo = models.ImageField(upload_to='worker_photos/', blank=True, null=True)

    # Availability
    is_available = models.BooleanField(default=True)
    max_concurrent_tasks = models.PositiveIntegerField(default=3)

    # Aggregate rating (denormalized for fast reads; recomputed by WorkerRating)
    rating_avg = models.FloatField(default=0.0)
    rating_count = models.PositiveIntegerField(default=0)

    # Stats (denormalized)
    tasks_completed = models.PositiveIntegerField(default=0)
    tasks_rejected = models.PositiveIntegerField(default=0)
    total_earned_kes = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'workers_worker_profile'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['verification_status']),
            models.Index(fields=['county', 'ward']),
            models.Index(fields=['is_available']),
        ]

    def __str__(self):
        return f"WorkerProfile<{self.user.phone}>"

    def recalculate_rating(self):
        """Recompute denormalized rating from WorkerRating rows."""
        agg = self.ratings.aggregate(
            avg=models.Avg('score'),
            count=models.Count('id'),
        )
        self.rating_avg = round(agg['avg'] or 0.0, 2)
        self.rating_count = agg['count'] or 0
        self.save(update_fields=['rating_avg', 'rating_count'])


class SkillCategory(models.TextChoices):
    CROP_SCOUTING = 'CROP_SCOUTING', 'Crop Scouting'
    IMAGE_CAPTURE = 'IMAGE_CAPTURE', 'Image Capture'
    AUDIO_RECORDING = 'AUDIO_RECORDING', 'Audio Recording'
    GPS_SURVEY = 'GPS_SURVEY', 'GPS Survey'
    SOIL_SAMPLING = 'SOIL_SAMPLING', 'Soil Sampling'
    PEST_IDENTIFICATION = 'PEST_IDENTIFICATION', 'Pest Identification'
    DISEASE_IDENTIFICATION = 'DISEASE_IDENTIFICATION', 'Disease Identification'


class WorkerSkill(models.Model):
    """A skill a worker claims; self-declared or verified via task performance."""
    PROFICIENCY_CHOICES = [
        ('beginner', 'Beginner'),
        ('intermediate', 'Intermediate'),
        ('expert', 'Expert'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    worker = models.ForeignKey(
        WorkerProfile, on_delete=models.CASCADE, related_name='skills'
    )
    category = models.CharField(max_length=40, choices=SkillCategory.choices)
    proficiency = models.CharField(
        max_length=20, choices=PROFICIENCY_CHOICES, default='beginner'
    )
    is_verified = models.BooleanField(default=False)
    years_experience = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'workers_worker_skill'
        unique_together = ('worker', 'category')
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.worker.user.phone} — {self.category} ({self.proficiency})"


class WorkerRating(models.Model):
    """
    A rating given to a worker after a task.
    `rater` can be a FARMER, ORGANIZATION, or FIELD_SUPERVISOR.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    worker = models.ForeignKey(
        WorkerProfile, on_delete=models.CASCADE, related_name='ratings'
    )
    rater = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='ratings_given'
    )
    task_id = models.UUIDField(null=True, blank=True)  # loosely couples to tasks app
    score = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'workers_worker_rating'
        unique_together = ('worker', 'rater', 'task_id')
        ordering = ['-created_at']
        indexes = [models.Index(fields=['worker', 'score'])]

    def __str__(self):
        return f"{self.worker.user.phone} ★{self.score} by {self.rater.phone}"


class WorkerAvailability(models.Model):
    """Weekly recurring availability slots for a worker."""
    DAY_CHOICES = [
        (0, 'Monday'), (1, 'Tuesday'), (2, 'Wednesday'),
        (3, 'Thursday'), (4, 'Friday'), (5, 'Saturday'), (6, 'Sunday'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    worker = models.ForeignKey(
        WorkerProfile, on_delete=models.CASCADE, related_name='availability_slots'
    )
    day_of_week = models.PositiveSmallIntegerField(choices=DAY_CHOICES)
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'workers_worker_availability'
        unique_together = ('worker', 'day_of_week', 'start_time', 'end_time')
        ordering = ['day_of_week', 'start_time']

    def __str__(self):
        return f"{self.worker.user.phone} — {self.get_day_of_week_display()} {self.start_time}-{self.end_time}"