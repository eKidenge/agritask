---

## 5. `docs/mpesa_integration.md`

```markdown
# M-Pesa Integration (Safaricom Daraja)

AgriTask uses **M-Pesa STK Push** (C2B) for escrow funding and top-ups, and
**M-Pesa B2C** for worker payouts and wallet withdrawals.

All M-Pesa logic lives in `apps/payments/`:

- `mpesa.py` — provider adapter (stub + real Daraja)
- `callbacks.py` — thin wrappers around callback handling
- `services.py` — orchestrates escrow, payouts, callbacks
- `ledger.py` — double-entry bookkeeping
- `reconciliation.py` — daily integrity check

---

## Environments

| `MPESA_ENV` | Behaviour |
|---|---|
| `stub` | No HTTP calls. All escrow/payout settle inside the app immediately. **Default** |
| `sandbox` | Real calls to `https://sandbox.safaricom.co.ke` |
| `production` | Real calls to `https://api.safaricom.co.ke` |

Change one env var to switch.

---

## Getting Daraja credentials

1. Register at <https://developer.safaricom.co.ke>
2. Create an app
3. Note your:
   - **Consumer Key**
   - **Consumer Secret**
   - **Passkey** (for your shortcode)
   - **Shortcode** (Paybill or Till; sandbox is `174379`)
4. For B2C, request access + provide:
   - **Initiator Name**
   - **Security Credential** (encrypted initiator password — via Safaricom's cert)

---

## STK Push flow (customer pays into escrow)
Farmer calls POST /payments/escrow/initiate/

services.initiate_task_escrow(task, farmer)
→ creates Payment(status=INITIATED, purpose=TASK_ESCROW)
→ calls mpesa.stk_push(phone, amount, ref, desc)
→ provider returns CheckoutRequestID → stored as provider_ref
→ Payment.status = PENDING

Farmer enters PIN on their phone

Safaricom → POST /payments/mpesa/stk/callback/

handle_stk_callback(payload)
→ logs MpesaCallback (raw)
→ idempotency check (duplicate refs no-op)
→ finds Payment by provider_ref
→ success: _settle_escrow_success(payment)
→ Payment.mark_succeeded(receipt)
→ post_entry(
DEBIT PLATFORM_CASH amount
CREDIT ESCROW amount
)
→ task status moves to PAYMENT_PENDING? (only on APPROVED tasks)
→ failure: Payment.mark_failed(reason)

Response: {"ResultCode": 0, "ResultDesc": "Accepted"}


`idempotency_key` on the Payment (`escrow:<task_id>`) prevents double-charge on retries.

---

## B2C flow (payout to worker)
Task APPROVED → services.approve_task

services.create_payout_for_task(task, worker)
→ creates Payment(status=PENDING, purpose=WORKER_PAYOUT)
→ creates Payout(status=QUEUED)
→ post_entry(
DEBIT ESCROW gross
CREDIT WORKER_PAYABLE net
CREDIT PLATFORM_FEES fee
)

PAYOUT_MODE=mpesa → _settle_payout_via_b2c(payout)
→ calls mpesa.b2c_payout(phone, net_amount, remarks)
→ provider returns ConversationID → provider_ref
→ Payment.status = PENDING, Payout.status = PROCESSING

Safaricom → POST /payments/mpesa/b2c/result/

handle_b2c_result_callback(payload)
→ idempotency check
→ finds Payment by provider_ref
→ success: finalize_payout_success(payment, receipt)
→ Payment.mark_succeeded
→ post_entry(
DEBIT WORKER_PAYABLE net
CREDIT PLATFORM_CASH net
)
→ Payout.mark_paid()
→ task transitions PAYMENT_PENDING → PAID → COMPLETED
→ failure: Payment.mark_failed, Payout.mark_failed

Timeout endpoint handles late responses: /payments/mpesa/b2c/timeout/

text

`PAYOUT_MODE=wallet` skips B2C entirely and credits the worker's internal wallet
(`DEBIT WORKER_PAYABLE / CREDIT USER_WALLET`). Recommended for demos and tests.

---

## Callback signature / IP verification

Daraja does not natively sign callbacks. Recommended pattern (implemented in
`mpesa.verify_callback_signature`):

- Terminate TLS at your reverse proxy
- Configure `MPESA_ALLOWED_IPS` with Safaricom's published ranges
- If empty (dev), all IPs are accepted
- Always validate the JSON shape before processing

---

## Idempotency guarantees

- `Payment.idempotency_key` — unique on every create
- `LedgerEntry.idempotency_key` — unique; a second `post_entry` with the same key returns the existing row
- `MpesaCallback` — duplicate `(kind, provider_ref)` rows are logged but marked `processing_error='duplicate callback'` and skipped
- `_settle_escrow_success(payment)` no-ops if `payment.status == SUCCEEDED`

This means retried callbacks, double webhooks, or your own retries never move money twice.

---

## Reconciliation

`apps.payments.reconciliation.reconcile(start, end)`:

1. Every SUCCEEDED payment must have ≥ 1 ledger entry.
2. Every ledger entry must balance (debits == credits).

Produces a `ReconciliationRun` with any mismatches. Run daily:

python manage.py shell -c "
from datetime import date, timedelta
from apps.payments import reconciliation
today = date.today()
print(reconciliation.reconcile(today - timedelta(days=1), today))
"
For sandbox testing, override MPESA_ENV=sandbox and use the sandbox test
shortcode 600000 + Safaricom's simulator numbers.

Endpoint reference
Endpoint	Method	Purpose
/api/v1/payments/escrow/initiate/	POST	Fund a task
/api/v1/payments/payouts/initiate/	POST	Trigger payout
/api/v1/payments/wallet/topup/	POST	Wallet top-up
/api/v1/payments/wallet/withdraw/	POST	Wallet → M-Pesa
/api/v1/payments/mpesa/stk/callback/	POST	Safaricom → us (STK)
/api/v1/payments/mpesa/b2c/result/	POST	Safaricom → us (B2C success)
/api/v1/payments/mpesa/b2c/timeout/	POST	Safaricom → us (B2C timeout)
Testing without money
The safest way to exercise the whole flow:

MPESA_ENV=stub PAYOUT_MODE=wallet python manage.py test apps.payments
Or manually:

python manage.py shell -c "
from apps.payments import services
from apps.tasks.models import Task
t = Task.objects.filter(status='APPROVED').first()
p = services.initiate_task_escrow(t, t.created_by)
print('escrow:', p.status, p.provider_receipt)

from apps.workers.models import WorkerProfile
w = WorkerProfile.objects.first()
payout = services.create_payout_for_task(t, w)
print('payout:', payout.status, payout.amount, payout.net_amount)
"
