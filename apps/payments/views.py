from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework import status as http_status

from apps.tasks.models import Task
from apps.workers.models import WorkerProfile

from .models import (
    Wallet, Payment, Payout, PaymentStatus, PaymentPurpose,
    LedgerEntry, LedgerAccount, ReconciliationRun, MpesaCallback,
)
from .serializers import (
    WalletSerializer, PaymentSerializer, PayoutSerializer,
    MpesaCallbackSerializer, LedgerEntrySerializer, LedgerAccountSerializer,
    InitiateEscrowSerializer, InitiatePayoutSerializer,
    TopupSerializer, WithdrawSerializer, ReconciliationRunSerializer,
)
from .permissions import IsFinanceAdmin
from . import services, mpesa, reconciliation
from .callbacks import on_stk, on_b2c_result, on_b2c_timeout


# ============================================================
# WALLET
# ============================================================

class MyWalletView(APIView):
    """GET /payments/wallet/me/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        w = services.get_or_create_wallet(request.user)
        return Response(WalletSerializer(w).data)


class WalletTopupView(APIView):
    """POST /payments/wallet/topup/ — {amount, phone}"""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        s = TopupSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            payment = services.topup_via_mpesa(
                request.user, s.validated_data['amount'], s.validated_data['phone']
            )
        except ValueError as e:
            return Response({'detail': str(e)}, status=400)
        return Response(PaymentSerializer(payment).data, status=201)


class WalletWithdrawView(APIView):
    """POST /payments/wallet/withdraw/ — {amount}"""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        s = WithdrawSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            payment = services.withdraw_from_wallet(
                request.user, s.validated_data['amount']
            )
        except ValueError as e:
            return Response({'detail': str(e)}, status=400)
        return Response(PaymentSerializer(payment).data, status=201)


# ============================================================
# PAYMENTS (escrow / payout creation)
# ============================================================

class EscrowInitiateView(APIView):
    """POST /payments/escrow/initiate/ — {task}"""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        s = InitiateEscrowSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            task = Task.objects.get(pk=s.validated_data['task'])
        except Task.DoesNotExist:
            return Response({'detail': 'Task not found.'}, status=404)
        if task.created_by_id != request.user.id and not request.user.is_admin_role:
            return Response({'detail': 'Not your task.'}, status=403)
        try:
            payment = services.initiate_task_escrow(task, request.user)
        except ValueError as e:
            return Response({'detail': str(e)}, status=400)
        return Response(PaymentSerializer(payment).data, status=201)


class PayoutInitiateView(APIView):
    """POST /payments/payouts/initiate/ — {task, worker} (admin or task owner)"""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        s = InitiatePayoutSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            task = Task.objects.get(pk=s.validated_data['task'])
            worker = WorkerProfile.objects.get(pk=s.validated_data['worker'])
        except (Task.DoesNotExist, WorkerProfile.DoesNotExist):
            return Response({'detail': 'Task or worker not found.'}, status=404)
        if task.created_by_id != request.user.id and not request.user.is_admin_role:
            return Response({'detail': 'Not permitted.'}, status=403)
        try:
            payout = services.create_payout_for_task(task, worker)
        except ValueError as e:
            return Response({'detail': str(e)}, status=400)
        return Response(PayoutSerializer(payout).data, status=201)


class PaymentListView(APIView):
    """GET /payments/ — mine (or all for admin). Filters: purpose/status/task"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Payment.objects.select_related('user', 'task', 'worker')
        if not request.user.is_admin_role:
            qs = qs.filter(user=request.user)
        for f in ('purpose', 'status'):
            v = request.query_params.get(f)
            if v:
                qs = qs.filter(**{f: v})
        task_id = request.query_params.get('task')
        if task_id:
            qs = qs.filter(task_id=task_id)
        return Response(PaymentSerializer(qs[:200], many=True).data)


