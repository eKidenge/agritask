"""
Tests for apps.analytics.reports — named report generation.

A report run must:
  - read only from DailyMetric (no raw table scans)
  - persist its payload into ReportRun
  - honour metric_keys, dimension, include_trend in the spec
"""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.analytics import reports, services
from apps.analytics.models import (
    DailyMetric, ReportDefinition, ReportRun,
    MetricKey, Dimension, MetricUnit, EntitySnapshot, EntityType,
)


class _Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            phone='+254722000001', password='x',
            role='ADMIN', is_staff=True,
        )
        # Seed a few daily metrics directly (reports read DailyMetric only)
        today = timezone.localdate()
        for i in range(3):
            d = today - timedelta(days=i)
            DailyMetric.objects.create(
                metric_key=MetricKey.ESCROW_FUNDED_KES, metric_date=d,
                dimension_type=Dimension.GLOBAL, dimension_id='',
                value=Decimal('1000.00'), unit=MetricUnit.KES,
            )
            DailyMetric.objects.create(
                metric_key=MetricKey.PAYOUTS_PAID_KES, metric_date=d,
                dimension_type=Dimension.GLOBAL, dimension_id='',
                value=Decimal('900.00'), unit=MetricUnit.KES,
            )
            DailyMetric.objects.create(
                metric_key=MetricKey.FEES_COLLECTED_KES, metric_date=d,
                dimension_type=Dimension.GLOBAL, dimension_id='',
                value=Decimal('100.00'), unit=MetricUnit.KES,
            )


class RunReportTests(_Base):
    def test_run_sums_and_persists(self):
        defn = ReportDefinition.objects.create(
            name='Money',
            spec={
                'metric_keys': [
                    MetricKey.ESCROW_FUNDED_KES,
                    MetricKey.PAYOUTS_PAID_KES,
                ],
            },
        )
        today = timezone.localdate()
        run = reports.run_report(
            defn, today - timedelta(days=2), today, user=self.admin,
        )
        self.assertIsInstance(run, ReportRun)
        self.assertEqual(run.definition_id, defn.id)
        self.assertEqual(run.ran_by, self.admin)

        by_key = {m['metric']: m['total'] for m in run.payload['metrics']}
        self.assertEqual(by_key[MetricKey.ESCROW_FUNDED_KES], 3000.0)
        self.assertEqual(by_key[MetricKey.PAYOUTS_PAID_KES], 2700.0)

    def test_include_trend_adds_series(self):
        defn = ReportDefinition.objects.create(
            name='Fees w/ trend',
            spec={
                'metric_keys': [MetricKey.FEES_COLLECTED_KES],
                'include_trend': True,
            },
        )
        today = timezone.localdate()
        run = reports.run_report(defn, today - timedelta(days=2), today)
        self.assertIn(MetricKey.FEES_COLLECTED_KES, run.payload['trends'])
        series = run.payload['trends'][MetricKey.FEES_COLLECTED_KES]
        self.assertEqual(len(series), 3)
        self.assertEqual(sum(p['value'] for p in series), 300.0)

    def test_dimension_filter_respected(self):
        # Seed a per-category metric that must NOT appear in GLOBAL report
        today = timezone.localdate()
        DailyMetric.objects.create(
            metric_key=MetricKey.TASKS_CREATED, metric_date=today,
            dimension_type=Dimension.TASK_CATEGORY, dimension_id='scout',
            value=Decimal('7.00'), unit=MetricUnit.COUNT,
        )
        DailyMetric.objects.create(
            metric_key=MetricKey.TASKS_CREATED, metric_date=today,
            dimension_type=Dimension.GLOBAL, dimension_id='',
            value=Decimal('3.00'), unit=MetricUnit.COUNT,
        )
        defn = ReportDefinition.objects.create(
            name='Tasks',
            spec={'metric_keys': [MetricKey.TASKS_CREATED]},
        )
        run = reports.run_report(defn, today, today)
        row = next(m for m in run.payload['metrics']
                   if m['metric'] == MetricKey.TASKS_CREATED)
        self.assertEqual(row['total'], 3.0)

    def test_default_metric_keys_used_when_spec_omits_them(self):
        defn = ReportDefinition.objects.create(name='Everything', spec={})
        today = timezone.localdate()
        run = reports.run_report(defn, today - timedelta(days=1), today)
        self.assertGreater(len(run.payload['metrics']), 1)


class SeedReportsTests(TestCase):
    def test_seed_is_idempotent(self):
        a = reports.seed_default_reports()
        b = reports.seed_default_reports()
        self.assertEqual(len(a), len(b))
        self.assertEqual(
            ReportDefinition.objects.count(), len(a),
            'seed must not create duplicates',
        )

    def test_seeded_names_present(self):
        reports.seed_default_reports()
        names = set(ReportDefinition.objects.values_list('name', flat=True))
        self.assertIn('Monthly Money Flow', names)
        self.assertIn('Task Throughput', names)
        self.assertIn('Notifications Health', names)