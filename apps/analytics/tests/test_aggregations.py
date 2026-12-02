"""
Tests for apps.analytics.aggregations — trend, total, all_globals, top_categories.
"""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.analytics import aggregations
from apps.analytics.models import (
    DailyMetric, MetricKey, Dimension, MetricUnit,
)


def _seed(key, day, value, dim=Dimension.GLOBAL, dim_id='', unit=MetricUnit.COUNT):
    DailyMetric.objects.create(
        metric_key=key, metric_date=day, dimension_type=dim,
        dimension_id=dim_id, value=Decimal(str(value)), unit=unit,
    )


class TrendTests(TestCase):
    def test_trend_returns_full_series_with_zeros(self):
        today = timezone.localdate()
        _seed(MetricKey.TASKS_CREATED, today, 5)
        series = aggregations.trend(MetricKey.TASKS_CREATED, days=3)
        self.assertEqual(len(series), 3)
        self.assertEqual(series[-1]['value'], 5.0)
        self.assertEqual(series[0]['value'], 0.0)   # gap filled with zero


class TotalTests(TestCase):
    def test_total_sums_range(self):
        today = timezone.localdate()
        _seed(MetricKey.ESCROW_FUNDED_KES, today, 100,
              unit=MetricUnit.KES)
        _seed(MetricKey.ESCROW_FUNDED_KES, today - timedelta(days=1), 250,
              unit=MetricUnit.KES)
        total = aggregations.total(
            MetricKey.ESCROW_FUNDED_KES,
            today - timedelta(days=1), today,
        )
        self.assertEqual(total, 350.0)

    def test_total_ignores_out_of_range(self):
        today = timezone.localdate()
        _seed(MetricKey.ESCROW_FUNDED_KES, today - timedelta(days=10), 9999,
              unit=MetricUnit.KES)
        total = aggregations.total(
            MetricKey.ESCROW_FUNDED_KES, today, today,
        )
        self.assertEqual(total, 0.0)


class TopCategoriesTests(TestCase):
    def test_orders_by_total_desc(self):
        today = timezone.localdate()
        _seed(MetricKey.TASKS_CREATED, today, 3,
              dim=Dimension.TASK_CATEGORY, dim_id='scout')
        _seed(MetricKey.TASKS_CREATED, today, 7,
              dim=Dimension.TASK_CATEGORY, dim_id='harvest')
        rows = aggregations.top_categories(limit=5, days=7)
        self.assertEqual(rows[0]['category'], 'harvest')
        self.assertEqual(rows[0]['tasks'], 7.0)
        self.assertEqual(rows[1]['category'], 'scout')


class AllGlobalsTests(TestCase):
    def test_returns_one_row_per_metric(self):
        today = timezone.localdate()
        _seed(MetricKey.TASKS_CREATED, today, 1)
        _seed(MetricKey.TASKS_CREATED, today, 2)
        rows = aggregations.all_globals(today, today)
        by_key = {r['metric']: r['value'] for r in rows}
        self.assertEqual(by_key[MetricKey.TASKS_CREATED], 3.0)