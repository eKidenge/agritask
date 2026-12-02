from decimal import Decimal
from django.test import TestCase
from django.contrib.auth import get_user_model

from ..models import LedgerDirection
from ..ledger import (
    post_entry, cash_account, escrow_account,
    wallet_account, balance_for_account,
)


class LedgerTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.u = User.objects.create_user(phone='+254744000001', password='x', role='WORKER')

    def test_balanced_entry_posts_and_moves_wallet(self):
        before = balance_for_account(wallet_account(self.u))
        post_entry(
            idempotency_key='test-1',
            memo='topup',
            lines=[
                {'account': cash_account(), 'direction': LedgerDirection.DEBIT,
                 'amount': Decimal('50.00')},
                {'account': wallet_account(self.u), 'direction': LedgerDirection.CREDIT,
                 'amount': Decimal('50.00')},
            ],
        )
        after = balance_for_account(wallet_account(self.u))
        self.assertEqual(after - before, Decimal('-50.00'))
        from ..models import Wallet
        self.assertEqual(Wallet.objects.get(user=self.u).balance, Decimal('50.00'))

    def test_unbalanced_entry_rejected(self):
        with self.assertRaises(ValueError):
            post_entry(
                idempotency_key='test-bad',
                lines=[
                    {'account': cash_account(), 'direction': LedgerDirection.DEBIT,
                     'amount': Decimal('50.00')},
                    {'account': escrow_account(), 'direction': LedgerDirection.CREDIT,
                     'amount': Decimal('49.99')},
                ],
            )

    def test_idempotency(self):
        args = dict(
            idempotency_key='test-dup',
            lines=[
                {'account': cash_account(), 'direction': LedgerDirection.DEBIT,
                 'amount': Decimal('10.00')},
                {'account': escrow_account(), 'direction': LedgerDirection.CREDIT,
                 'amount': Decimal('10.00')},
            ],
        )
        e1 = post_entry(**args)
        e2 = post_entry(**args)
        self.assertEqual(e1.id, e2.id)