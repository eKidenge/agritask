"""
Write path: rebuild_day, backfill, snapshots, tracking.
Every mutating function is idempotent.
"""
import logging
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.models import User
from apps.tasks.models import Task, TaskStatus, TaskCategory
from apps.submissions.models import Submission
from apps.workers.models import WorkerProfile
from apps.payments.models import Payment, PaymentStatus, PaymentPurpose

from .models import (
    DailyMetric, EntitySnapshot, AnalyticsEvent, EntityType,
    MetricKey, Dimension, MetricUnit,
)
from . import metrics as agg

logger = logging.getLogger(__name__)


# ============================================================
# DAY REBUILD
# ============================================================

@transaction.atomic
def rebuild_day(day):
    day = agg.normalize_date(day)
    rows = []
    for fn in agg.ALL_COMPUTERS:
        try:
            rows.extend(fn(day))
        except Exception:
            logger.exception('compute failed: %s', fn.__name__)

    DailyMetric.objects.filter(metric_date=day).delete()
    DailyMetric.objects.bulk_create([
        DailyMetric(
            metric_key=key, metric_date=day,
            dimension_type=dim, dimension_id=dim_id,
            value=Decimal(str(val)), unit=unit,
        )
        for key, dim, dim_id, val, unit in rows
    ])
    return len(rows)


def backfill(start, end):
    start = agg.normalize_date(start)
    end = agg.normalize_date(end)
    total = 0
    d = start
    while d <= end:
        total += rebuild_day(d)
        d += timedelta(days=1)
    return total


def backfill_from_history(max_days=365):
    first = Task.objects.order_by('created_at').values_list('created_at', flat=True).first()
    if not first:
        return 0
    start = timezone.localtime(first).date()
    today = timezone.localdate()
    if (today - start).days > max_days:
        start = today - timedelta(days=max_days)
    return backfill(start, today)


# ============================================================
# ENTITY SNAPSHOTS
# ============================================================

@transaction.atomic
def refresh_entity_snapshot(entity_type, entity_id):
    if entity_type == EntityType.FARMER:
        return _refresh_farmer(entity_id)
    if entity_type == EntityType.WORKER:
        return _refresh_worker(entity_id)
    if entity_type == EntityType.CATEGORY:
        return _refresh_category(entity_id)
    raise ValueError(f'unknown entity_type {entity_type}')


def _pct(n, d):
    return Decimal((n / d * 100) if d else 0).quantize(Decimal('0.01'))


def _refresh_farmer(user_id):
    user = User.objects.get(pk=user_id)
    tasks = Task.objects.filter(created_by=user)
    pay = Payment.objects.filter(user=user, status=PaymentStatus.SUCCEEDED)
    total = tasks.count()
    approved = tasks.filter(status=TaskStatus.APPROVED).count()
    rejected = tasks.filter(status=TaskStatus.REJECTED).count()
    gross = pay.aggregate(s=Sum('amount'))['s'] or Decimal('0.00')
    fees = pay.aggregate(s=Sum('fee_amount'))['s'] or Decimal('0.00')

    snap, _ = EntitySnapshot.objects.update_or_create(
        entity_type=EntityType.FARMER, entity_id=str(user_id),
        defaults={
            'label': getattr(user, 'full_name', '') or str(user_id),
            'tasks_total': total,
            'tasks_completed': approved,
            'tasks_rejected': rejected,
            'gross_kes': gross,
            'net_kes': gross - fees,
            'fees_kes': fees,
            'approval_rate': _pct(approved, total),
            'last_activity_at': tasks.order_by('-updated_at')
                                     .values_list('updated_at', flat=True).first(),
        },
    )
    return snap


def _refresh_worker(worker_id):
    wp = WorkerProfile.objects.get(pk=worker_id)
    tasks = Task.objects.filter(assigned_to=wp)
    subs = Submission.objects.filter(worker=wp)
    total = tasks.count()
    approved = tasks.filter(status=TaskStatus.APPROVED).count()
    rejected = tasks.filter(status=TaskStatus.REJECTED).count()
    payouts = Payment.objects.filter(
        worker=wp, purpose=PaymentPurpose.WORKER_PAYOUT, status=PaymentStatus.SUCCEEDED,
    )
    gross = payouts.aggregate(s=Sum('amount'))['s'] or Decimal('0.00')
    net = payouts.aggregate(s=Sum('net_amount'))['s'] or Decimal('0.00')

    snap, _ = EntitySnapshot.objects.update_or_create(
        entity_type=EntityType.WORKER, entity_id=str(worker_id),
        defaults={
            'label': getattr(wp.user, 'full_name', '') or str(worker_id),
            'tasks_total': total,
            'tasks_completed': approved,
            'tasks_rejected': rejected,
            'submissions_approved': subs.filter(verdict='APPROVED').count(),
            'gross_kes': gross,
            'net_kes': net,
            'fees_kes': gross - net,
            'approval_rate': _pct(approved, total),
            'last_activity_at': tasks.order_by('-updated_at')
                                     .values_list('updated_at', flat=True).first(),
        },
    )
    return snap


def _refresh_category(category_slug):
    tasks = Task.objects.filter(category__slug=category_slug)
    total = tasks.count()
    approved = tasks.filter(status=TaskStatus.APPROVED).count()
    rejected = tasks.filter(status=TaskStatus.REJECTED).count()
    pay = Payment.objects.filter(task__category__slug=category_slug,
                                 status=PaymentStatus.SUCCEEDED)
    gross = pay.aggregate(s=Sum('amount'))['s'] or Decimal('0.00')
    fees = pay.aggregate(s=Sum('fee_amount'))['s'] or Decimal('0.00')

    snap, _ = EntitySnapshot.objects.update_or_create(
        entity_type=EntityType.CATEGORY, entity_id=category_slug,
        defaults={
            'label': category_slug,
            'tasks_total': total,
            'tasks_completed': approved,
            'tasks_rejected': rejected,
            'gross_kes': gross, 'net_kes': gross - fees, 'fees_kes': fees,
            'approval_rate': _pct(approved, total),
        },
    )
    return snap


def refresh_all_snapshots():
    n = 0
    for u in User.objects.filter(role='FARMER'):
        refresh_entity_snapshot(EntityType.FARMER, u.id); n += 1
    for wp in WorkerProfile.objects.all():
        refresh_entity_snapshot(EntityType.WORKER, wp.id); n += 1
    for c in TaskCategory.objects.all():
        refresh_entity_snapshot(EntityType.CATEGORY, c.slug); n += 1
    return n


# ============================================================
# EVENT TRACKING
# ============================================================

def track(event_name, *, user=None, entity_type='', entity_id='', props=None):
    try:
        AnalyticsEvent.objects.create(
            event_name=event_name, user=user,
            entity_type=entity_type or '',
            entity_id=str(entity_id) if entity_id else '',
            props=props or {},
        )
    except Exception:
        logger.exception('analytics.track failed for %s', event_name)