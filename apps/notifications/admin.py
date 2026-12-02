from django.contrib import admin
from django.utils.html import format_html
from .models import (
    NotificationTemplate, NotificationPreference, QuietHours,
    Notification, DeviceToken, DigestRun, DigestPreference,
    NotificationStatus, Channel,
)


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(admin.ModelAdmin):
    list_display = ('event_type', 'channel', 'language', 'version',
                    'priority', 'is_active', 'updated_at')
    list_filter = ('event_type', 'channel', 'language', 'is_active', 'priority')
    search_fields = ('event_type', 'title', 'subject', 'body')
    readonly_fields = ('id', 'created_at', 'updated_at')


class NotificationPreferenceInline(admin.TabularInline):
    model = NotificationPreference
    extra = 0
    fields = ('event_type', 'channel', 'enabled')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'event_type', 'channel', 'status_badge',
                    'priority', 'retry_count', 'scheduled_for', 'sent_at')
    list_filter = ('event_type', 'channel', 'status', 'priority', 'quiet_hours_applied')
    search_fields = ('id', 'user__phone', 'title', 'body', 'context_id', 'provider_ref')
    readonly_fields = ('id', 'dedup_key', 'template', 'title', 'subject', 'body',
                       'body_html', 'payload', 'to_address', 'provider_ref',
                       'sent_at', 'delivered_at', 'failure_reason',
                       'retry_count', 'next_retry_at', 'created_at', 'updated_at')
    list_select_related = ('user', 'template')
    date_hierarchy = 'created_at'
    actions = ['action_retry', 'action_cancel']

    def status_badge(self, obj):
        colors = {
            NotificationStatus.QUEUED: '#9ca3af',
            NotificationStatus.SENDING: '#3b82f6',
            NotificationStatus.SENT: '#0ea5e9',
            NotificationStatus.DELIVERED: '#16a34a',
            NotificationStatus.FAILED: '#dc2626',
            NotificationStatus.CANCELLED: '#6b7280',
            NotificationStatus.SUPPRESSED: '#a855f7',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'

    @admin.action(description='Re-queue selected notifications')
    def action_retry(self, request, queryset):
        n = 0
        for obj in queryset.filter(status__in=[NotificationStatus.FAILED, NotificationStatus.CANCELLED]):
            obj.status = NotificationStatus.QUEUED
            obj.next_retry_at = None
            obj.save(update_fields=['status', 'next_retry_at', 'updated_at'])
            n += 1
        self.message_user(request, f'{n} requeued.')

    @admin.action(description='Cancel selected notifications')
    def action_cancel(self, request, queryset):
        n = 0
        for obj in queryset.exclude(status__in=[NotificationStatus.SENT, NotificationStatus.DELIVERED]):
            obj.mark_cancelled()
            n += 1
        self.message_user(request, f'{n} cancelled.')


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = ('user', 'event_type', 'channel', 'enabled', 'updated_at')
    list_filter = ('event_type', 'channel', 'enabled')
    search_fields = ('user__phone',)


@admin.register(QuietHours)
class QuietHoursAdmin(admin.ModelAdmin):
    list_display = ('user', 'enabled', 'start_time', 'end_time', 'allow_critical', 'timezone')
    list_filter = ('enabled',)


@admin.register(DeviceToken)
class DeviceTokenAdmin(admin.ModelAdmin):
    list_display = ('user', 'platform', 'is_active', 'token_tail', 'last_seen_at')
    list_filter = ('platform', 'is_active')
    search_fields = ('user__phone', 'token')

    def token_tail(self, obj):
        return f"…{obj.token[-8:]}"
    token_tail.short_description = 'Token'


@admin.register(DigestRun)
class DigestRunAdmin(admin.ModelAdmin):
    list_display = ('user', 'period_start', 'period_end', 'notification_count',
                    'channel', 'status', 'sent_at')
    list_filter = ('status', 'channel')
    search_fields = ('user__phone',)
    readonly_fields = ('id', 'created_at')


@admin.register(DigestPreference)
class DigestPreferenceAdmin(admin.ModelAdmin):
    list_display = ('user', 'enabled', 'frequency', 'send_time', 'channel')
    list_filter = ('enabled', 'frequency')