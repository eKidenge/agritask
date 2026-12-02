"""
Shared abstract models. Every app that wants a UUID PK, audit
timestamps, or soft delete inherits from `BaseModel` (or `SoftDeleteModel`).

All classes are `abstract = True`, so this file has no migrations —
it just provides fields to other apps' models.
"""
import uuid

from django.db import models
from django.utils import timezone


class BaseModel(models.Model):
    """
    The project-wide base model.

    Provides:
      - UUID primary key (`id`)
      - `created_at` (set on insert)
      - `updated_at` (set on every save)

    Concrete subclasses get these for free.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ['-created_at']


class SoftDeleteQuerySet(models.QuerySet):
    def alive(self):
        return self.filter(deleted_at__isnull=True)

    def dead(self):
        return self.filter(deleted_at__isnull=False)


class SoftDeleteModel(models.Model):
    """
    Optional mixin: adds `deleted_at` and `deleted_by_id` and a custom
    manager. Inherit from this *alongside* BaseModel if you want
    soft-delete semantics on a specific model.
    """
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_id = models.UUIDField(null=True, blank=True)

    objects = SoftDeleteQuerySet.as_manager()

    class Meta:
        abstract = True

    def soft_delete(self, *, by=None):
        self.deleted_at = timezone.now()
        self.deleted_by_id = getattr(by, 'id', None)
        self.save(update_fields=['deleted_at', 'deleted_by_id'])

    def restore(self):
        self.deleted_at = None
        self.deleted_by_id = None
        self.save(update_fields=['deleted_at', 'deleted_by_id'])


class TimestampedModel(models.Model):
    """For models that already have their own PK but want timestamps."""
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ChoicesMixin:
    """Handy mixin: `MyChoices.as_choices()` → `[{value, label}, ...]`."""

    @classmethod
    def as_choices(cls):
        return [{'value': v, 'label': l} for v, l in cls.choices]