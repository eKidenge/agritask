from rest_framework import serializers
from .models import (
    AdvisoryTemplate, AdvisoryTranslation, Advisory, AdvisoryFeedback,
    WeatherSnapshot, WeatherAlert, RiskAssessment, AdvisoryGenerationRun,
    AdvisoryCategory, AdvisoryPriority, SeverityLevel, FeedbackOutcome,
)


class AdvisoryTranslationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AdvisoryTranslation
        fields = ['id', 'language', 'title', 'body', 'actions', 'created_at']
        read_only_fields = ['id', 'created_at']


class AdvisoryTemplateSerializer(serializers.ModelSerializer):
    translations = AdvisoryTranslationSerializer(many=True, read_only=True)

    class Meta:
        model = AdvisoryTemplate
        fields = [
            'id', 'slug', 'category', 'trigger_label', 'crop',
            'title', 'body', 'priority', 'severity', 'min_confidence',
            'validity_days', 'actions', 'references',
            'is_active', 'version', 'translations',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class AdvisorySerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    severity_display = serializers.CharField(source='get_severity_display', read_only=True)
    priority_display = serializers.CharField(source='get_priority_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    feedback = serializers.SerializerMethodField()

    class Meta:
        model = Advisory
        fields = [
            'id', 'submission', 'task', 'inference_result', 'template',
            'category', 'category_display', 'priority', 'priority_display',
            'severity', 'severity_display', 'confidence_band', 'status', 'status_display',
            'crop', 'detected_label', 'detected_confidence',
            'title', 'body', 'actions', 'references', 'language',
            'valid_from', 'valid_until',
            'delivered_at', 'acknowledged_at', 'actioned_at', 'dismissed_at',
            'feedback', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'submission', 'task', 'inference_result', 'template',
            'category', 'priority', 'severity', 'confidence_band', 'status',
            'crop', 'detected_label', 'detected_confidence',
            'title', 'body', 'actions', 'references', 'language',
            'valid_from', 'valid_until',
            'delivered_at', 'acknowledged_at', 'actioned_at', 'dismissed_at',
            'created_at', 'updated_at',
        ]

    def get_feedback(self, obj):
        fb = getattr(obj, 'feedback', None)
        if not fb:
            return None
        return {
            'outcome': fb.outcome,
            'rating': fb.rating,
            'comment': fb.comment,
            'created_at': fb.created_at,
        }


class AdvisoryFeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = AdvisoryFeedback
        fields = ['id', 'advisory', 'outcome', 'rating', 'comment', 'created_at']
        read_only_fields = ['id', 'advisory', 'created_at']


class FeedbackSubmitSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=FeedbackOutcome.choices)
    rating = serializers.IntegerField(required=False, min_value=1, max_value=5)
    comment = serializers.CharField(required=False, allow_blank=True)


class WeatherAlertSerializer(serializers.ModelSerializer):
    class Meta:
        model = WeatherAlert
        fields = ['id', 'alert_type', 'severity', 'message', 'created_at']
        read_only_fields = ['id', 'created_at']


class WeatherSnapshotSerializer(serializers.ModelSerializer):
    alerts = WeatherAlertSerializer(many=True, read_only=True)

    class Meta:
        model = WeatherSnapshot
        fields = [
            'id', 'latitude', 'longitude', 'county', 'ward', 'source',
            'forecast_date', 'temp_c_min', 'temp_c_max', 'humidity_pct',
            'rainfall_mm', 'wind_kph', 'condition', 'fetched_at', 'alerts',
        ]
        read_only_fields = ['id', 'fetched_at']


class RiskAssessmentSerializer(serializers.ModelSerializer):
    severity_display = serializers.CharField(source='get_severity_display', read_only=True)

    class Meta:
        model = RiskAssessment
        fields = [
            'id', 'submission', 'task', 'county', 'ward', 'crop',
            'score', 'severity', 'severity_display', 'factors', 'recommendation',
            'computed_at', 'valid_until',
        ]
        read_only_fields = [
            'id', 'submission', 'task', 'score', 'severity', 'factors',
            'recommendation', 'computed_at', 'valid_until',
        ]


class AdvisoryGenerationRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = AdvisoryGenerationRun
        fields = [
            'id', 'submission', 'inference_result', 'triggered_count',
            'skipped_count', 'rules_evaluated', 'duration_ms', 'run_at',
        ]
        read_only_fields = fields


class GenerateAdvisorySerializer(serializers.Serializer):
    submission = serializers.UUIDField()
    crop = serializers.CharField(required=False, allow_blank=True, max_length=80)
    language = serializers.CharField(required=False, max_length=8, default='en')


class CropHealthVerdictSerializer(serializers.Serializer):
    verdict = serializers.CharField()
    severity = serializers.CharField()
    confidence = serializers.FloatField()
    advisory_count = serializers.IntegerField()
    headline = serializers.CharField()