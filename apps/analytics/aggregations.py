"""
Read-side aggregates used by dashboards and reports.
All functions take plain args and return plain dicts/lists.
"""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from .models import DailyMetric, MetricKey, Dimension


def trend(metric_key, days=30, dimension_type=Dimension.GLOBAL, dimension_id=''):
    end = timezone.localdate()
    start = end - timedelta(days=days - 1)
    rows = DailyMetric.objects.filter(
        metric_key=metric_key, metric_date__gte=start, metric_date__lte=end,
        dimension_type=dimension_type, dimension_id=dimension_id,
    ).order_by('metric_date')
    by_date = {r.metric_date: r.value for r in rows}
    return [
        {'date': (start + timedelta(days=i)).isoformat(),
         'value': float(by_date.get(start + timedelta(days=i), 0))}
        for i in range(days)
    ]


def total(metric_key, start, end, dimension_type=Dimension.GLOBAL, dimension_id=''):
    v = DailyMetric.objects.filter(
        metric_key=metric_key, metric_date__gte=start, metric_date__lte=end,
        dimension_type=dimension_type, dimension_id=dimension_id,
    ).aggregate(s=Sum('value'))['s']
    return float(v or 0)


def all_globals(start, end):
    rows = (
        DailyMetric.objects.filter(
            metric_date__gte=start, metric_date__lte=end,
            dimension_type=Dimension.GLOBAL,
        ).values('metric_key', 'unit').annotate(total=Sum('value'))
         .order_by('metric_key')
    )
    return [
        {'metric': r['metric_key'], 'unit': r['unit'], 'value': float(r['total'] or 0)}
        for r in rows
    ]


def top_categories(limit=10, days=30):
    end = timezone.localdate()
    start = end - timedelta(days=days - 1)
    rows = (
        DailyMetric.objects.filter(
            metric_key=MetricKey.TASKS_CREATED,
            dimension_type=Dimension.TASK_CATEGORY,
            metric_date__gte=start, metric_date__lte=end,
        ).values('dimension_id').annotate(total=Sum('value'))
         .order_by('-total')[:limit]
    )
    return [{'category': r['dimension_id'] or '(none)', 'tasks': float(r['total'])}
            for r in rows]