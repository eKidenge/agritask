"""
Pure aggregators. Each compute_* returns:
    [(metric_key, dimension_type, dimension_id, value, unit), ...]
Only reads existing tables; never writes.
"""
from datetime import date
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from apps.tasks.models import Task, TaskStatus
from apps.submissions.models import Submission
from apps.workers.models import WorkerProfile
from apps.advisory.models import Advisory
from apps.payments.models import (
    Payment, PaymentStatus, PaymentPurpose, Payout, PayoutStatus,
)
from apps.notifications.models import Notification, NotificationStatus

from .models import MetricKey, Dimension, MetricUnit


def normalize_date(day):
    if isinstance(day, date):
        return day
    return timezone.localdate(day)


def compute_tasks(day):
    day = normalize_date(day)
    qs = Task.objects.filter(created_at__date=day)
    out = [
        (MetricKey.TASKS_CREATED, Dimension.GLOBAL, '', qs.count(), MetricUnit.COUNT),
        (MetricKey.TASKS_ASSIGNED, Dimension.GLOBAL, '',
         qs.filter(assigned_to__isnull=False).count(), MetricUnit.COUNT),
        (MetricKey.TASKS_COMPLETED, Dimension.GLOBAL, '',
         qs.filter(status=TaskStatus.APPROVED).count(), MetricUnit.COUNT),
        (MetricKey.TASKS_REJECTED, Dimension.GLOBAL, '',
         qs.filter(status=TaskStatus.REJECTED).count(), MetricUnit.COUNT),
    ]
    for row in qs.values('category__slug').annotate(n=Count('id')).order_by():
        out.append((MetricKey.TASKS_CREATED, Dimension.TASK_CATEGORY,
                    row['category__slug'] or '', row['n'], MetricUnit.COUNT))
    return out


def compute_submissions(day):
    day = normalize_date(day)
    qs = Submission.objects.filter(submitted_at__date=day)
    return [
        (MetricKey.SUBMISSIONS_RECEIVED, Dimension.GLOBAL, '',
         qs.count(), MetricUnit.COUNT),
        (MetricKey.SUBMISSIONS_APPROVED, Dimension.GLOBAL, '',
         qs.filter(verdict='APPROVED').count(), MetricUnit.COUNT),
    ]


def compute_workers(day):
    day = normalize_date(day)
    return [
        (MetricKey.WORKERS_REGISTERED, Dimension.GLOBAL, '',
         WorkerProfile.objects.filter(created_at__date=day).count(), MetricUnit.COUNT),
        (MetricKey.WORKERS_VERIFIED, Dimension.GLOBAL, '',
         WorkerProfile.objects.filter(
             verification_status='VERIFIED', updated_at__date=day,
         ).count(), MetricUnit.COUNT),
    ]


def compute_advisory(day):
    day = normalize_date(day)
    return [
        (MetricKey.ADVISORIES_GENERATED, Dimension.GLOBAL, '',
         Advisory.objects.filter(created_at__date=day).count(), MetricUnit.COUNT),
    ]


def compute_payments(day):
    day = normalize_date(day)
    succ = Payment.objects.filter(status=PaymentStatus.SUCCEEDED, completed_at__date=day)
    fails = Payment.objects.filter(status=PaymentStatus.FAILED, completed_at__date=day)

    def _sum(purpose):
        return succ.filter(purpose=purpose).aggregate(s=Sum('amount'))['s'] or Decimal('0.00')

    return [
        (MetricKey.PAYMENTS_SUCCEEDED, Dimension.GLOBAL, '', succ.count(), MetricUnit.COUNT),
        (MetricKey.PAYMENTS_FAILED, Dimension.GLOBAL, '', fails.count(), MetricUnit.COUNT),
        (MetricKey.ESCROW_FUNDED_KES, Dimension.GLOBAL, '',
         _sum(PaymentPurpose.TASK_ESCROW), MetricUnit.KES),
        (MetricKey.WALLET_TOPUP_KES, Dimension.GLOBAL, '',
         _sum(PaymentPurpose.TOPUP), MetricUnit.KES),
        (MetricKey.WALLET_WITHDRAWAL_KES, Dimension.GLOBAL, '',
         _sum(PaymentPurpose.WITHDRAWAL), MetricUnit.KES),
        (MetricKey.PAYOUTS_PAID_KES, Dimension.GLOBAL, '',
         _sum(PaymentPurpose.WORKER_PAYOUT), MetricUnit.KES),
        (MetricKey.FEES_COLLECTED_KES, Dimension.GLOBAL, '',
         succ.aggregate(s=Sum('fee_amount'))['s'] or Decimal('0.00'), MetricUnit.KES),
    ]


def compute_payouts(day):
    day = normalize_date(day)
    return [
        (MetricKey.PAYOUTS_FAILED, Dimension.GLOBAL, '',
         Payout.objects.filter(status=PayoutStatus.FAILED, queued_at__date=day).count(),
         MetricUnit.COUNT),
    ]


def compute_notifications(day):
    day = normalize_date(day)
    return [
        (MetricKey.NOTIF_SENT, Dimension.GLOBAL, '',
         Notification.objects.filter(
             status__in=[NotificationStatus.SENT, NotificationStatus.DELIVERED],
             sent_at__date=day,
         ).count(), MetricUnit.COUNT),
        (MetricKey.NOTIF_FAILED, Dimension.GLOBAL, '',
         Notification.objects.filter(
             status=NotificationStatus.FAILED, updated_at__date=day,
         ).count(), MetricUnit.COUNT),
    ]


ALL_COMPUTERS = [
    compute_tasks,
    compute_submissions,
    compute_workers,
    compute_advisory,
    compute_payments,
    compute_payouts,
    compute_notifications,
]