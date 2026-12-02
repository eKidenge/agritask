import uuid
from decimal import Decimal
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model

from apps.tasks.models import Task, TaskCategory, TaskStatus
from apps.workers.models import WorkerProfile

from ..models import Payment, PaymentStatus, PaymentPurpose, Wallet, Payout, PayoutStatus
from .. import services
from ..ledger import wallet_account, balance_for_account


@override_settings(PAYMENTS_SKIP_MPESA=True, PAYOUT_MODE='wallet', PLATFORM_FEE_PCT='0.10')
class EscrowPayoutTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.farmer = User.objects.create_user(phone='+254733000001', password='x', role='FARMER')
        self.worker = User.objects.create_user(phone='+254733000002', password='x', role='WORKER')
        self.wp = WorkerProfile.objects.create(user=self.worker)
        self.cat = TaskCategory.objects.create(name='Scout', slug='scout')
        self.task = Task.objects.create(
            title='t', category=self.cat, created_by=self.farmer,
            reward_kes='100.00', status='APPROVED',
            assigned_to=self.wp,
        )

    def test_escrow_succeeds_and_ledger_balanced(self):
        p = services.initiate_task_escrow(self.task, self.farmer)
        self.assertEqual(p.status, PaymentStatus.SUCCEEDED)
        self.assertTrue(p.ledger_entries.exists())
        # escrow balance = amount
        from ..ledger import escrow_account, balance_for_account
        self.assertEqual(balance_for_account(escrow_account()), Decimal('100.00'))

    def test_payout_credits_worker_wallet_and_books_fee(self):
        services.initiate_task_escrow(self.task, self.farmer)
        payout = services.create_payout_for_task(self.task, self.wp)
        self.assertEqual(payout.status, PayoutStatus.PAID)
        w = Wallet.objects.get(user=self.worker)
        self.assertEqual(w.balance, Decimal('90.00'))   # 100 - 10% fee

    def test_double_payout_is_idempotent(self):
        services.initiate_task_escrow(self.task, self.farmer)
        p1 = services.create_payout_for_task(self.task, self.wp)
        p2 = services.create_payout_for_task(self.task, self.wp)
        self.assertEqual(p1.id, p2.id)
        self.assertEqual(Payment.objects.filter(purpose=PaymentPurpose.WORKER_PAYOUT).count(), 1)