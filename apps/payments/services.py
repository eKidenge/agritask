"""
Payment orchestration. This is the single entry point views and tasks call.
"""
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.tasks.models import Task, TaskStatus

from .models import (
    Payment, PaymentPurpose, PaymentStatus, PaymentProvider,
    Wallet, Payout, PayoutStatus, MpesaCallback,
    LedgerDirection, Currency,
)
from . import mpesa
from .ledger import (
    post_entry, escrow_account, cash_account, fees_account,
    wallet_account, worker_payable_account,
)


PLATFORM_FEE_PCT = Decimal(str(getattr(settings, 'PLATFORM_FEE_PCT', '0.10')))  # 10%


def platform_fee_for(amount):
    return (Decimal(amount) * PLATFORM_FEE_PCT).quantize(Decimal('0.01'))


# ============================================================
# WALLET
# ============================================================

def get_or_create_wallet(user):
    w, _ = Wallet.objects.get_or_create(user=user)
    return w


# ============================================================
# TASK ESCROW (farmer → platform)
# ============================================================

@transaction.atomic
def initiate_task_escrow(task, actor):
    """
    Create a Payment to hold the task reward in escrow. Returns Payment.
    If an active escrow exists, returns it (idempotent).
    """
    existing = Payment.objects.filter(
        task=task, purpose=PaymentPurpose.TASK_ESCROW,
        status__in=[PaymentStatus.INITIATED, PaymentStatus.PENDING, PaymentStatus.SUCCEEDED],
    ).first()
    if existing:
        return existing

    amount = Decimal(task.reward_kes)
    idem = f"escrow:{task.id}"
    payment = Payment.objects.create(
        idempotency_key=idem,
        user=actor,
        task=task,
        provider=PaymentProvider.MPESA,
        purpose=PaymentPurpose.TASK_ESCROW,
        status=PaymentStatus.INITIATED,
        amount=amount,
        net_amount=amount,
        phone=getattr(actor, 'phone', ''),
        description=f"Escrow for task {task.id}",
    )

    if getattr(settings, 'PAYMENTS_SKIP_MPESA', False):
        _settle_escrow_success(payment, receipt='STUB-ESCROW')
        return payment

    res = mpesa.stk_push(
        phone=actor.phone, amount=amount,
        account_reference=f"TASK{str(task.id)[:6]}",
        description='AgriTask escrow',
    )
    payment.raw_request = {
        'phone': actor.phone, 'amount': str(amount), 'purpose': 'TASK_ESCROW',
    }
    payment.raw_response = res.get('raw') or {}
    payment.provider_ref = res.get('provider_ref', '')
    if res['success']:
        payment.status = PaymentStatus.PENDING
    else:
        payment.status = PaymentStatus.FAILED
        payment.failure_reason = res.get('error') or 'STK push failed'
        payment.completed_at = timezone.now()
    payment.save()
    return payment


def _settle_escrow_success(payment, receipt=''):
    """
    Ledger: DEBIT Cash / CREDIT Escrow (money now held in escrow).
    Move task to PAYMENT_PENDING → PAID → COMPLETED? No — escrow only moves
    the task state when it was already approved and waiting.
    """
    if payment.status == PaymentStatus.SUCCEEDED:
        return payment
    payment.mark_succeeded(receipt=receipt)

    post_entry(
        idempotency_key=f"escrow-success:{payment.id}",
        memo=f"Escrow funded for task {payment.task_id}",
        payment=payment,
        lines=[
            {'account': cash_account(), 'direction': LedgerDirection.DEBIT,
             'amount': payment.amount},
            {'account': escrow_account(), 'direction': LedgerDirection.CREDIT,
             'amount': payment.amount},
        ],
    )
    return payment


# ============================================================
# WORKER PAYOUT (platform → worker wallet + optional B2C)
# ============================================================

