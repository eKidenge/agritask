from rest_framework import serializers

from .models import (
    ConsentRecord, Dataset, DatasetVersion, ExportJob, ExportFormat,
    ProvenanceNode, DatasetAccessLog, AnonymizationLevel, AccessTier,
)


# ============================================================
# CONSENT
# ============================================================

class ConsentRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentRecord
        fields = [
            'id', 'purpose', 'status', 'version',
            'granted_at', 'revoked_at', 'expires_at',
            'evidence', 'notes', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'status', 'granted_at', 'revoked_at',
                            'created_at', 'updated_at']


class GrantConsentSerializer(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=ConsentRecord._meta.get_field('purpose').choices)
    version = serializers.CharField(default='v1', max_length=20)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)
    statement_text = serializers.CharField(required=False, allow_blank=True, default='')


class RevokeConsentSerializer(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=ConsentRecord._meta.get_field('purpose').choices)
    version = serializers.CharField(required=False, allow_blank=True, default='')
    reason = serializers.CharField(required=False, allow_blank=True, default='')


# ============================================================
# DATASET
# ============================================================

class DatasetSerializer(serializers.ModelSerializer):
    current_version = serializers.SerializerMethodField()

    class Meta:
        model = Dataset
        fields = [
            'id', 'name', 'slug', 'description',
            'source_types', 'access_tier', 'anonymization_level',
            'required_purposes', 'owner', 'status',
            'license', 'citation', 'current_version',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'status', 'created_at', 'updated_at']

    def get_current_version(self, obj):
        v = obj.versions.order_by('-number').first()
        return v.number if v else None


class DatasetVersionSerializer(serializers.ModelSerializer):
    dataset_slug = serializers.CharField(source='dataset.slug', read_only=True)

    class Meta:
        model = DatasetVersion
        fields = [
            'id', 'dataset', 'dataset_slug', 'number', 'status',
            'manifest', 'row_count', 'size_bytes',
            'built_by', 'built_at', 'frozen_at', 'notes', 'created_at',
        ]
        read_only_fields = fields


class ProvenanceNodeSerializer(serializers.ModelSerializer):
    parents = serializers.SerializerMethodField()

    class Meta:
        model = ProvenanceNode
        fields = ['id', 'node_type', 'label', 'spec', 'parents', 'created_at']
        read_only_fields = fields

    def get_parents(self, obj):
        return [str(p.id) for p in obj.parents.all()]


class BuildVersionSerializer(serializers.Serializer):
    start = serializers.DateTimeField(required=False, allow_null=True)
    end = serializers.DateTimeField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, default='')


# ============================================================
# EXPORT
# ============================================================

class ExportJobSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = ExportJob
        fields = [
            'id', 'version', 'format', 'anonymization', 'status',
            'requested_by', 'file_size_bytes', 'row_count', 'sha256',
            'error', 'started_at', 'completed_at', 'created_at',
            'download_url',
        ]
        read_only_fields = fields

    def get_download_url(self, obj):
        if obj.status != 'COMPLETED':
            return None
        request = self.context.get('request')
        if request is None:
            return f'/api/v1/datasets/exports/{obj.id}/download/'
        return request.build_absolute_uri(f'/api/v1/datasets/exports/{obj.id}/download/')


class RequestExportSerializer(serializers.Serializer):
    format = serializers.ChoiceField(choices=ExportFormat.choices, default=ExportFormat.CSV)
    anonymization = serializers.ChoiceField(
        choices=AnonymizationLevel.choices, required=False, allow_blank=True,
    )


# ============================================================
# ACCESS LOG
# ============================================================

class DatasetAccessLogSerializer(serializers.ModelSerializer):
    dataset_slug = serializers.CharField(source='dataset.slug', read_only=True)

    class Meta:
        model = DatasetAccessLog
        fields = ['id', 'dataset', 'dataset_slug', 'version', 'export',
                  'user', 'action', 'ip', 'user_agent', 'occurred_at']
        read_only_fields = fields