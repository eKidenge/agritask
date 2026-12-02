import uuid
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator

from apps.accounts.models import User
from apps.workers.models import WorkerProfile


class TaskCategory(models.Model):
    """High-level grouping: crop scouting, pest survey, soil sampling, etc."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.TextField(blank=True)
    icon = models.CharField(max_length=60, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'tasks_task_category'
        ordering = ['name']
        verbose_name_plural = 'Task categories'

    def __str__(self):
        return self.name


class TaskStatus(models.TextChoices):
    DRAFT = 'DRAFT', 'Draft'
    PUBLISHED = 'PUBLISHED', 'Published'
    AVAILABLE = 'AVAILABLE', 'Available'
    ASSIGNED = 'ASSIGNED', 'Assigned'
    IN_PROGRESS = 'IN_PROGRESS', 'In Progress'
    SUBMITTED = 'SUBMITTED', 'Submitted'
    UNDER_REVIEW = 'UNDER_REVIEW', 'Under Review'
    REJECTED = 'REJECTED', 'Rejected'
    APPROVED = 'APPROVED', 'Approved'
    PAYMENT_PENDING = 'PAYMENT_PENDING', 'Payment Pending'
    PAID = 'PAID', 'Paid'
    COMPLETED = 'COMPLETED', 'Completed'
    CANCELLED = 'CANCELLED', 'Cancelled'


# Legal transitions. Views enforce this; model.validate_transition() checks too.
ALLOWED_TRANSITIONS = {
    TaskStatus.DRAFT: {TaskStatus.PUBLISHED, TaskStatus.CANCELLED},
    TaskStatus.PUBLISHED: {TaskStatus.AVAILABLE, TaskStatus.CANCELLED},
    TaskStatus.AVAILABLE: {TaskStatus.ASSIGNED, TaskStatus.CANCELLED},
    TaskStatus.ASSIGNED: {TaskStatus.IN_PROGRESS, TaskStatus.AVAILABLE, TaskStatus.CANCELLED},
    TaskStatus.IN_PROGRESS: {TaskStatus.SUBMITTED, TaskStatus.CANCELLED},
    TaskStatus.SUBMITTED: {TaskStatus.UNDER_REVIEW},
    TaskStatus.UNDER_REVIEW: {TaskStatus.APPROVED, TaskStatus.REJECTED},
    TaskStatus.REJECTED: {TaskStatus.AVAILABLE, TaskStatus.CANCELLED},
    TaskStatus.APPROVED: {TaskStatus.PAYMENT_PENDING},
    TaskStatus.PAYMENT_PENDING: {TaskStatus.PAID},
    TaskStatus.PAID: {TaskStatus.COMPLETED},
    TaskStatus.COMPLETED: set(),
    TaskStatus.CANCELLED: set(),
}


class TaskPriority(models.TextChoices):
    LOW = 'LOW', 'Low'
    NORMAL = 'NORMAL', 'Normal'
    HIGH = 'HIGH', 'High'
    URGENT = 'URGENT', 'Urgent'


class Task(models.Model):
    """
    A micro-task posted by a FARMER or ORGANIZATION.
    Lifecycle enforced by transition methods below.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(
        TaskCategory, on_delete=models.PROTECT, related_name='tasks'
    )
    created_by = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='tasks_created'
    )

    # Location
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    county = models.CharField(max_length=120, blank=True)
    ward = models.CharField(max_length=120, blank=True)
    village = models.CharField(max_length=120, blank=True)
    geofence_radius_m = models.PositiveIntegerField(default=500)

    # Reward & effort
    reward_kes = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(0)]
    )
    estimated_minutes = models.PositiveIntegerField(default=15)
    priority = models.CharField(
        max_length=10, choices=TaskPriority.choices, default=TaskPriority.NORMAL
    )

    # Scheduling
    available_from = models.DateTimeField(default=timezone.now)
    due_at = models.DateTimeField(null=True, blank=True)

    # Status
    status = models.CharField(
        max_length=20, choices=TaskStatus.choices, default=TaskStatus.DRAFT
    )
    rejection_reason = models.TextField(blank=True)

    # Assignment
    assigned_to = models.ForeignKey(
        WorkerProfile, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='assigned_tasks',
    )
    assigned_at = models.DateTimeField(null=True, blank=True)

    # Timestamps per lifecycle stage
    published_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'tasks_task'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'priority']),
            models.Index(fields=['category', 'status']),
            models.Index(fields=['county', 'status']),
            models.Index(fields=['assigned_to', 'status']),
            models.Index(fields=['available_from']),
        ]

    def __str__(self):
        return f"Task<{self.title} — {self.status}>"

    # ---------- Transition helpers ----------
    def can_transition_to(self, new_status):
        return new_status in ALLOWED_TRANSITIONS.get(self.status, set())

    def transition_to(self, new_status, *, actor=None, reason=''):
        """Move to new_status if legal; stamp timestamps."""
        if not self.can_transition_to(new_status):
            raise ValueError(
                f"Illegal transition {self.status} → {new_status}"
            )
        now = timezone.now()
        self.status = new_status
        if new_status == TaskStatus.PUBLISHED:
            self.published_at = now
        elif new_status == TaskStatus.IN_PROGRESS:
            self.started_at = now
        elif new_status == TaskStatus.SUBMITTED:
            self.submitted_at = now
        elif new_status == TaskStatus.UNDER_REVIEW:
            self.reviewed_at = now
        elif new_status == TaskStatus.APPROVED:
            self.approved_at = now
        elif new_status == TaskStatus.PAID:
            self.paid_at = now
        elif new_status == TaskStatus.COMPLETED:
            self.completed_at = now
        elif new_status == TaskStatus.REJECTED:
            self.rejection_reason = reason or self.rejection_reason
        self.save()
        return self

    def assign(self, worker, actor=None):
        if self.status not in (TaskStatus.AVAILABLE, TaskStatus.REJECTED):
            raise ValueError(f"Cannot assign task in status {self.status}")
        if worker is None:
            raise ValueError("Worker required")
        self.assigned_to = worker
        self.assigned_at = timezone.now()
        self.status = TaskStatus.ASSIGNED
        self.save()
        return self


