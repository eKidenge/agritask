"""
Tests for apps.analytics.dashboards — admin/worker/farmer payloads.
"""
from decimal import Decimal

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.workers.models import WorkerProfile

from apps.analytics import dashboards, services
from apps.analytics.models import (
    DailyMetric, EntitySnapshot, EntityType,
    MetricKey, Dimension, MetricUnit,
)


class AdminOverviewTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        for key, unit, val in [
            (MetricKey.TASKS_CREATED, MetricUnit.COUNT, 3),
            (MetricKey.ESCROW_FUNDED_KES, MetricUnit.KES, 1000),
            (MetricKey.PAYOUTS_PAID_KES, MetricUnit.KES, 900),
            (MetricKey.FEES_COLLECTED_KES, MetricUnit.KES, 100),
        ]:
            DailyMetric.objects.create(
                metric_key=key, metric_date=self.today,
                dimension_type=Dimension.GLOBAL, dimension_id='',
                value=Decimal(str(val)), unit=unit,
            )

    def test_overview_shape_and_kpis(self):
        payload = dashboards.admin_overview(days=7)
        self.assertIn('kpis', payload)
        self.assertIn('trends', payload)
        self.assertIn('top_categories', payload)
        self.assertIn('top_workers', payload)
        self.assertIn('top_farmers', payload)
        self.assertEqual(payload['kpis']['tasks_created'], 3.0)
        self.assertEqual(payload['kpis']['fees_collected_kes'], 100.0)

    def test_trends_have_full_series(self):
        payload = dashboards.admin_overview(days=7)
        self.assertEqual(len(payload['trends']['tasks_created']), 7)


class WorkerSummaryTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            phone='+254744000001', password='x', role='WORKER',
        )
        self.wp = WorkerProfile.objects.create(user=self.user)

    def test_returns_snapshot_refreshing_if_missing(self):
        payload = dashboards.worker_summary(self.wp.id)
        self.assertIn('tasks_total', payload)
        self.assertIn('net_kes', payload)
        self.assertTrue(
            EntitySnapshot.objects.filter(
                entity_type=EntityType.WORKER, entity_id=str(self.wp.id),
            ).exists()
        )


class FarmerSummaryTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            phone='+254755000001', password='x', role='FARMER',
        )

    def test_returns_snapshot_refreshing_if_missing(self):
        payload = dashboards.farmer_summary(self.user.id)
        self.assertIn('tasks_total', payload)
        self.assertIn('gross_kes', payload)
        self.assertTrue(
            EntitySnapshot.objects.filter(
                entity_type=EntityType.FARMER, entity_id=str(self.user.id),
            ).exists()
        )