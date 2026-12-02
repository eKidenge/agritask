from django.contrib import admin
from django.utils.html import format_html
from .models import (
    AdvisoryTemplate, AdvisoryTranslation, Advisory, AdvisoryFeedback,
    WeatherSnapshot, WeatherAlert, RiskAssessment, AdvisoryGenerationRun,
    AdvisoryStatus, SeverityLevel, AdvisoryPriority,
)


class AdvisoryTranslationInline(admin.TabularInline):
    model = AdvisoryTranslation
    extra = 0
    fields = ('language', 'title')


@admin.register(AdvisoryTemplate)
class AdvisoryTemplateAdmin(admin.ModelAdmin):
    list_display = ('slug', 'category', 'trigger_label', 'crop',
                    'priority_badge', 'severity_badge', 'min_confidence',
                    'version', 'is_active')
    list_filter = ('category', 'priority', 'severity', 'is_active', 'crop')
    search_fields = ('slug', 'trigger_label', 'title')
    prepopulated_fields = {'slug': ('title',)}
    inlines = [AdvisoryTranslationInline]
    readonly_fields = ('id', 'created_at', 'updated_at')
    fieldsets = (
        (None, {'fields': ('id', 'slug', 'category', 'trigger_label', 'crop')}),
        ('Content', {'fields': ('title', 'body', 'actions', 'references')}),
        ('Rules', {'fields': ('priority', 'severity', 'min_confidence', 'validity_days')}),
        ('Publishing', {'fields': ('is_active', 'version', 'created_at', 'updated_at')}),
    )

    def priority_badge(self, obj):
        colors = {AdvisoryPriority.LOW: '#6b7280', AdvisoryPriority.MEDIUM: '#3b82f6',
                  AdvisoryPriority.HIGH: '#f59e0b', AdvisoryPriority.CRITICAL: '#dc2626'}
        c = colors.get(obj.priority, '#333')
        return format_html('<span style="background:{};color:#fff;padding:2px 8px;'
                           'border-radius:10px;font-size:11px;">{}</span>',
                           c, obj.get_priority_display())
    priority_badge.short_description = 'Priority'

    def severity_badge(self, obj):
        colors = {SeverityLevel.NONE: '#9ca3af', SeverityLevel.LOW: '#22c55e',
                  SeverityLevel.MODERATE: '#eab308', SeverityLevel.SEVERE: '#f97316',
                  SeverityLevel.CRITICAL: '#dc2626'}
        c = colors.get(obj.severity, '#333')
        return format_html('<span style="background:{};color:#fff;padding:2px 8px;'
                           'border-radius:10px;font-size:11px;">{}</span>',
                           c, obj.get_severity_display())
    severity_badge.short_description = 'Severity'


class AdvisoryFeedbackInline(admin.StackedInline):
    model = AdvisoryFeedback
    extra = 0
    can_delete = False
    readonly_fields = ('submitted_by', 'outcome', 'rating', 'comment', 'created_at')


@admin.register(Advisory)
class AdvisoryAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'category', 'detected_label', 'crop', 'severity_badge',
        'priority_badge', 'status_badge', 'confidence_display',
        'submission', 'created_at',
    )
    list_filter = ('category', 'severity', 'priority', 'status', 'language', 'crop')
    search_fields = ('id', 'detected_label', 'title', 'submission__id')
    readonly_fields = (
        'id', 'submission', 'task', 'inference_result', 'template',
        'detected_label', 'detected_confidence', 'confidence_band',
        'created_at', 'updated_at',
        'delivered_at', 'acknowledged_at', 'actioned_at', 'dismissed_at',
    )
    inlines = [AdvisoryFeedbackInline]
    list_select_related = ('submission__task', 'template')
    date_hierarchy = 'created_at'

    fieldsets = (
        (None, {'fields': ('id', 'submission', 'task', 'template', 'inference_result')}),
        ('Classification', {'fields': (
            'category', 'severity', 'priority', 'confidence_band',
            'crop', 'detected_label', 'detected_confidence', 'language',
        )}),
        ('Content', {'fields': ('title', 'body', 'actions', 'references')}),
        ('Validity', {'fields': ('valid_from', 'valid_until')}),
        ('Lifecycle', {'fields': ('status',
                                  'delivered_at', 'acknowledged_at',
                                  'actioned_at', 'dismissed_at')}),
        ('Audit', {'fields': ('created_at', 'updated_at')}),
    )

    actions = ['mark_actioned', 'mark_dismissed', 'expire_past']

    def severity_badge(self, obj):
        colors = {SeverityLevel.NONE: '#9ca3af', SeverityLevel.LOW: '#22c55e',
                  SeverityLevel.MODERATE: '#eab308', SeverityLevel.SEVERE: '#f97316',
                  SeverityLevel.CRITICAL: '#dc2626'}
        c = colors.get(obj.severity, '#333')
        return format_html('<span style="background:{};color:#fff;padding:2px 8px;'
                           'border-radius:10px;font-size:11px;">{}</span>',
                           c, obj.get_severity_display())
    severity_badge.short_description = 'Severity'

    def priority_badge(self, obj):
        colors = {AdvisoryPriority.LOW: '#6b7280', AdvisoryPriority.MEDIUM: '#3b82f6',
                  AdvisoryPriority.HIGH: '#f59e0b', AdvisoryPriority.CRITICAL: '#dc2626'}
        c = colors.get(obj.priority, '#333')
        return format_html('<span style="background:{};color:#fff;padding:2px 8px;'
                           'border-radius:10px;font-size:11px;">{}</span>',
                           c, obj.get_priority_display())
    priority_badge.short_description = 'Priority'

    def status_badge(self, obj):
        colors = {AdvisoryStatus.DRAFT: '#9ca3af', AdvisoryStatus.GENERATED: '#3b82f6',
                  AdvisoryStatus.DELIVERED: '#0ea5e9', AdvisoryStatus.ACKNOWLEDGED: '#8b5cf6',
                  AdvisoryStatus.ACTIONED: '#16a34a', AdvisoryStatus.DISMISSED: '#6b7280',
                  AdvisoryStatus.EXPIRED: '#dc2626'}
        c = colors.get(obj.status, '#333')
        return format_html('<span style="background:{};color:#fff;padding:2px 8px;'
                           'border-radius:10px;font-size:11px;">{}</span>',
                           c, obj.get_status_display())
    status_badge.short_description = 'Status'

    def confidence_display(self, obj):
        if obj.detected_confidence is None:
            return '—'
        return f"{obj.detected_confidence:.0%}"
    confidence_display.short_description = 'Conf.'

    @admin.action(description='Mark selected advisories as ACTIONED')
    def mark_actioned(self, request, queryset):
        for a in queryset:
            a.mark_actioned()
        self.message_user(request, f'{queryset.count()} advisory(ies) actioned.')

    @admin.action(description='Mark selected advisories as DISMISSED')
    def mark_dismissed(self, request, queryset):
        for a in queryset:
            a.mark_dismissed()
        self.message_user(request, f'{queryset.count()} advisory(ies) dismissed.')

    @admin.action(description='Expire selected past-validity advisories')
    def expire_past(self, request, queryset):
        n = 0
        for a in queryset:
            if a.is_expired() and a.status not in (AdvisoryStatus.EXPIRED, AdvisoryStatus.ACTIONED):
                a.status = AdvisoryStatus.EXPIRED
                a.save(update_fields=['status'])
                n += 1
        self.message_user(request, f'{n} advisory(ies) marked expired.')


