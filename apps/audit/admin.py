from django.contrib import admin
from django.utils.html import format_html

from .models import (
    AuditLog, AuditedModel, SensitiveRead,
    AuditAction, AuditSeverity,
)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = (
        'occurred_at', 'severity_badge', 'action', 'model_label',
        'object_pk', 'actor', 'ip', 'short_request_id',
    )
    list_filter = ('severity', 'action', 'model_label')
    search_fields = ('model_label', 'object_pk', 'actor_repr',
                     'ip', 'request_id')
    date_hierarchy = 'occurred_at'
    list_select_related = ('actor',)
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def severity_badge(self, obj):
        colors = {
            AuditSeverity.INFO: '#0ea5e9',
            AuditSeverity.WARN: '#f59e0b',
            AuditSeverity.CRITICAL: '#dc2626',
        }
        c = colors.get(obj.severity, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_severity_display(),
        )
    severity_badge.short_description = 'Severity'

    def short_request_id(self, obj):
        return str(obj.request_id)[:8] + '…' if obj.request_id else '—'
    short_request_id.short_description = 'Request'


@admin.register(AuditedModel)
class AuditedModelAdmin(admin.ModelAdmin):
    list_display = ('model_label', 'enabled', 'log_reads', 'created_at')
    list_filter = ('enabled', 'log_reads')
    search_fields = ('model_label', 'notes')
    readonly_fields = ('id', 'created_at')


@admin.register(SensitiveRead)
class SensitiveReadAdmin(admin.ModelAdmin):
    list_display = ('occurred_at', 'domain', 'actor', 'resource_id',
                    'ip', 'short_request_id')
    list_filter = ('domain',)
    search_fields = ('resource_id', 'actor__phone', 'ip')
    date_hierarchy = 'occurred_at'
    readonly_fields = [f.name for f in SensitiveRead._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def short_request_id(self, obj):
        return str(obj.request_id)[:8] + '…' if obj.request_id else '—'
    short_request_id.short_description = 'Request'