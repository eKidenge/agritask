from django.contrib import admin

from .models import (
    DailyMetric, EntitySnapshot, AnalyticsEvent,
    ReportDefinition, ReportRun,
)


@admin.register(DailyMetric)
class DailyMetricAdmin(admin.ModelAdmin):
    list_display = ('metric_key', 'metric_date', 'dimension_type',
                    'dimension_id', 'value', 'unit', 'computed_at')
    list_filter = ('metric_key', 'dimension_type', 'unit')
    search_fields = ('metric_key', 'dimension_id')
    date_hierarchy = 'metric_date'
    readonly_fields = ('computed_at',)


@admin.register(EntitySnapshot)
class EntitySnapshotAdmin(admin.ModelAdmin):
    list_display = ('entity_type', 'entity_id', 'label',
                    'tasks_total', 'tasks_completed', 'approval_rate',
                    'gross_kes', 'net_kes', 'refreshed_at')
    list_filter = ('entity_type',)
    search_fields = ('entity_id', 'label')
    readonly_fields = ('refreshed_at',)


@admin.register(AnalyticsEvent)
class AnalyticsEventAdmin(admin.ModelAdmin):
    list_display = ('event_name', 'user', 'entity_type', 'entity_id',
                    'occurred_at')
    list_filter = ('event_name', 'entity_type')
    search_fields = ('entity_id', 'user__phone')
    readonly_fields = ('id', 'created_at')
    date_hierarchy = 'occurred_at'


@admin.register(ReportDefinition)
class ReportDefinitionAdmin(admin.ModelAdmin):
    list_display = ('name', 'is_active', 'updated_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'description')


@admin.register(ReportRun)
class ReportRunAdmin(admin.ModelAdmin):
    list_display = ('definition', 'period_start', 'period_end', 'ran_by', 'ran_at')
    list_filter = ('definition',)
    readonly_fields = ('id', 'ran_at', 'payload')
    date_hierarchy = 'ran_at'