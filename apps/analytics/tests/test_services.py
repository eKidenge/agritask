"""
Tests for apps.analytics.services — rebuild_day, backfill, snapshots, track.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.tasks.models import Task, TaskCategory, TaskStatus
from apps.workers.models import WorkerProfile
from apps.payments.models import Payment, PaymentStatus, PaymentPurpose

from apps.analytics import services
from apps.analytics.models import (
    DailyMetric, EntitySnapshot, AnalyticsEvent, EntityType,
    MetricKey, Dimension, EventName,
)


class _Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.farmer = User.objects.create_user(
            phone='+254733000001', password='x', role='FARMER',
        )
        self.worker_user = User.objects.create_user(
            phone='+254733000002', password='x', role='WORKER',
        )
        self.wp = WorkerProfile.objects.create(user=self.worker_user)
        self.cat = TaskCategory.objects.create(name='Scout', slug='scout')


class RebuildDayTests(_Base):
    def test_rebuild_writes_rows(self):
        Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='100.00', status=TaskStatus.OPEN,
        )
        n = services.rebuild_day(timezone.localdate())
        self.assertGreater(n, 0)
        self.assertTrue(
            DailyMetric.objects.filter(metric_date=timezone.localdate()).exists()
        )

    def test_rebuild_is_idempotent(self):
        Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='100.00', status=TaskStatus.OPEN,
        )
        today = timezone.localdate()
        services.rebuild_day(today)
        first = DailyMetric.objects.filter(metric_date=today).count()
        services.rebuild_day(today)
        second = DailyMetric.objects.filter(metric_date=today).count()
        self.assertEqual(first, second)


class BackfillTests(_Base):
    def test_backfill_range_writes_each_day(self):
        start = timezone.localdate() - timedelta(days=2)
        end = timezone.localdate()
        services.backfill(start, end)
        days = (
            DailyMetric.objects.filter(metric_date__gte=start, metric_date__lte=end)
            .values_list('metric_date', flat=True).distinct()
        )
        self.assertEqual(len(list(days)), 3)


class SnapshotTests(_Base):
    def test_refresh_farmer_snapshot(self):
        Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='100.00', status=TaskStatus.APPROVED,
            assigned_to=self.wp,
        )
        snap = services.refresh_entity_snapshot(EntityType.FARMER, self.farmer.id)
        self.assertEqual(snap.tasks_total, 1)
        self.assertEqual(snap.tasks_completed, 1)
        self.assertEqual(float(snap.approval_rate), 100.0)

    def test_refresh_worker_snapshot_books_payout(self):
        task = Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='100.00', status=TaskStatus.APPROVED,
            assigned_to=self.wp,
        )
        Payment.objects.create(
            idempotency_key='payout:1', user=self.worker_user, task=task,
            worker=self.wp, provider='MPESA',
            purpose=PaymentPurpose.WORKER_PAYOUT,
            status=PaymentStatus.SUCCEEDED,
            amount=Decimal('100.00'),
            fee_amount=Decimal('10.00'),
            net_amount=Decimal('90.00'),
            completed_at=timezone.now(),
        )
        snap = services.refresh_entity_snapshot(EntityType.WORKER, self.wp.id)
        self.assertEqual(float(snap.gross_kes), 100.0)
        self.assertEqual(float(snap.net_kes), 90.0)
        self.assertEqual(float(snap.fees_kes), 10.0)

    def test_refresh_category_snapshot(self):
        Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='100.00', status=TaskStatus.OPEN,
        )
        snap = services.refresh_entity_snapshot(EntityType.CATEGORY, 'scout')
        self.assertEqual(snap.tasks_total, 1)
        self.assertEqual(snap.label, 'scout')

    def test_unknown_entity_type_raises(self):
        with self.assertRaises(ValueError):
            services.refresh_entity_snapshot('NOPE', '1')

    def test_refresh_all_snapshots(self):
        services.refresh_all_snapshots()
        self.assertGreater(EntitySnapshot.objects.count(), 0)


class TrackTests(TestCase):
    def test_track_creates_event(self):
        services.track(EventName.USER_SIGNUP, props={'role': 'FARMER'})
        self.assertEqual(AnalyticsEvent.objects.count(), 1)
        ev = AnalyticsEvent.objects.first()
        self.assertEqual(ev.event_name, EventName.USER_SIGNUP)
        self.assertEqual(ev.props, {'role': 'FARMER'})

    def test_track_never_raises(self):
        # Passing an invalid event name still must not bubble up
        try:
            services.track('garbage.event.name', props={'x': 1})
        except Exception as e:  # noqa: BLE001
            self.fail(f'track raised: {e}')