class PaymentDetailView(APIView):
    """GET /payments/<uuid:pk>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            p = Payment.objects.get(pk=pk)
        except Payment.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if p.user_id != request.user.id and not request.user.is_admin_role:
            return Response({'detail': 'Not permitted.'}, status=403)
        return Response(PaymentSerializer(p).data)


class PayoutListView(APIView):
    """GET /payments/payouts/ — mine (worker) or all (admin)"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Payout.objects.select_related('worker__user', 'task')
        if request.user.is_admin_role:
            pass
        elif request.user.is_worker:
            qs = qs.filter(worker__user=request.user)
        else:
            return Response({'detail': 'Not permitted.'}, status=403)
        return Response(PayoutSerializer(qs[:200], many=True).data)


# ============================================================
# MPESA CALLBACKS
# ============================================================

class STKCallbackView(APIView):
    """POST /payments/mpesa/stk/callback/ — Safaricom → us."""
    authentication_classes = []   # no auth; verified by IP/signature
    permission_classes = [AllowAny]

    def post(self, request):
        raw_ok = mpesa.verify_callback_signature(request)
        cb = on_stk(request.data, raw_ok=raw_ok)
        return Response({'ResultCode': 0, 'ResultDesc': 'Accepted'})


class B2CResultCallbackView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        raw_ok = mpesa.verify_callback_signature(request)
        cb = on_b2c_result(request.data, raw_ok=raw_ok)
        return Response({'ResultCode': 0, 'ResultDesc': 'Accepted'})


class B2CTimeoutCallbackView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        raw_ok = mpesa.verify_callback_signature(request)
        cb = on_b2c_timeout(request.data, raw_ok=raw_ok)
        return Response({'ResultCode': 0, 'ResultDesc': 'Accepted'})


class MpesaCallbackListView(APIView):
    """GET /payments/mpesa/callbacks/ — admin audit."""
    permission_classes = [IsAuthenticated, IsFinanceAdmin]

    def get(self, request):
        qs = MpesaCallback.objects.all()
        kind = request.query_params.get('kind')
        if kind:
            qs = qs.filter(kind=kind)
        return Response(MpesaCallbackSerializer(qs[:200], many=True).data)


# ============================================================
# LEDGER (admin)
# ============================================================

class LedgerAccountListView(APIView):
    permission_classes = [IsAuthenticated, IsFinanceAdmin]

    def get(self, request):
        qs = LedgerAccount.objects.all()
        atype = request.query_params.get('account_type')
        if atype:
            qs = qs.filter(account_type=atype)
        return Response(LedgerAccountSerializer(qs[:200], many=True).data)


class LedgerEntryListView(APIView):
    permission_classes = [IsAuthenticated, IsFinanceAdmin]

    def get(self, request):
        qs = LedgerEntry.objects.prefetch_related('lines__account')
        payment_id = request.query_params.get('payment')
        if payment_id:
            qs = qs.filter(payment_id=payment_id)
        return Response(LedgerEntrySerializer(qs[:200], many=True).data)


# ============================================================
# RECONCILIATION (admin)
# ============================================================

class ReconciliationRunView(APIView):
    """POST /payments/reconciliation/run/ — {period_start, period_end}"""
    permission_classes = [IsAuthenticated, IsFinanceAdmin]

    def post(self, request):
        from datetime import date
        try:
            start = date.fromisoformat(request.data.get('period_start'))
            end = date.fromisoformat(request.data.get('period_end'))
        except (TypeError, ValueError):
            return Response({'detail': 'period_start and period_end required (YYYY-MM-DD).'},
                            status=400)
        run = reconciliation.reconcile(start, end)
        return Response(ReconciliationRunSerializer(run).data, status=201)


class ReconciliationListView(APIView):
    permission_classes = [IsAuthenticated, IsFinanceAdmin]

    def get(self, request):
        qs = ReconciliationRun.objects.all()[:100]
        return Response(ReconciliationRunSerializer(qs, many=True).data)