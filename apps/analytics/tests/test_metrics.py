"""
Tests for apps.analytics.metrics — the pure aggregators.

Every computer must:
  - be scoped strictly to the requested date
  - return tuples of (metric_key, dimension_type, dimension_id, value, unit)
  - never raise on empty data
"""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.tasks.models import Task, TaskCategory, TaskStatus
from apps.submissions.models import Submission
from apps.workers.models import WorkerProfile
from apps.advisory.models import Advisory
from apps.payments.models import (
    Payment, PaymentStatus, PaymentPurpose, Payout, PayoutStatus,
)
from apps.notifications.models import Notification, NotificationStatus

from apps.analytics import metrics
from apps.analytics.models import MetricKey, Dimension, MetricUnit


class _Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.farmer = User.objects.create_user(
            phone='+254711000001', password='x', role='FARMER',
        )
        self.worker_user = User.objects.create_user(
            phone='+254711000002', password='x', role='WORKER',
        )
        self.wp = WorkerProfile.objects.create(user=self.worker_user)
        self.cat = TaskCategory.objects.create(name='Scout', slug='scout')

    def _task(self, status='OPEN', **kw):
        return Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='100.00', status=status,
            assigned_to=self.wp if status != 'OPEN' else None, **kw,
        )


class ComputeTasksTests(_Base):
    def test_tasks_created_counts_only_today(self):
        t = self._task()
        # backdate to yesterday
        yesterday = timezone.now() - timedelta(days=1)
        Task.objects.filter(pk=t.pk).update(created_at=yesterday)

        self._task()  # today
        rows = metrics.compute_tasks(timezone.localdate())
        by_key = {r[0]: r[3] for r in rows}
        self.assertEqual(by_key[MetricKey.TASKS_CREATED], 1)

    def test_tasks_assigned_and_completed(self):
        self._task(status=TaskStatus.ASSIGNED)
        self._task(status=TaskStatus.APPROVED)
        self._task(status=TaskStatus.REJECTED)

        rows = metrics.compute_tasks(timezone.localdate())
        by_key = {r[0]: r[3] for r in rows}
        self.assertEqual(by_key[MetricKey.TASKS_ASSIGNED], 3)   # all have assigned_to
        self.assertEqual(by_key[MetricKey.TASKS_COMPLETED], 1)
        self.assertEqual(by_key[MetricKey.TASKS_REJECTED], 1)

    def test_tasks_created_per_category_dimension(self):
        self._task()
        self._task()
        rows = metrics.compute_tasks(timezone.localdate())
        cat_rows = [r for r in rows if r[1] == Dimension.TASK_CATEGORY]
        self.assertEqual(len(cat_rows), 1)
        self.assertEqual(cat_rows[0][2], 'scout')
        self.assertEqual(cat_rows[0][3], 2)

    def test_empty_day_returns_zeros_not_error(self):
        rows = metrics.compute_tasks(date(2020, 1, 1))
        by_key = {r[0]: r[3] for r in rows}
        self.assertEqual(by_key[MetricKey.TASKS_CREATED], 0)


class ComputeSubmissionsTests(_Base):
    def test_received_and_approved(self):
        t = self._task(status=TaskStatus.SUBMITTED)
        Submission.objects.create(
            task=t, worker=self.wp, verdict='APPROVED',
            submitted_at=timezone.now(),
        )
        Submission.objects.create(
            task=t, worker=self.wp, verdict='PENDING',
            submitted_at=timezone.now(),
        )
        rows = metrics.compute_submissions(timezone.localdate())
        by_key = {r[0]: r[3] for r in rows}
        self.assertEqual(by_key[MetricKey.SUBMISSIONS_RECEIVED], 2)
        self.assertEqual(by_key[MetricKey.SUBMISSIONS_APPROVED], 1)


class ComputeWorkersTests(_Base):
    def test_registered_today(self):
        rows = metrics.compute_workers(timezone.localdate())
        by_key = {r[0]: r[3] for r in rows}
        self.assertEqual(by_key[MetricKey.WORKERS_REGISTERED], 1)


class ComputePaymentsTests(_Base):
    def test_succeeded_and_failed_counts(self):
        Payment.objects.create(
            idempotency_key='p1', user=self.farmer,
            provider='MPESA', purpose=PaymentPurpose.TASK_ESCROW,
            status=PaymentStatus.SUCCEEDED, amount=Decimal('100.00'),
            fee_amount=Decimal('10.00'), completed_at=timezone.now(),
        )
        Payment.objects.create(
            idempotency_key='p2', user=self.farmer,
            provider='MPESA', purpose=PaymentPurpose.TASK_ESCROW,
            status=PaymentStatus.FAILED, amount=Decimal('100.00'),
            completed_at=timezone.now(),
        )
        rows = metrics.compute_payments(timezone.localdate())
        by_key = {r[0]: r[3] for r in rows}
        self.assertEqual(by_key[MetricKey.PAYMENTS_SUCCEEDED], 1)
        self.assertEqual(by_key[MetricKey.PAYMENTS_FAILED], 1)
        self.assertEqual(by_key[MetricKey.ESCROW_FUNDED_KES], Decimal('100.00'))
        self.assertEqual(by_key[MetricKey.FEES_COLLECTED_KES], Decimal('10.00'))

    def test_units_are_correct(self):
        rows = metrics.compute_payments(timezone.localdate())
        for key, _dim, _id, _val, unit in rows:
            if key.endswith('_KES'):
                self.assertEqual(unit, MetricUnit.KES)
            else:
                self.assertEqual(unit, MetricUnit.COUNT)


class ComputeNotificationsTests(_Base):
    def test_sent_and_failed(self):
        Notification.objects.create(
            dedup_key='n1', user=self.farmer, event_type='ACCOUNT_WELCOME',
            channel='SMS', status=NotificationStatus.SENT,
            sent_at=timezone.now(),
        )
        Notification.objects.create(
            dedup_key='n2', user=self.farmer, event_type='ACCOUNT_WELCOME',
            channel='SMS', status=NotificationStatus.FAILED,
        )
        rows = metrics.compute_notifications(timezone.localdate())
        by_key = {r[0]: r[3] for r in rows}
        self.assertEqual(by_key[MetricKey.NOTIF_SENT], 1)
        self.assertEqual(by_key[MetricKey.NOTIF_FAILED], 1)


class ShapeContractTests(_Base):
    """Every computer must return the exact tuple shape."""
    def test_all_computers_return_valid_tuples(self):
        today = timezone.localdate()
        for fn in metrics.ALL_COMPUTERS:
            rows = fn(today)
            for r in rows:
                self.assertEqual(len(r), 5, f'{fn.__name__} bad tuple length')
                key, dim, dim_id, val, unit = r
                self.assertIn(key, MetricKey.values)
                self.assertIn(dim, Dimension.values)
                self.assertIn(unit, MetricUnit.values)
                self.assertIsInstance(dim_id, str)
                self.assertGreaterEqual(float(val), 0)


class NormalizeDateTests(TestCase):
    def test_accepts_date_and_datetime(self):
        d = date(2026, 1, 1)
        self.assertEqual(metrics.normalize_date(d), d)
        # datetime → localized date
        dt = timezone.make_aware(
            timezone.datetime(2026, 1, 1, 12, 0),
            timezone.get_current_timezone(),
        )
        self.assertEqual(metrics.normalize_date(dt), date(2026, 1, 1))