@transaction.atomic
def create_payout_for_task(task, worker):
    """
    Creates a Payout. Escrow must be funded. Writes ledger:
      DEBIT Escrow / CREDIT WorkerPayable   (liability to worker)
    Then triggers B2C (or wallet credit if PAYOUT_MODE=wallet).
    """
    if task.status not in (TaskStatus.APPROVED, TaskStatus.PAYMENT_PENDING):
        raise ValueError(f"Task status {task.status} is not payout-eligible.")

    existing = Payment.objects.filter(
        task=task, worker=worker, purpose=PaymentPurpose.WORKER_PAYOUT,
        status__in=[PaymentStatus.INITIATED, PaymentStatus.PENDING, PaymentStatus.SUCCEEDED],
    ).first()
    if existing:
        return existing.payout

    escrow = Payment.objects.filter(
        task=task, purpose=PaymentPurpose.TASK_ESCROW, status=PaymentStatus.SUCCEEDED
    ).first()
    if not escrow:
        raise ValueError("Escrow not funded for this task.")

    gross = Decimal(task.reward_kes)
    fee = platform_fee_for(gross)
    net = (gross - fee).quantize(Decimal('0.01'))

    payment = Payment.objects.create(
        idempotency_key=f"payout:{task.id}:{worker.id}",
        user=worker.user,
        task=task,
        worker=worker,
        provider=PaymentProvider.MPESA,
        purpose=PaymentPurpose.WORKER_PAYOUT,
        status=PaymentStatus.PENDING,
        amount=gross,
        fee_amount=fee,
        net_amount=net,
        phone=worker.user.phone,
        description=f"Payout for task {task.id}",
    )

    payout = Payout.objects.create(
        payment=payment, task=task, worker=worker,
        amount=gross, fee_amount=fee, net_amount=net,
        status=PayoutStatus.QUEUED,
    )

    # Ledger: release escrow, book fee, create payable
    post_entry(
        idempotency_key=f"payout-book:{payout.id}",
        memo=f"Payout booked for task {task.id}",
        payment=payment,
        lines=[
            {'account': escrow_account(), 'direction': LedgerDirection.DEBIT, 'amount': gross},
            {'account': worker_payable_account(worker), 'direction': LedgerDirection.CREDIT, 'amount': net},
            {'account': fees_account(), 'direction': LedgerDirection.CREDIT, 'amount': fee},
        ],
    )

    # Execute transfer
    mode = getattr(settings, 'PAYOUT_MODE', 'mpesa')
    if mode == 'wallet' or getattr(settings, 'PAYMENTS_SKIP_MPESA', False):
        _settle_payout_to_wallet(payout)
    else:
        _settle_payout_via_b2c(payout)

    task.transition_to(TaskStatus.PAYMENT_PENDING)
    return payout


def _settle_payout_to_wallet(payout):
    """
    Credit the worker's wallet instead of sending B2C.
    Ledger: DEBIT WorkerPayable / CREDIT WorkerWallet
    """
    payment = payout.payment
    post_entry(
        idempotency_key=f"payout-wallet:{payout.id}",
        memo=f"Payout to wallet for task {payout.task_id}",
        payment=payment,
        lines=[
            {'account': worker_payable_account(payout.worker),
             'direction': LedgerDirection.DEBIT, 'amount': payout.net_amount},
            {'account': wallet_account(payout.worker.user),
             'direction': LedgerDirection.CREDIT, 'amount': payout.net_amount},
        ],
    )
    payment.mark_succeeded(receipt='WALLET-CREDIT')
    payout.mark_paid()


def _settle_payout_via_b2c(payout):
    payment = payout.payment
    res = mpesa.b2c_payout(phone=payout.worker.user.phone,
                           amount=payout.net_amount,
                           remarks=f"Task {str(payout.task_id)[:8]}")
    payment.raw_request = {
        'phone': payout.worker.user.phone,
        'amount': str(payout.net_amount),
        'purpose': 'WORKER_PAYOUT',
    }
    payment.raw_response = res.get('raw') or {}
    payment.provider_ref = res.get('provider_ref', '')
    if res['success']:
        payment.status = PaymentStatus.PENDING
        payout.status = PayoutStatus.PROCESSING
    else:
        payment.mark_failed(res.get('error') or 'B2C failed')
        payout.mark_failed(res.get('error') or 'B2C failed')
    payment.save()
    payout.save()


