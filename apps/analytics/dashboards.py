"""
Admin/farmer/worker dashboard payloads — pre-assembled JSON.
"""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from .models import (
    EntitySnapshot, EntityType, MetricKey, Dimension,
)
from . import aggregations as agg
from . import services


def admin_overview(days=30):
    end = timezone.localdate()
    start = end - timedelta(days=days - 1)
    kpis = {
        'tasks_created': agg.total(MetricKey.TASKS_CREATED, start, end),
        'tasks_completed': agg.total(MetricKey.TASKS_COMPLETED, start, end),
        'submissions_received': agg.total(MetricKey.SUBMISSIONS_RECEIVED, start, end),
        'escrow_funded_kes': agg.total(MetricKey.ESCROW_FUNDED_KES, start, end),
        'payouts_paid_kes': agg.total(MetricKey.PAYOUTS_PAID_KES, start, end),
        'fees_collected_kes': agg.total(MetricKey.FEES_COLLECTED_KES, start, end),
        'payments_failed': agg.total(MetricKey.PAYMENTS_FAILED, start, end),
        'notif_failed': agg.total(MetricKey.NOTIF_FAILED, start, end),
    }
    return {
        'period_days': days,
        'kpis': kpis,
        'trends': {
            'tasks_created': agg.trend(MetricKey.TASKS_CREATED, days),
            'escrow_funded_kes': agg.trend(MetricKey.ESCROW_FUNDED_KES, days),
            'payouts_paid_kes': agg.trend(MetricKey.PAYOUTS_PAID_KES, days),
        },
        'top_categories': agg.top_categories(limit=10, days=days),
        'top_workers': list(
            EntitySnapshot.objects
            .filter(entity_type=EntityType.WORKER)
            .order_by('-net_kes')[:10]
            .values('entity_id', 'label', 'net_kes', 'approval_rate')
        ),
        'top_farmers': list(
            EntitySnapshot.objects
            .filter(entity_type=EntityType.FARMER)
            .order_by('-gross_kes')[:10]
            .values('entity_id', 'label', 'gross_kes', 'tasks_total')
        ),
    }


def worker_summary(worker_profile_id):
    snap = (
        EntitySnapshot.objects
        .filter(entity_type=EntityType.WORKER, entity_id=str(worker_profile_id))
        .first()
    )
    if not snap:
        snap = services.refresh_entity_snapshot(EntityType.WORKER, worker_profile_id)
    return {
        'tasks_total': snap.tasks_total,
        'tasks_completed': snap.tasks_completed,
        'tasks_rejected': snap.tasks_rejected,
        'approval_rate': float(snap.approval_rate),
        'gross_kes': float(snap.gross_kes),
        'net_kes': float(snap.net_kes),
        'last_activity_at': snap.last_activity_at,
    }


def farmer_summary(farmer_user_id):
    snap = (
        EntitySnapshot.objects
        .filter(entity_type=EntityType.FARMER, entity_id=str(farmer_user_id))
        .first()
    )
    if not snap:
        snap = services.refresh_entity_snapshot(EntityType.FARMER, farmer_user_id)
    return {
        'tasks_total': snap.tasks_total,
        'tasks_completed': snap.tasks_completed,
        'approval_rate': float(snap.approval_rate),
        'gross_kes': float(snap.gross_kes),
        'fees_kes': float(snap.fees_kes),
        'last_activity_at': snap.last_activity_at,
    }