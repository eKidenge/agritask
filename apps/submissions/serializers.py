import uuid
from rest_framework import serializers
from .models import (
    Submission, SubmissionFile, SubmissionMetadata,
    SubmissionStatus, SubmissionFileType,
)


class SubmissionFileSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = SubmissionFile
        fields = [
            'id', 'file_type', 'file', 'file_url', 'original_name',
            'size_bytes', 'sha256', 'width', 'height', 'phash', 'created_at',
        ]
        read_only_fields = ['id', 'size_bytes', 'sha256', 'phash', 'created_at']

    def get_file_url(self, obj):
        request = self.context.get('request')
        if obj.file and request:
            return request.build_absolute_uri(obj.file.url)
        return obj.file.url if obj.file else None


class SubmissionMetadataSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubmissionMetadata
        fields = [
            'device_model', 'os_version', 'app_version',
            'network_type', 'battery_level', 'extra',
        ]


class SubmissionCreateSerializer(serializers.Serializer):
    """
    Accepts a single submission (multipart or JSON).
    `client_uuid` is required from the client for idempotency.
    Files are attached separately via /submissions/<id>/files/ OR inline here
    (field name: files[]).
    """
    client_uuid = serializers.UUIDField(required=True)
    task = serializers.UUIDField(required=True)
    label_value = serializers.CharField(required=False, allow_blank=True, max_length=200)
    notes = serializers.CharField(required=False, allow_blank=True)
    data = serializers.JSONField(required=False)
    worker_lat = serializers.FloatField(required=False, allow_null=True)
    worker_lng = serializers.FloatField(required=False, allow_null=True)
    gps_accuracy_m = serializers.FloatField(required=False, allow_null=True)
    client_created_at = serializers.DateTimeField(required=False, allow_null=True)
    offline_attempts = serializers.IntegerField(required=False, min_value=1, default=1)

    metadata = SubmissionMetadataSerializer(required=False)

    files = serializers.ListField(
        child=serializers.FileField(), required=False, write_only=True
    )
    file_types = serializers.ListField(
        child=serializers.ChoiceField(choices=SubmissionFileType.choices),
        required=False, write_only=True,
    )

    def validate(self, attrs):
        files = attrs.get('files') or []
        types = attrs.get('file_types') or []
        if files and types and len(files) != len(types):
            raise serializers.ValidationError(
                'file_types must have the same length as files.'
            )
        if len(files) > 10:
            raise serializers.ValidationError('Max 10 files per submission.')
        return attrs


class SubmissionListSerializer(serializers.ModelSerializer):
    task_title = serializers.CharField(source='task.title', read_only=True)
    worker_phone = serializers.CharField(source='worker.user.phone', read_only=True)
    file_count = serializers.IntegerField(source='files.count', read_only=True)

    class Meta:
        model = Submission
        fields = [
            'id', 'client_uuid', 'task', 'task_title', 'worker_phone',
            'label_value', 'status', 'file_count',
            'worker_lat', 'worker_lng', 'synced_at', 'created_at',
        ]
        read_only_fields = ['id', 'synced_at', 'created_at']


class SubmissionDetailSerializer(serializers.ModelSerializer):
    task_title = serializers.CharField(source='task.title', read_only=True)
    worker_phone = serializers.CharField(source='worker.user.phone', read_only=True)
    files = SubmissionFileSerializer(many=True, read_only=True)
    metadata = SubmissionMetadataSerializer(read_only=True)

    class Meta:
        model = Submission
        fields = [
            'id', 'client_uuid', 'task', 'task_title', 'worker', 'worker_phone',
            'label_value', 'notes', 'data',
            'worker_lat', 'worker_lng', 'gps_accuracy_m',
            'status', 'rejection_reason',
            'client_created_at', 'synced_at', 'offline_attempts',
            'files', 'metadata',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'worker', 'status', 'rejection_reason',
            'synced_at', 'created_at', 'updated_at',
        ]


class SubmissionReviewSerializer(serializers.Serializer):
    """Used by quality app / supervisors to accept or reject."""
    action = serializers.ChoiceField(choices=['accept', 'reject', 'flag'])
    reason = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs['action'] == 'reject' and not attrs.get('reason'):
            raise serializers.ValidationError('Reason required when rejecting.')
        return attrs