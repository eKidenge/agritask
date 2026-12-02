import uuid
from decimal import Decimal

from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator

from apps.accounts.models import User
from apps.tasks.models import Task
from apps.workers.models import WorkerProfile


# ============================================================
# ENUMS
# ============================================================

class Currency(models.TextChoices):
    KES = 'KES', 'Kenyan Shilling'


class PaymentProvider(models.TextChoices):
    MPESA = 'MPESA', 'M-Pesa'
    WALLET = 'WALLET', 'Internal Wallet'
    MANUAL = 'MANUAL', 'Manual / Admin'


class PaymentStatus(models.TextChoices):
    INITIATED = 'INITIATED', 'Initiated'
    PENDING = 'PENDING', 'Pending'
    SUCCEEDED = 'SUCCEEDED', 'Succeeded'
    FAILED = 'FAILED', 'Failed'
    CANCELLED = 'CANCELLED', 'Cancelled'
    REFUNDED = 'REFUNDED', 'Refunded'


class PaymentPurpose(models.TextChoices):
    TASK_ESCROW = 'TASK_ESCROW', 'Task Escrow (farmer → platform)'
    WORKER_PAYOUT = 'WORKER_PAYOUT', 'Worker Payout (platform → worker)'
    REFUND = 'REFUND', 'Refund'
    TOPUP = 'TOPUP', 'Wallet Top-up'
    WITHDRAWAL = 'WITHDRAWAL', 'Wallet Withdrawal'


class LedgerAccountType(models.TextChoices):
    PLATFORM_CASH = 'PLATFORM_CASH', 'Platform Cash'
    PLATFORM_FEES = 'PLATFORM_FEES', 'Platform Fees'
    ESCROW = 'ESCROW', 'Escrow'
    USER_WALLET = 'USER_WALLET', 'User Wallet'
    WORKER_PAYABLE = 'WORKER_PAYABLE', 'Worker Payable'


class LedgerDirection(models.TextChoices):
    DEBIT = 'DEBIT', 'Debit'
    CREDIT = 'CREDIT', 'Credit'


class PayoutStatus(models.TextChoices):
    QUEUED = 'QUEUED', 'Queued'
    PROCESSING = 'PROCESSING', 'Processing'
    PAID = 'PAID', 'Paid'
    FAILED = 'FAILED', 'Failed'
    REVERSED = 'REVERSED', 'Reversed'


# ============================================================
# WALLET (per user)
# ============================================================

