from rest_framework import serializers
from .models import (
    QualityCheck, QualityScore, QualityReview, QualityRule,
    CheckType, CheckStatus,
)


class QualityCheckSerializer(serializers.ModelSerializer):
    class Meta:
        model = QualityCheck
        fields = [
            'id', 'check_type', 'status', 'score', 'detail',
            'raw_data', 'is_blocking', 'created_at',
        ]
        read_only_fields = ['id', 'created_at']


class QualityScoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = QualityScore
        fields = [
            'id', 'total_score', 'is_passed', 'blocking_failures', 'warnings',
            'gps_status', 'duplicate_status', 'image_status', 'consensus_status',
            'computed_at',
        ]
        read_only_fields = ['id', 'computed_at']


class QualityReviewSerializer(serializers.ModelSerializer):
    reviewer_phone = serializers.CharField(source='reviewer.phone', read_only=True)

    class Meta:
        model = QualityReview
        fields = ['id', 'submission', 'reviewer', 'reviewer_phone', 'decision', 'notes', 'created_at']
        read_only_fields = ['id', 'reviewer', 'created_at']


class QualityRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = QualityRule
        fields = ['id', 'category', 'rule_name', 'value', 'is_active', 'description', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class SubmissionQualityReportSerializer(serializers.Serializer):
    """Read-only composite returned by GET /quality/<submission_id>/."""
    submission_id = serializers.UUIDField()
    status = serializers.CharField()
    score = QualityScoreSerializer()
    checks = QualityCheckSerializer(many=True)
    manual_reviews = QualityReviewSerializer(many=True)