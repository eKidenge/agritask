from django.contrib import admin
from django.utils.html import format_html
from .models import Submission, SubmissionFile, SubmissionMetadata, SubmissionStatus


class SubmissionFileInline(admin.TabularInline):
    model = SubmissionFile
    extra = 0
    readonly_fields = ('size_bytes', 'sha256', 'width', 'height', 'phash', 'created_at')
    can_delete = True


class SubmissionMetadataInline(admin.StackedInline):
    model = SubmissionMetadata
    extra = 0
    can_delete = False


@admin.register(Submission)
class SubmissionAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'task_title', 'worker_phone', 'status_badge',
        'file_count', 'has_gps', 'synced_at',
    )
    list_filter = ('status', 'synced_at')
    search_fields = (
        'id', 'client_uuid', 'task__title',
        'worker__user__phone', 'label_value',
    )
    readonly_fields = (
        'id', 'client_uuid', 'synced_at', 'created_at', 'updated_at',
    )
    inlines = [SubmissionFileInline, SubmissionMetadataInline]
    list_select_related = ('task', 'worker__user')

    fieldsets = (
        (None, {'fields': ('id', 'client_uuid', 'task', 'worker')}),
        ('Answer', {'fields': ('label_value', 'notes', 'data')}),
        ('GPS', {'fields': ('worker_lat', 'worker_lng', 'gps_accuracy_m')}),
        ('Status', {'fields': ('status', 'rejection_reason')}),
        ('Sync', {'fields': ('client_created_at', 'synced_at', 'offline_attempts')}),
        ('Audit', {'fields': ('created_at', 'updated_at')}),
    )

    def status_badge(self, obj):
        colors = {
            SubmissionStatus.DRAFT: '#999',
            SubmissionStatus.SYNCED: '#3b82f6',
            SubmissionStatus.VALIDATED: '#22c55e',
            SubmissionStatus.INVALID: '#dc2626',
            SubmissionStatus.UNDER_REVIEW: '#eab308',
            SubmissionStatus.ACCEPTED: '#16a34a',
            SubmissionStatus.REJECTED: '#b91c1c',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'

    def task_title(self, obj):
        return obj.task.title
    task_title.short_description = 'Task'

    def worker_phone(self, obj):
        return obj.worker.user.phone
    worker_phone.short_description = 'Worker'

    def file_count(self, obj):
        return obj.files.count()
    file_count.short_description = 'Files'

    def has_gps(self, obj):
        return bool(obj.worker_lat and obj.worker_lng)
    has_gps.boolean = True
    has_gps.short_description = 'GPS'


@admin.register(SubmissionFile)
class SubmissionFileAdmin(admin.ModelAdmin):
    list_display = ('id', 'submission', 'file_type', 'original_name', 'size_bytes', 'has_sha', 'created_at')
    list_filter = ('file_type',)
    search_fields = ('submission__id', 'original_name', 'sha256')
    readonly_fields = ('size_bytes', 'sha256', 'width', 'height', 'phash', 'created_at')

    def has_sha(self, obj):
        return bool(obj.sha256)
    has_sha.boolean = True
    has_sha.short_description = 'SHA-256'


@admin.register(SubmissionMetadata)
class SubmissionMetadataAdmin(admin.ModelAdmin):
    list_display = ('submission', 'device_model', 'os_version', 'network_type', 'created_at')
    search_fields = ('submission__id', 'device_model', 'network_type')