class Wallet(models.Model):
    """
    One wallet per user. `balance` is the cached value; the truth is the Ledger.
    Never write balance directly — use ledger.post_entry().
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='wallet')
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.KES
    )
    balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    pending_in = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        help_text='Incoming that has not cleared (e.g. STK push pending).'
    )
    pending_out = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        help_text='Outgoing that has not cleared (e.g. payout in-flight).'
    )
    is_frozen = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'pay_wallet'
        ordering = ['-created_at']

    def __str__(self):
        return f"Wallet<{self.user.phone}: {self.balance} {self.currency}>"

    @property
    def available(self):
        return self.balance - self.pending_out


# ============================================================
# PAYMENT (external transaction)
# ============================================================

class Payment(models.Model):
    """
    One payment attempt. A single task escrow is exactly one Payment with
    purpose=TASK_ESCROW. A single payout is one Payment with purpose=WORKER_PAYOUT.
    `idempotency_key` prevents duplicate charge/refund.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idempotency_key = models.CharField(
        max_length=80, unique=True,
        help_text='Client or server-supplied key; retries with same key are no-ops.'
    )
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name='payments')
    task = models.ForeignKey(
        Task, null=True, blank=True, on_delete=models.SET_NULL, related_name='payments'
    )
    worker = models.ForeignKey(
        WorkerProfile, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='payouts'
    )

    provider = models.CharField(
        max_length=20, choices=PaymentProvider.choices, default=PaymentProvider.MPESA
    )
    purpose = models.CharField(max_length=20, choices=PaymentPurpose.choices)
    status = models.CharField(
        max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.INITIATED
    )
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.KES
    )
    amount = models.DecimalField(
        max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal('1.00'))]
    )
    fee_amount = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00')
    )
    net_amount = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00')
    )

    # Provider references
    provider_ref = models.CharField(
        max_length=120, blank=True, db_index=True,
        help_text='e.g. M-Pesa CheckoutRequestID or ConversationID.'
    )
    provider_receipt = models.CharField(
        max_length=60, blank=True, db_index=True,
        help_text='e.g. M-Pesa MpesaReceiptNumber.'
    )
    phone = models.CharField(max_length=20, blank=True)
    description = models.CharField(max_length=255, blank=True)

    # Lifecycle
    initiated_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True)
    raw_request = models.JSONField(default=dict, blank=True)
    raw_response = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'pay_payment'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'purpose']),
            models.Index(fields=['user', 'status']),
            models.Index(fields=['task', 'purpose']),
            models.Index(fields=['worker', 'purpose']),
            models.Index(fields=['provider_ref']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['task', 'purpose'],
                condition=models.Q(purpose='TASK_ESCROW',
                                   status__in=['INITIATED', 'PENDING', 'SUCCEEDED']),
                name='unique_active_escrow_per_task',
            ),
            models.UniqueConstraint(
                fields=['task', 'worker', 'purpose'],
                condition=models.Q(purpose='WORKER_PAYOUT',
                                   status__in=['INITIATED', 'PENDING', 'SUCCEEDED']),
                name='unique_active_payout_per_task_worker',
            ),
        ]

    def __str__(self):
        return f"Payment<{self.purpose} {self.amount} {self.status}>"

    def mark_succeeded(self, receipt=''):
        self.status = PaymentStatus.SUCCEEDED
        self.completed_at = timezone.now()
        self.provider_receipt = receipt or self.provider_receipt
        self.save(update_fields=['status', 'completed_at', 'provider_receipt', 'updated_at'])

    def mark_failed(self, reason=''):
        self.status = PaymentStatus.FAILED
        self.failure_reason = (reason or '')[:2000]
        self.completed_at = timezone.now()
        self.save(update_fields=['status', 'failure_reason', 'completed_at', 'updated_at'])


# ============================================================
# MPESA CALLBACK LOG (raw)
# ============================================================

class MpesaCallback(models.Model):
    """
    Raw log of every callback we receive. Written first, then processed.
    Signature verification + idempotency by (provider_ref, kind).
    """
    class Kind(models.TextChoices):
        STK = 'STK', 'STK Push Result'
        C2B_CONFIRMATION = 'C2B_CONF', 'C2B Confirmation'
        B2C_RESULT = 'B2C_RESULT', 'B2C Result'
        B2C_TIMEOUT = 'B2C_TIMEOUT', 'B2C Timeout'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    provider_ref = models.CharField(max_length=120, blank=True, db_index=True)
    signature_ok = models.BooleanField(default=False)
    payload = models.JSONField(default=dict)
    processed = models.BooleanField(default=False)
    processed_at = models.DateTimeField(null=True, blank=True)
    processing_error = models.TextField(blank=True)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'pay_mpesa_callback'
        ordering = ['-received_at']
        indexes = [
            models.Index(fields=['kind', 'provider_ref']),
            models.Index(fields=['processed']),
        ]

    def __str__(self):
        return f"Callback<{self.kind} {self.provider_ref or '—'}>"


# ============================================================
# LEDGER (double entry)
# ============================================================

