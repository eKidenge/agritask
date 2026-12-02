from rest_framework import serializers
from .models import (
    MLModel, ModelVersion, InferenceJob, InferenceResult,
    ConfidenceThreshold, ActiveLearningSample, ModelTaskType, ModelStatus,
)


class MLModelSerializer(serializers.ModelSerializer):
    active_version = serializers.SerializerMethodField()

    class Meta:
        model = MLModel
        fields = [
            'id', 'name', 'task_type', 'crop', 'description',
            'is_active', 'active_version', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_active_version(self, obj):
        v = obj.active_version()
        return ModelVersionSerializer(v).data if v else None


class ModelVersionSerializer(serializers.ModelSerializer):
    model_name = serializers.CharField(source='model.name', read_only=True)

    class Meta:
        model = ModelVersion
        fields = [
            'id', 'model', 'model_name', 'version', 'status',
            'weights_path', 'weights_sha256', 'input_shape',
            'labels', 'preprocessing', 'metrics',
            'deployed_at', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'deployed_at', 'created_at', 'updated_at']


class InferenceResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = InferenceResult
        fields = [
            'id', 'top_label', 'top_confidence', 'predictions',
            'raw_output', 'latency_ms', 'created_at',
        ]
        read_only_fields = ['id', 'created_at']


class InferenceJobSerializer(serializers.ModelSerializer):
    model_name = serializers.CharField(source='model_version.model.name', read_only=True)
    model_version_label = serializers.CharField(source='model_version.version', read_only=True)
    submission_task_title = serializers.CharField(
        source='submission.task.title', read_only=True, default=None
    )
    result = InferenceResultSerializer(read_only=True)

    class Meta:
        model = InferenceJob
        fields = [
            'id', 'submission', 'submission_task_title',
            'model_version', 'model_name', 'model_version_label',
            'status', 'queued_at', 'started_at', 'finished_at',
            'error_message', 'result',
        ]
        read_only_fields = [
            'id', 'status', 'queued_at', 'started_at', 'finished_at', 'error_message',
        ]


class ConfidenceThresholdSerializer(serializers.ModelSerializer):
    model_name = serializers.CharField(source='model.name', read_only=True)

    class Meta:
        model = ConfidenceThreshold
        fields = [
            'id', 'model', 'model_name', 'label',
            'min_confidence', 'min_top2_gap', 'updated_at',
        ]
        read_only_fields = ['id', 'updated_at']


class ActiveLearningSampleSerializer(serializers.ModelSerializer):
    submission_id = serializers.UUIDField(source='submission.id', read_only=True)
    model_name = serializers.CharField(source='model_version.model.name', read_only=True)
    model_version_label = serializers.CharField(source='model_version.version', read_only=True)
    labeled_by_phone = serializers.CharField(source='labeled_by.phone', read_only=True, default=None)

    class Meta:
        model = ActiveLearningSample
        fields = [
            'id', 'submission_id', 'model_name', 'model_version_label',
            'inference_job', 'reason', 'status',
            'suggested_label', 'suggested_confidence',
            'true_label', 'labeled_by', 'labeled_by_phone', 'labeled_at', 'note',
            'created_at',
        ]
        read_only_fields = [
            'id', 'inference_job', 'reason', 'status',
            'suggested_label', 'suggested_confidence',
            'labeled_by', 'labeled_at', 'created_at',
        ]


class LabelSampleSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=120)
    note = serializers.CharField(required=False, allow_blank=True)


class RunInferenceSerializer(serializers.Serializer):
    submission = serializers.UUIDField()
    task_type = serializers.ChoiceField(choices=ModelTaskType.choices, required=False)
    crop = serializers.CharField(required=False, allow_blank=True, max_length=80)