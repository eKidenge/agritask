"""
Wallet-facing operations: top-up, withdraw, transfer between users.
Uses the double-entry ledger; no shortcuts on balance writes.
"""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import Wallet, Payment, PaymentPurpose, PaymentStatus, LedgerDirection
from .ledger import post_entry, wallet_account, cash_account, escrow_account
from . import mpesa


@transaction.atomic
def topup_via_mpesa(user, amount, phone):
    amount = Decimal(amount)
    if amount < 1:
        raise ValueError('amount must be ≥ 1')
    payment = Payment.objects.create(
        idempotency_key=f"topup:{user.id}:{timezone.now().timestamp()}",
        user=user,
        provider=PaymentPurpose.MPESA if False else 'MPESA',
        purpose=PaymentPurpose.TOPUP,
        status=PaymentStatus.INITIATED,
        amount=amount, net_amount=amount,
        phone=phone,
    )
    res = mpesa.stk_push(phone=phone, amount=amount,
                         account_reference='TOPUP',
                         description='AgriTask wallet top-up')
    payment.raw_response = res.get('raw') or {}
    payment.provider_ref = res.get('provider_ref', '')
    payment.status = PaymentStatus.PENDING if res['success'] else PaymentStatus.FAILED
    if not res['success']:
        payment.failure_reason = res.get('error') or 'STK failed'
        payment.completed_at = timezone.now()
    payment.save()
    return payment


@transaction.atomic
def credit_wallet_from_topup(payment):
    """
    On STK success for TOPUP: DEBIT Cash / CREDIT UserWallet.
    Idempotent by payment id.
    """
    if payment.status == PaymentStatus.SUCCEEDED:
        return payment
    payment.mark_succeeded()
    post_entry(
        idempotency_key=f"topup-success:{payment.id}",
        memo=f"Wallet top-up by {payment.user_id}",
        payment=payment,
        lines=[
            {'account': cash_account(), 'direction': LedgerDirection.DEBIT,
             'amount': payment.amount},
            {'account': wallet_account(payment.user), 'direction': LedgerDirection.CREDIT,
             'amount': payment.amount},
        ],
    )
    return payment


@transaction.atomic
def withdraw_from_wallet(user, amount):
    """
    DEBIT UserWallet / CREDIT Cash, then initiate B2C.
    Rejects if insufficient balance.
    """
    amount = Decimal(amount)
    if amount < 1:
        raise ValueError('amount must be ≥ 1')
    wallet = Wallet.objects.select_for_update().get(user=user)
    if wallet.available < amount:
        raise ValueError('insufficient balance')

    payment = Payment.objects.create(
        idempotency_key=f"withdraw:{user.id}:{timezone.now().timestamp()}",
        user=user,
        provider='MPESA',
        purpose=PaymentPurpose.WITHDRAWAL,
        status=PaymentStatus.PENDING,
        amount=amount, net_amount=amount,
        phone=user.phone,
    )
    post_entry(
        idempotency_key=f"withdraw-book:{payment.id}",
        memo=f"Withdrawal booked for {user.id}",
        payment=payment,
        lines=[
            {'account': wallet_account(user), 'direction': LedgerDirection.DEBIT,
             'amount': amount},
            {'account': cash_account(), 'direction': LedgerDirection.CREDIT,
             'amount': amount},
        ],
    )
    res = mpesa.b2c_payout(phone=user.phone, amount=amount, remarks='Withdrawal')
    payment.raw_response = res.get('raw') or {}
    payment.provider_ref = res.get('provider_ref', '')
    if not res['success']:
        payment.mark_failed(res.get('error') or 'B2C failed')
    payment.save()
    return payment