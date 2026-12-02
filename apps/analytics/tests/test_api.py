"""
End-to-end API tests for /analytics/*.
Uses force_authenticate to skip JWT plumbing.
"""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.analytics.models import (
    DailyMetric, ReportDefinition, MetricKey, Dimension, MetricUnit,
)


class _Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            phone='+254766000001', password='x', role='FARMER',
        )
        self.admin = User.objects.create_user(
            phone='+254766000002', password='x',
            role='ADMIN', is_staff=True, is_admin_role=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def _auth(self, user):
        self.client.force_authenticate(user)


class TrendApiTests(_Base):
    def test_returns_series(self):
        today = timezone.localdate()
        DailyMetric.objects.create(
            metric_key=MetricKey.TASKS_CREATED, metric_date=today,
            dimension_type=Dimension.GLOBAL, dimension_id='',
            value=Decimal('5'), unit=MetricUnit.COUNT,
        )
        r = self.client.get('/api/v1/analytics/trend/',
                            {'metric': MetricKey.TASKS_CREATED, 'days': 7})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data['series']), 7)

    def test_unknown_metric_400(self):
        r = self.client.get('/api/v1/analytics/trend/', {'metric': 'nope'})
        self.assertEqual(r.status_code, 400)


class TotalsApiTests(_Base):
    def test_all_globals(self):
        today = timezone.localdate()
        DailyMetric.objects.create(
            metric_key=MetricKey.TASKS_CREATED, metric_date=today,
            dimension_type=Dimension.GLOBAL, dimension_id='',
            value=Decimal('2'), unit=MetricUnit.COUNT,
        )
        r = self.client.get('/api/v1/analytics/totals/', {
            'start': (today - timedelta(days=1)).isoformat(),
            'end': today.isoformat(),
        })
        self.assertEqual(r.status_code, 200)
        self.assertIn(MetricKey.TASKS_CREATED, [row['metric'] for row in r.data])


class AdminOverviewApiTests(_Base):
    def test_requires_admin(self):
        r = self.client.get('/api/v1/analytics/dashboards/admin/')
        self.assertEqual(r.status_code, 403)

    def test_admin_ok(self):
        self._auth(self.admin)
        r = self.client.get('/api/v1/analytics/dashboards/admin/')
        self.assertEqual(r.status_code, 200)
        self.assertIn('kpis', r.data)


class BackfillApiTests(_Base):
    def test_requires_admin(self):
        r = self.client.post('/api/v1/analytics/admin/backfill/', {}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_admin_backfill_writes_rows(self):
        self._auth(self.admin)
        today = timezone.localdate()
        r = self.client.post(
            '/api/v1/analytics/admin/backfill/',
            {'start': (today - timedelta(days=2)).isoformat(),
             'end': today.isoformat()},
            format='json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn('rows_written', r.data)


class ReportApiTests(_Base):
    def test_create_definition_and_run(self):
        self._auth(self.admin)
        r = self.client.post(
            '/api/v1/analytics/reports/',
            {'name': 'Monthly',
             'spec': {'metric_keys': [MetricKey.TASKS_CREATED]}},
            format='json',
        )
        self.assertEqual(r.status_code, 201)
        def_id = r.data['id']

        today = timezone.localdate()
        r2 = self.client.post(
            '/api/v1/analytics/reports/run/',
            {'definition': def_id,
             'period_start': (today - timedelta(days=1)).isoformat(),
             'period_end': today.isoformat()},
            format='json',
        )
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r2.data['definition'], def_id)
        self.assertIn('metrics', r2.data['payload'])