from django.contrib import admin
from django.utils.html import format_html
from .models import (
    Wallet, Payment, Payout, MpesaCallback,
    LedgerAccount, LedgerEntry, LedgerLine, ReconciliationRun,
    PaymentStatus, PaymentPurpose, PayoutStatus,
)


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ('user', 'currency', 'balance', 'pending_out', 'available_display',
                    'is_frozen', 'updated_at')
    list_filter = ('currency', 'is_frozen')
    search_fields = ('user__phone', 'user__full_name')
    readonly_fields = ('id', 'balance', 'pending_in', 'pending_out',
                       'created_at', 'updated_at')

    def available_display(self, obj):
        return f"{obj.available}"
    available_display.short_description = 'Available'


class PayoutInline(admin.StackedInline):
    model = Payout
    extra = 0
    can_delete = False
    readonly_fields = ('amount', 'fee_amount', 'net_amount', 'status',
                       'retry_count', 'last_error', 'queued_at', 'paid_at')


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('id', 'purpose', 'status_badge', 'amount', 'fee_amount',
                    'net_amount', 'user', 'task', 'provider_ref_short',
                    'initiated_at', 'completed_at')
    list_filter = ('purpose', 'status', 'provider', 'currency')
    search_fields = ('id', 'idempotency_key', 'provider_ref',
                     'provider_receipt', 'user__phone', 'task__id')
    readonly_fields = (
        'id', 'idempotency_key', 'provider_ref', 'provider_receipt',
        'initiated_at', 'completed_at', 'raw_request', 'raw_response',
        'created_at', 'updated_at',
    )
    list_select_related = ('user', 'task', 'worker')

    def status_badge(self, obj):
        colors = {
            PaymentStatus.INITIATED: '#9ca3af',
            PaymentStatus.PENDING: '#3b82f6',
            PaymentStatus.SUCCEEDED: '#16a34a',
            PaymentStatus.FAILED: '#dc2626',
            PaymentStatus.CANCELLED: '#6b7280',
            PaymentStatus.REFUNDED: '#a855f7',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'

    def provider_ref_short(self, obj):
        return (obj.provider_ref or '—')[:16]
    provider_ref_short.short_description = 'Ref'


@admin.register(Payout)
class PayoutAdmin(admin.ModelAdmin):
    list_display = ('id', 'task', 'worker', 'amount', 'fee_amount', 'net_amount',
                    'status_badge', 'retry_count', 'queued_at', 'paid_at')
    list_filter = ('status',)
    search_fields = ('id', 'task__id', 'worker__user__phone')
    readonly_fields = ('id', 'queued_at', 'paid_at', 'payment', 'task', 'worker',
                       'amount', 'fee_amount', 'net_amount')

    def status_badge(self, obj):
        colors = {
            PayoutStatus.QUEUED: '#9ca3af',
            PayoutStatus.PROCESSING: '#3b82f6',
            PayoutStatus.PAID: '#16a34a',
            PayoutStatus.FAILED: '#dc2626',
            PayoutStatus.REVERSED: '#a855f7',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'


@admin.register(MpesaCallback)
class MpesaCallbackAdmin(admin.ModelAdmin):
    list_display = ('id', 'kind', 'provider_ref', 'signature_ok',
                    'processed', 'processed_at', 'received_at')
    list_filter = ('kind', 'processed', 'signature_ok')
    search_fields = ('id', 'provider_ref', 'processing_error')
    readonly_fields = ('id', 'received_at', 'processed_at', 'payload')


class LedgerLineInline(admin.TabularInline):
    model = LedgerLine
    extra = 0
    can_delete = False
    readonly_fields = ('account', 'direction', 'amount', 'created_at')


@admin.register(LedgerEntry)
class LedgerEntryAdmin(admin.ModelAdmin):
    list_display = ('id', 'idempotency_key', 'memo', 'payment', 'posted_at')
    list_filter = ('posted_at',)
    search_fields = ('id', 'idempotency_key', 'memo', 'payment__id')
    readonly_fields = ('id', 'idempotency_key', 'payment', 'memo',
                       'posted_at', 'created_at')
    inlines = [LedgerLineInline]
    date_hierarchy = 'posted_at'


@admin.register(LedgerAccount)
class LedgerAccountAdmin(admin.ModelAdmin):
    list_display = ('code', 'account_type', 'currency', 'user', 'is_active',
                    'balance_display')
    list_filter = ('account_type', 'currency', 'is_active')
    search_fields = ('code', 'user__phone')
    readonly_fields = ('id', 'code', 'account_type', 'currency', 'user',
                       'is_active', 'created_at')

    def balance_display(self, obj):
        from .ledger import balance_for_account
        return balance_for_account(obj)
    balance_display.short_description = 'Balance (debit - credit)'


@admin.register(ReconciliationRun)
class ReconciliationRunAdmin(admin.ModelAdmin):
    list_display = ('id', 'period_start', 'period_end', 'payments_checked',
                    'ledger_balanced', 'run_at')
    list_filter = ('ledger_balanced',)
    readonly_fields = ('id', 'run_at', 'period_start', 'period_end',
                       'payments_checked', 'mismatches', 'ledger_balanced', 'notes')