class TaskRequirement(models.Model):
    """
    Optional constraints for a task (e.g. must have skill X, min rating, county).
    Views enforce these; stored here so the model is future-proof.
    """
    REQUIREMENT_TYPE_CHOICES = [
        ('skill', 'Skill'),
        ('min_rating', 'Minimum rating'),
        ('county', 'County'),
        ('max_distance_km', 'Max distance (km)'),
        ('language', 'Language'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(
        Task, on_delete=models.CASCADE, related_name='requirements'
    )
    requirement_type = models.CharField(max_length=30, choices=REQUIREMENT_TYPE_CHOICES)
    value = models.CharField(max_length=200)
    is_mandatory = models.BooleanField(default=True)

    class Meta:
        db_table = 'tasks_task_requirement'
        unique_together = ('task', 'requirement_type', 'value')

    def __str__(self):
        return f"{self.task_id}: {self.requirement_type}={self.value}"


class TaskAssignment(models.Model):
    """
    History log of who was assigned to a task and when.
    A task can be reassigned after rejection — keep an audit trail.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(
        Task, on_delete=models.CASCADE, related_name='assignment_history'
    )
    worker = models.ForeignKey(
        WorkerProfile, on_delete=models.CASCADE, related_name='assignment_history'
    )
    assigned_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='assignments_made',
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    unassigned_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        db_table = 'tasks_task_assignment'
        ordering = ['-assigned_at']
        indexes = [models.Index(fields=['task', 'worker'])]

    def __str__(self):
        return f"{self.task_id} → {self.worker_id}"