@admin.register(AdvisoryFeedback)
class AdvisoryFeedbackAdmin(admin.ModelAdmin):
    list_display = ('advisory', 'submitted_by', 'outcome', 'rating', 'created_at')
    list_filter = ('outcome', 'rating')
    search_fields = ('advisory__id', 'submitted_by__phone', 'comment')
    readonly_fields = ('created_at',)


class WeatherAlertInline(admin.TabularInline):
    model = WeatherAlert
    extra = 0
    readonly_fields = ('alert_type', 'severity', 'message', 'created_at')


@admin.register(WeatherSnapshot)
class WeatherSnapshotAdmin(admin.ModelAdmin):
    list_display = ('county', 'forecast_date', 'temp_c_min', 'temp_c_max',
                    'humidity_pct', 'rainfall_mm', 'condition', 'source', 'fetched_at')
    list_filter = ('source', 'forecast_date', 'county')
    search_fields = ('county', 'ward', 'condition')
    readonly_fields = ('id', 'fetched_at', 'raw_payload')
    inlines = [WeatherAlertInline]


@admin.register(WeatherAlert)
class WeatherAlertAdmin(admin.ModelAdmin):
    list_display = ('alert_type', 'severity', 'snapshot', 'created_at')
    list_filter = ('alert_type', 'severity')
    search_fields = ('message', 'snapshot__county')


@admin.register(RiskAssessment)
class RiskAssessmentAdmin(admin.ModelAdmin):
    list_display = ('county', 'crop', 'score_display', 'severity_badge',
                    'submission', 'computed_at')
    list_filter = ('severity', 'county', 'crop')
    search_fields = ('county', 'ward', 'submission__id')
    readonly_fields = ('id', 'computed_at', 'factors', 'score', 'severity')

    def score_display(self, obj):
        color = {'CRITICAL': '#dc2626', 'SEVERE': '#f97316',
                 'MODERATE': '#eab308', 'LOW': '#22c55e', 'NONE': '#9ca3af'}.get(obj.severity, '#333')
        return format_html('<b style="color:{};">{:.1f}</b>', color, obj.score)
    score_display.short_description = 'Score'

    def severity_badge(self, obj):
        colors = {SeverityLevel.NONE: '#9ca3af', SeverityLevel.LOW: '#22c55e',
                  SeverityLevel.MODERATE: '#eab308', SeverityLevel.SEVERE: '#f97316',
                  SeverityLevel.CRITICAL: '#dc2626'}
        c = colors.get(obj.severity, '#333')
        return format_html('<span style="background:{};color:#fff;padding:2px 8px;'
                           'border-radius:10px;font-size:11px;">{}</span>',
                           c, obj.get_severity_display())
    severity_badge.short_description = 'Severity'


@admin.register(AdvisoryGenerationRun)
class AdvisoryGenerationRunAdmin(admin.ModelAdmin):
    list_display = ('submission', 'triggered_count', 'skipped_count',
                    'duration_ms', 'run_at')
    list_filter = ('run_at',)
    search_fields = ('submission__id',)
    readonly_fields = ('id', 'submission', 'inference_result',
                       'triggered_count', 'skipped_count',
                       'rules_evaluated', 'duration_ms', 'run_at')