class LedgerAccount(models.Model):
    """
    An account in the double-entry ledger. User wallets are mirrored as
    USER_WALLET accounts; platform cash/escrow/fees are singletons per currency.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=120, unique=True, db_index=True,
                            help_text='e.g. USER_WALLET:<uuid>, ESCROW:KES')
    account_type = models.CharField(max_length=20, choices=LedgerAccountType.choices)
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.KES
    )
    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.CASCADE, related_name='ledger_accounts'
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'pay_ledger_account'
        ordering = ['account_type', 'code']

    def __str__(self):
        return f"Account<{self.code}>"


class LedgerEntry(models.Model):
    """
    A single balanced journal entry (one 'transaction').
    All LedgerLines on an entry must sum to zero (debits = credits).
    Idempotent via `idempotency_key`.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idempotency_key = models.CharField(max_length=120, unique=True)
    payment = models.ForeignKey(
        Payment, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='ledger_entries'
    )
    memo = models.CharField(max_length=255, blank=True)
    posted_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'pay_ledger_entry'
        ordering = ['-posted_at']
        indexes = [models.Index(fields=['posted_at'])]

    def __str__(self):
        return f"Entry<{self.idempotency_key}>"


class LedgerLine(models.Model):
    """
    One debit or credit line on a LedgerEntry.
    Amounts are stored positive; direction tells which side.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entry = models.ForeignKey(
        LedgerEntry, on_delete=models.CASCADE, related_name='lines'
    )
    account = models.ForeignKey(
        LedgerAccount, on_delete=models.PROTECT, related_name='lines'
    )
    direction = models.CharField(max_length=6, choices=LedgerDirection.choices)
    amount = models.DecimalField(
        max_digits=14, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'pay_ledger_line'
        ordering = ['entry_id', 'created_at']
        indexes = [
            models.Index(fields=['account', 'direction']),
            models.Index(fields=['entry']),
        ]

    def __str__(self):
        return f"{self.direction} {self.amount} on {self.account.code}"


# ============================================================
# PAYOUTS (worker earnings)
# ============================================================

class Payout(models.Model):
    """
    A request to pay a worker for a completed task.
    Created when a task reaches APPROVED, marked PAID once M-Pesa B2C succeeds.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.OneToOneField(
        Payment, on_delete=models.PROTECT, related_name='payout'
    )
    task = models.ForeignKey(
        Task, on_delete=models.PROTECT, related_name='payouts'
    )
    worker = models.ForeignKey(
        WorkerProfile, on_delete=models.PROTECT, related_name='payout_records'
    )
    amount = models.DecimalField(
        max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal('1.00'))]
    )
    fee_amount = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00')
    )
    net_amount = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00')
    )
    status = models.CharField(
        max_length=20, choices=PayoutStatus.choices, default=PayoutStatus.QUEUED
    )
    retry_count = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    queued_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'pay_payout'
        ordering = ['-queued_at']
        indexes = [
            models.Index(fields=['status', 'queued_at']),
            models.Index(fields=['worker', 'status']),
        ]

    def __str__(self):
        return f"Payout<{self.worker_id} {self.amount} {self.status}>"

    def mark_paid(self):
        self.status = PayoutStatus.PAID
        self.paid_at = timezone.now()
        self.save(update_fields=['status', 'paid_at'])

    def mark_failed(self, reason=''):
        self.status = PayoutStatus.FAILED
        self.last_error = (reason or '')[:2000]
        self.retry_count = self.retry_count + 1
        self.save(update_fields=['status', 'last_error', 'retry_count'])


# ============================================================
# RECONCILIATION
# ============================================================

class ReconciliationRun(models.Model):
    """
    Daily job output: count of payments in each terminal state and any
    mismatches between ledger and external provider statement.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run_at = models.DateTimeField(auto_now_add=True)
    period_start = models.DateField()
    period_end = models.DateField()
    payments_checked = models.PositiveIntegerField(default=0)
    mismatches = models.JSONField(default=list, blank=True)
    ledger_balanced = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = 'pay_reconciliation_run'
        ordering = ['-run_at']

    def __str__(self):
        return f"Recon<{self.period_start}..{self.period_end}>"