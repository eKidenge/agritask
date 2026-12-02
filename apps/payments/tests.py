"""
Celery-compatible stubs. All synchronous today.
"""
from . import services, reconciliation
from .models import Payment, PaymentStatus


def settle_stk_payment(payment_id, receipt=''):
    """For sandbox: force-settle an escrow without a real callback."""
    p = Payment.objects.get(pk=payment_id)
    if p.purpose == 'TASK_ESCROW':
        return services._settle_escrow_success(p, receipt=receipt or 'MANUAL-SETTLE')
    return p


def process_daily_reconciliation():
    return reconciliation.daily()


# When Celery is enabled:
# from celery import shared_task
# @shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
# def settle_stk_payment(self, payment_id, receipt=''):
#     ...