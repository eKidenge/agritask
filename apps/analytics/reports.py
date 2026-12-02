"""
Named reports: run and store. Reports read from DailyMetric only.
"""
from django.db import transaction

from .models import ReportDefinition, ReportRun, MetricKey, Dimension
from . import aggregations as agg


@transaction.atomic
def run_report(definition, period_start, period_end, *, user=None):
    spec = definition.spec or {}
    keys = spec.get('metric_keys') or list(MetricKey.values)
    dim_type = spec.get('dimension_type', Dimension.GLOBAL)
    dim_id = spec.get('dimension_id', '')
    include_trend = bool(spec.get('include_trend', False))

    payload = {'metrics': [], 'trends': {}}
    for key in keys:
        payload['metrics'].append({
            'metric': key,
            'total': agg.total(key, period_start, period_end,
                               dimension_type=dim_type, dimension_id=dim_id),
        })
        if include_trend:
            days = (period_end - period_start).days + 1
            payload['trends'][key] = agg.trend(
                key, days=days, dimension_type=dim_type, dimension_id=dim_id,
            )

    run = ReportRun.objects.create(
        definition=definition,
        period_start=period_start, period_end=period_end,
        payload=payload, ran_by=user,
    )
    return run


def seed_default_reports():
    defaults = [
        {
            'name': 'Monthly Money Flow',
            'description': 'Escrow, payouts, fees for the month.',
            'spec': {
                'metric_keys': [
                    MetricKey.ESCROW_FUNDED_KES, MetricKey.PAYOUTS_PAID_KES,
                    MetricKey.FEES_COLLECTED_KES,
                ],
                'include_trend': True,
            },
        },
        {
            'name': 'Task Throughput',
            'description': 'Created vs completed vs rejected.',
            'spec': {
                'metric_keys': [
                    MetricKey.TASKS_CREATED, MetricKey.TASKS_COMPLETED,
                    MetricKey.TASKS_REJECTED,
                ],
                'include_trend': True,
            },
        },
        {
            'name': 'Notifications Health',
            'description': 'Sent vs failed.',
            'spec': {
                'metric_keys': [MetricKey.NOTIF_SENT, MetricKey.NOTIF_FAILED],
                'include_trend': True,
            },
        },
    ]
    out = []
    for d in defaults:
        obj, created = ReportDefinition.objects.get_or_create(
            name=d['name'], defaults=d,
        )
        out.append(obj)
    return out