def finalize_payout_success(payment, receipt=''):
    """
    Called when B2C callback reports success.
    Ledger: DEBIT WorkerPayable / CREDIT Cash
    """
    payout = getattr(payment, 'payout', None)
    if not payout:
        return None
    if payment.status == PaymentStatus.SUCCEEDED:
        return payout
    payment.mark_succeeded(receipt=receipt)
    post_entry(
        idempotency_key=f"payout-cash:{payout.id}",
        memo=f"B2C sent for task {payout.task_id}",
        payment=payment,
        lines=[
            {'account': worker_payable_account(payout.worker),
             'direction': LedgerDirection.DEBIT, 'amount': payout.net_amount},
            {'account': cash_account(),
             'direction': LedgerDirection.CREDIT, 'amount': payout.net_amount},
        ],
    )
    payout.mark_paid()
    return payout


# ============================================================
# CALLBACK HANDLERS
# ============================================================

def handle_stk_callback(payload, raw_ok=True):
    """
    Called by the callback view after signature/IP validation.
    Idempotent: same provider_ref (CheckoutRequestID) is only processed once.
    """
    norm = mpesa.normalize_stk_callback(payload)
    ref = norm['provider_ref']

    cb = MpesaCallback.objects.create(
        kind=MpesaCallback.Kind.STK,
        provider_ref=ref,
        signature_ok=raw_ok,
        payload=payload,
    )

    # Already processed?
    if MpesaCallback.objects.filter(
        kind=MpesaCallback.Kind.STK, provider_ref=ref, processed=True
    ).exclude(pk=cb.pk).exists():
        cb.processing_error = 'duplicate callback'
        cb.processed = True
        cb.processed_at = timezone.now()
        cb.save()
        return cb

    payment = Payment.objects.filter(provider_ref=ref).first()
    if not payment:
        cb.processing_error = f'no payment for ref {ref}'
        cb.processed = True
        cb.processed_at = timezone.now()
        cb.save()
        return cb

    if norm['success']:
        _settle_escrow_success(payment, receipt=norm['receipt'])
    else:
        payment.mark_failed(norm.get('reason') or 'STK callback: failed')

    cb.processed = True
    cb.processed_at = timezone.now()
    cb.save()
    return cb


def handle_b2c_result_callback(payload, raw_ok=True):
    norm = mpesa.normalize_b2c_result(payload)
    ref = norm['provider_ref']

    cb = MpesaCallback.objects.create(
        kind=MpesaCallback.Kind.B2C_RESULT,
        provider_ref=ref,
        signature_ok=raw_ok,
        payload=payload,
    )

    if MpesaCallback.objects.filter(
        kind=MpesaCallback.Kind.B2C_RESULT, provider_ref=ref, processed=True
    ).exclude(pk=cb.pk).exists():
        cb.processing_error = 'duplicate callback'
        cb.processed = True
        cb.processed_at = timezone.now()
        cb.save()
        return cb

    payment = Payment.objects.filter(provider_ref=ref).first()
    if not payment:
        cb.processing_error = f'no payment for ref {ref}'
        cb.processed = True
        cb.processed_at = timezone.now()
        cb.save()
        return cb

    if norm['success']:
        finalize_payout_success(payment, receipt=norm['receipt'])
    else:
        payment.mark_failed(norm.get('reason') or 'B2C result: failed')
        if hasattr(payment, 'payout'):
            payment.payout.mark_failed(norm.get('reason') or 'B2C result: failed')

    cb.processed = True
    cb.processed_at = timezone.now()
    cb.save()
    return cb


def handle_b2c_timeout_callback(payload, raw_ok=True):
    cb = MpesaCallback.objects.create(
        kind=MpesaCallback.Kind.B2C_TIMEOUT,
        provider_ref='',
        signature_ok=raw_ok,
        payload=payload,
    )
    # Best-effort: find the ConversationID anywhere in the payload
    ref = (payload.get('Result', {}).get('ConversationID')
           if isinstance(payload, dict) else '')
    payment = Payment.objects.filter(provider_ref=ref).first() if ref else None
    if payment:
        payment.mark_failed('B2C timeout')
        if hasattr(payment, 'payout'):
            payment.payout.mark_failed('B2C timeout')
    cb.processed = True
    cb.processed_at = timezone.now()
    cb.save()
    return cb