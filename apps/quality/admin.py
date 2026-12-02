from django.contrib import admin
from django.utils.html import format_html
from .models import (
    QualityCheck, QualityScore, QualityReview, QualityRule,
    CheckType, CheckStatus,
)


class QualityCheckInline(admin.TabularInline):
    model = QualityCheck
    extra = 0
    readonly_fields = ('check_type', 'status', 'score', 'detail', 'is_blocking', 'created_at')
    can_delete = False


@admin.register(QualityCheck)
class QualityCheckAdmin(admin.ModelAdmin):
    list_display = ('submission', 'check_type', 'status_badge', 'score', 'is_blocking', 'created_at')
    list_filter = ('check_type', 'status', 'is_blocking')
    search_fields = ('submission__id', 'detail')
    readonly_fields = ('created_at',)

    def status_badge(self, obj):
        colors = {
            CheckStatus.PASSED: '#16a34a',
            CheckStatus.FAILED: '#dc2626',
            CheckStatus.WARNING: '#eab308',
            CheckStatus.SKIPPED: '#6b7280',
            CheckStatus.PENDING: '#3b82f6',
        }
        c = colors.get(obj.status, '#333')
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;border-radius:10px;font-size:11px;">{}</span>',
            c, obj.get_status_display(),
        )
    status_badge.short_description = 'Status'


@admin.register(QualityScore)
class QualityScoreAdmin(admin.ModelAdmin):
    list_display = ('submission', 'total_score', 'is_passed', 'blocking_failures', 'warnings', 'computed_at')
    list_filter = ('is_passed',)
    search_fields = ('submission__id',)
    readonly_fields = ('computed_at', 'created_at', 'updated_at')


@admin.register(QualityReview)
class QualityReviewAdmin(admin.ModelAdmin):
    list_display = ('submission', 'reviewer', 'decision', 'created_at')
    list_filter = ('decision',)
    search_fields = ('submission__id', 'reviewer__phone', 'notes')
    readonly_fields = ('created_at',)


@admin.register(QualityRule)
class QualityRuleAdmin(admin.ModelAdmin):
    list_display = ('category', 'rule_name', 'value', 'is_active', 'updated_at')
    list_filter = ('category', 'rule_name', 'is_active')
    search_fields = ('rule_name', 'description')
    list_editable = ('value', 'is_active')