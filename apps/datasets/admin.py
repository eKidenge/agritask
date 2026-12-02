from django.contrib import admin
from django.utils.html import format_html

from .models import (
    ConsentRecord, Dataset, DatasetVersion, ProvenanceNode,
    ExportJob, DatasetAccessLog, ConsentStatus, DatasetStatus, ExportStatus,
)


@admin.register(ConsentRecord)
class ConsentRecordAdmin(admin.ModelAdmin):
    list_display = ('user', 'purpose', 'status', 'version',
                    'granted_at', 'expires_at')
    list_filter = ('purpose', 'status', 'version')
    search_fields = ('user__phone', 'user__email')
    readonly_fields = ('id', 'created_at', 'updated_at',
                       'granted_at', 'revoked_at', 'evidence')
    date_hierarchy = 'granted_at'


class DatasetVersionInline(admin.TabularInline):
    model = DatasetVersion
    extra = 0
    can_delete = False
    fields = ('number', 'status', 'row_count', 'size_bytes', 'built_at', 'frozen_at')
    readonly_fields = fields


@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ('slug', 'name', 'access_tier', 'anonymization_level',
                    'status', 'current_version_display', 'updated_at')
    list_filter = ('access_tier', 'anonymization_level', 'status')
    search_fields = ('slug', 'name', 'description')
    prepopulated_fields = {'slug': ('name',)}
    readonly_fields = ('id', 'created_at', 'updated_at')
    inlines = [DatasetVersionInline]

    def current_version_display(self, obj):
        n = obj.current_version_number()
        return f'v{n}' if n else '—'
    current_version_display.short_description = 'Current'


@admin.register(DatasetVersion)
class DatasetVersionAdmin(admin.ModelAdmin):
    list_display = ('dataset', 'number', 'status', 'row_count',
                    'size_bytes', 'built_at', 'frozen_at')
    list_filter = ('status', 'dataset')
    search_fields = ('dataset__slug',)
    readonly_fields = ('id', 'created_at', 'built_at', 'frozen_at',
                       'manifest', 'row_count', 'size_bytes')


@admin.register(ProvenanceNode)
class ProvenanceNodeAdmin(admin.ModelAdmin):
    list_display = ('node_type', 'label', 'version', 'created_at')
    list_filter = ('node_type',)
    search_fields = ('label', 'version__dataset__slug')
    readonly_fields = ('id', 'created_at')


@admin.register(ExportJob)
class ExportJobAdmin(admin.ModelAdmin):
    list_display = ('id', 'version', 'format', 'anonymization',
                    'status_badge', 'row_count', 'file_size_bytes',
                    'completed_at')
    list_filter = ('format', 'anonymization', 'status')
    search_fields = ('id', 'version__dataset__slug', 'sha256')
    readonly_fields = ('id', 'created_at', 'started_at', 'completed_at',
                       'file_path', 'file_size_bytes', 'row_count', 'sha256',
                       'error')

    def status_badge(self, obj):
        colors = {
            ExportStatus.QUEUED: '#9ca3af',
            ExportStatus.RUNNING: '#3b82f6',
            ExportStatus.COMPLETED: '#16a34a',
            ExportStatus.FAILED: '#dc2626',
            ExportStatus.CANCELLED: '#6b7280',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'


@admin.register(DatasetAccessLog)
class DatasetAccessLogAdmin(admin.ModelAdmin):
    list_display = ('dataset', 'action', 'user', 'ip', 'occurred_at')
    list_filter = ('action',)
    search_fields = ('dataset__slug', 'user__phone', 'ip')
    readonly_fields = ('id', 'occurred_at')
    date_hierarchy = 'occurred_at'