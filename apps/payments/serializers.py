from rest_framework import serializers
from .models import (
    Wallet, Payment, Payout, MpesaCallback, LedgerAccount, LedgerEntry, LedgerLine,
    ReconciliationRun, PaymentPurpose, PaymentStatus, PayoutStatus,
)


class WalletSerializer(serializers.ModelSerializer):
    available = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = Wallet
        fields = [
            'id', 'currency', 'balance', 'pending_in', 'pending_out',
            'available', 'is_frozen', 'created_at', 'updated_at',
        ]
        read_only_fields = fields


class PaymentSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    purpose_display = serializers.CharField(source='get_purpose_display', read_only=True)

    class Meta:
        model = Payment
        fields = [
            'id', 'idempotency_key', 'user', 'task', 'worker',
            'provider', 'purpose', 'purpose_display', 'status', 'status_display',
            'currency', 'amount', 'fee_amount', 'net_amount',
            'provider_ref', 'provider_receipt', 'phone', 'description',
            'initiated_at', 'completed_at', 'failure_reason',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'idempotency_key', 'user', 'task', 'worker',
            'provider', 'purpose', 'status', 'currency', 'amount', 'fee_amount',
            'net_amount', 'provider_ref', 'provider_receipt', 'phone',
            'initiated_at', 'completed_at', 'failure_reason',
            'created_at', 'updated_at',
        ]


class PayoutSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    worker_phone = serializers.CharField(source='worker.user.phone', read_only=True)

    class Meta:
        model = Payout
        fields = [
            'id', 'payment', 'task', 'worker', 'worker_phone',
            'amount', 'fee_amount', 'net_amount',
            'status', 'status_display', 'retry_count', 'last_error',
            'queued_at', 'paid_at',
        ]
        read_only_fields = fields


class MpesaCallbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = MpesaCallback
        fields = [
            'id', 'kind', 'provider_ref', 'signature_ok',
            'processed', 'processed_at', 'processing_error',
            'payload', 'received_at',
        ]
        read_only_fields = fields


class LedgerLineSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source='account.code', read_only=True)

    class Meta:
        model = LedgerLine
        fields = ['id', 'account_code', 'direction', 'amount', 'created_at']
        read_only_fields = fields


class LedgerEntrySerializer(serializers.ModelSerializer):
    lines = LedgerLineSerializer(many=True, read_only=True)

    class Meta:
        model = LedgerEntry
        fields = ['id', 'idempotency_key', 'payment', 'memo', 'posted_at', 'lines']
        read_only_fields = fields


class LedgerAccountSerializer(serializers.ModelSerializer):
    balance = serializers.SerializerMethodField()

    class Meta:
        model = LedgerAccount
        fields = ['id', 'code', 'account_type', 'currency', 'user', 'is_active', 'balance']
        read_only_fields = fields

    def get_balance(self, obj):
        from .ledger import balance_for_account
        return str(balance_for_account(obj))


class InitiateEscrowSerializer(serializers.Serializer):
    task = serializers.UUIDField()


class InitiatePayoutSerializer(serializers.Serializer):
    task = serializers.UUIDField()
    worker = serializers.UUIDField()


class TopupSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value='1.00')
    phone = serializers.CharField(max_length=20)


class WithdrawSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value='1.00')


class ReconciliationRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReconciliationRun
        fields = [
            'id', 'run_at', 'period_start', 'period_end',
            'payments_checked', 'mismatches', 'ledger_balanced', 'notes',
        ]
        read_only_fields = fields