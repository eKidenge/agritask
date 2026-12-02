"""
Double-entry ledger primitives.

Rules:
  - Every entry has ≥ 2 lines.
  - Sum(DEBIT) == Sum(CREDIT) for the entry.
  - LedgerEntry is idempotent by idempotency_key.
  - Wallet.balance is updated in the same DB transaction as the lines.
"""
from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from .models import (
    LedgerAccount, LedgerEntry, LedgerLine, LedgerDirection,
    LedgerAccountType, Currency, Wallet, Payment,
)


def _platform_account(account_type, currency=Currency.KES):
    code = f"{account_type}:{currency}"
    acct, _ = LedgerAccount.objects.get_or_create(
        code=code,
        defaults={'account_type': account_type, 'currency': currency},
    )
    return acct


def _user_wallet_account(user, currency=Currency.KES):
    code = f"USER_WALLET:{user.id}"
    acct, _ = LedgerAccount.objects.get_or_create(
        code=code,
        defaults={
            'account_type': LedgerAccountType.USER_WALLET,
            'currency': currency,
            'user': user,
        },
    )
    return acct


def _worker_payable_account(worker, currency=Currency.KES):
    code = f"WORKER_PAYABLE:{worker.id}"
    acct, _ = LedgerAccount.objects.get_or_create(
        code=code,
        defaults={
            'account_type': LedgerAccountType.WORKER_PAYABLE,
            'currency': currency,
            'user': worker.user,
        },
    )
    return acct


def escrow_account(currency=Currency.KES):
    return _platform_account(LedgerAccountType.ESCROW, currency)


def cash_account(currency=Currency.KES):
    return _platform_account(LedgerAccountType.PLATFORM_CASH, currency)


def fees_account(currency=Currency.KES):
    return _platform_account(LedgerAccountType.PLATFORM_FEES, currency)


def wallet_account(user, currency=Currency.KES):
    return _user_wallet_account(user, currency)


def worker_payable_account(worker, currency=Currency.KES):
    return _worker_payable_account(worker, currency)


def _validate_balanced(lines):
    debits = sum((l['amount'] for l in lines if l['direction'] == LedgerDirection.DEBIT),
                 Decimal('0.00'))
    credits = sum((l['amount'] for l in lines if l['direction'] == LedgerDirection.CREDIT),
                  Decimal('0.00'))
    if debits != credits:
        raise ValueError(f"Unbalanced entry: debits={debits} credits={credits}")
    if len(lines) < 2:
        raise ValueError("Entry must have at least two lines.")


@transaction.atomic
def post_entry(*, idempotency_key, lines, memo='', payment=None, posted_at=None):
    """
    lines = [
        {'account': LedgerAccount, 'direction': 'DEBIT', 'amount': Decimal},
        ...
    ]
    Returns the LedgerEntry (existing if idempotency_key already used).
    """
    existing = LedgerEntry.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing

    _validate_balanced(lines)

    entry = LedgerEntry.objects.create(
        idempotency_key=idempotency_key,
        payment=payment,
        memo=memo[:255],
        posted_at=posted_at or timezone.now(),
    )
    for l in lines:
        LedgerLine.objects.create(
            entry=entry,
            account=l['account'],
            direction=l['direction'],
            amount=l['amount'],
        )

    _update_wallets_for_entry(entry)
    return entry


def _update_wallets_for_entry(entry):
    """
    Reconcile the cached Wallet.balance for any USER_WALLET accounts touched.
    """
    touched = {}
    for line in entry.lines.select_related('account'):
        if line.account.account_type == LedgerAccountType.USER_WALLET and line.account.user_id:
            key = line.account.user_id
            if key not in touched:
                touched[key] = Decimal('0.00')
            delta = line.amount if line.direction == LedgerDirection.CREDIT else -line.amount
            touched[key] += delta

    for user_id, delta in touched.items():
        wallet, _ = Wallet.objects.select_for_update().get_or_create(
            user_id=user_id, defaults={}
        )
        wallet.balance = (wallet.balance or Decimal('0.00')) + delta
        wallet.save(update_fields=['balance', 'updated_at'])


def balance_for_account(account):
    """
    DEBIT adds to an account; CREDIT reduces. For platform asset accounts
    (CASH, ESCROW), positive balance = money held. For liabilities
    (USER_WALLET, WORKER_PAYABLE), we display as negative — callers
    interpret as needed. This is standard double-entry.
    """
    debits = sum((l.amount for l in account.lines.filter(direction=LedgerDirection.DEBIT)),
                 Decimal('0.00'))
    credits = sum((l.amount for l in account.lines.filter(direction=LedgerDirection.CREDIT)),
                  Decimal('0.00'))
    return debits - credits


def balance_for_wallet_user(user, currency=Currency.KES):
    acct = wallet_account(user, currency)
    return -balance_for_account(acct)  # liability reported as positive