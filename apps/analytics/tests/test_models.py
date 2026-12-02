"""
Model sanity — constraints and enums.
"""
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from django.db import IntegrityError

from apps.analytics.models import (
    DailyMetric, EntitySnapshot, EntityType, MetricKey, Dimension, MetricUnit,
    ReportDefinition,
)


class DailyMetricConstraintTests(TestCase):
    def test_unique_per_key_date_dim(self):
        today = timezone.localdate()
        DailyMetric.objects.create(
            metric_key=MetricKey.TASKS_CREATED, metric_date=today,
            dimension_type=Dimension.GLOBAL, dimension_id='',
            value=Decimal('1'), unit=MetricUnit.COUNT,
        )
        with self.assertRaises(IntegrityError):
            DailyMetric.objects.create(
                metric_key=MetricKey.TASKS_CREATED, metric_date=today,
                dimension_type=Dimension.GLOBAL, dimension_id='',
                value=Decimal('2'), unit=MetricUnit.COUNT,
            )


class EntitySnapshotConstraintTests(TestCase):
    def test_unique_per_type_id(self):
        EntitySnapshot.objects.create(
            entity_type=EntityType.WORKER, entity_id='abc',
        )
        with self.assertRaises(IntegrityError):
            EntitySnapshot.objects.create(
                entity_type=EntityType.WORKER, entity_id='abc',
            )


class ReportDefinitionTests(TestCase):
    def test_unique_name(self):
        ReportDefinition.objects.create(name='Money')
        with self.assertRaises(IntegrityError):
            ReportDefinition.objects.create(name='Money')