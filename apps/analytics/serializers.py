from rest_framework import serializers

from .models import (
    DailyMetric, EntitySnapshot, AnalyticsEvent,
    ReportDefinition, ReportRun,
)


class DailyMetricSerializer(serializers.ModelSerializer):
    class Meta:
        model = DailyMetric
        fields = [
            'metric_key', 'metric_date', 'dimension_type', 'dimension_id',
            'value', 'unit', 'computed_at',
        ]
        read_only_fields = fields


class EntitySnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = EntitySnapshot
        fields = [
            'entity_type', 'entity_id', 'label',
            'tasks_total', 'tasks_completed', 'tasks_rejected',
            'submissions_approved',
            'gross_kes', 'net_kes', 'fees_kes',
            'avg_task_hours', 'approval_rate',
            'last_activity_at', 'refreshed_at',
        ]
        read_only_fields = fields


class AnalyticsEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AnalyticsEvent
        fields = [
            'id', 'event_name', 'user', 'entity_type', 'entity_id',
            'props', 'occurred_at',
        ]
        read_only_fields = fields


class ReportDefinitionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportDefinition
        fields = ['id', 'name', 'description', 'spec', 'is_active',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class ReportRunSerializer(serializers.ModelSerializer):
    definition_name = serializers.CharField(source='definition.name', read_only=True)

    class Meta:
        model = ReportRun
        fields = ['id', 'definition', 'definition_name',
                  'period_start', 'period_end', 'payload', 'ran_by', 'ran_at']
        read_only_fields = fields


class TrendPointSerializer(serializers.Serializer):
    date = serializers.DateField()
    value = serializers.FloatField()


class BackfillSerializer(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    from_history = serializers.BooleanField(default=False)
    max_days = serializers.IntegerField(min_value=1, max_value=3650, default=365)


class RefreshSnapshotSerializer(serializers.Serializer):
    entity_type = serializers.ChoiceField(
        choices=['FARMER', 'WORKER', 'CATEGORY'], required=False,
    )
    entity_id = serializers.CharField(required=False, allow_blank=True)


class RunReportSerializer(serializers.Serializer):
    definition = serializers.UUIDField()
    period_start = serializers.DateField()
    period_end = serializers.DateField()