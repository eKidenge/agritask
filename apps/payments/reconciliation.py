"""
Daily reconciliation. Compares ledger totals and flags anomalies.
Runs via management command / cron. Returns a ReconciliationRun.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Sum

from .models import (
    Payment, PaymentStatus, PaymentPurpose, LedgerEntry, LedgerLine,
    LedgerDirection, ReconciliationRun,
)


def reconcile(period_start: date, period_end: date):
    payments = Payment.objects.filter(
        created_at__date__gte=period_start,
        created_at__date__lte=period_end,
    )

    checked = payments.count()
    mismatches = []

    # 1. Every SUCCEEDED payment should have at least one ledger entry.
    for p in payments.filter(status=PaymentStatus.SUCCEEDED):
        if not p.ledger_entries.exists():
            mismatches.append({
                'payment_id': str(p.id),
                'reason': 'succeeded_without_ledger',
            })

    # 2. Every ledger entry must balance (already validated on post but re-check).
    entries = LedgerEntry.objects.filter(
        posted_at__date__gte=period_start,
        posted_at__date__lte=period_end,
    )
    for e in entries.prefetch_related('lines'):
        d = sum((l.amount for l in e.lines.all() if l.direction == LedgerDirection.DEBIT),
                Decimal('0.00'))
        c = sum((l.amount for l in e.lines.all() if l.direction == LedgerDirection.CREDIT),
                Decimal('0.00'))
        if d != c:
            mismatches.append({
                'entry_id': str(e.id),
                'reason': 'unbalanced_entry',
                'debits': str(d), 'credits': str(c),
            })

    run = ReconciliationRun.objects.create(
        period_start=period_start,
        period_end=period_end,
        payments_checked=checked,
        mismatches=mismatches,
        ledger_balanced=(len(mismatches) == 0),
    )
    return run


def daily():
    today = date.today()
    return reconcile(today - timedelta(days=1), today)