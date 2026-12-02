from rest_framework import serializers

from .models import (
    WorkerProfile, WorkerSkill, WorkerRating, WorkerAvailability,
    SkillCategory,
)


class WorkerSkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkerSkill
        fields = [
            'id', 'worker', 'category', 'proficiency',
            'is_verified', 'years_experience', 'created_at',
        ]
        read_only_fields = ['id', 'worker', 'is_verified', 'created_at']

    def validate_category(self, value):
        if value not in SkillCategory.values:
            raise serializers.ValidationError('Invalid skill category.')
        return value


class WorkerRatingSerializer(serializers.ModelSerializer):
    worker_phone = serializers.CharField(source='worker.user.phone', read_only=True)
    rater_name = serializers.CharField(
        source='rater.full_name', read_only=True, default='',
    )

    class Meta:
        model = WorkerRating
        fields = [
            'id', 'worker', 'worker_phone', 'rater', 'rater_name',
            'task_id', 'score', 'comment', 'created_at',
        ]
        read_only_fields = ['id', 'worker', 'rater', 'created_at']


class WorkerAvailabilitySerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkerAvailability
        fields = [
            'id', 'worker', 'day_of_week', 'start_time', 'end_time',
            'is_active',
        ]
        read_only_fields = ['id', 'worker']

    def validate(self, attrs):
        start = attrs.get('start_time')
        end = attrs.get('end_time')
        if start and end and start >= end:
            raise serializers.ValidationError(
                'start_time must be before end_time.'
            )
        return attrs


class WorkerProfileSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source='user.phone', read_only=True)
    full_name = serializers.CharField(source='user.full_name', read_only=True)
    skills = WorkerSkillSerializer(many=True, read_only=True)
    availability = WorkerAvailabilitySerializer(
        source='availability_slots', many=True, read_only=True,
    )

    class Meta:
        model = WorkerProfile
        fields = [
            'id', 'user', 'phone', 'full_name',
            'bio', 'village', 'ward', 'county',
            'latitude', 'longitude',
            'verification_status', 'national_id_number', 'photo',
            'is_available', 'max_concurrent_tasks',
            'rating_avg', 'rating_count',
            'tasks_completed', 'tasks_rejected', 'total_earned_kes',
            'skills', 'availability',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'user', 'verification_status', 'photo',
            'rating_avg', 'rating_count',
            'tasks_completed', 'tasks_rejected', 'total_earned_kes',
            'created_at', 'updated_at',
        ]


class PublicWorkerSerializer(serializers.ModelSerializer):
    """Compact version for the worker directory / browsing."""
    phone = serializers.CharField(source='user.phone', read_only=True)
    full_name = serializers.CharField(source='user.full_name', read_only=True)
    skills = WorkerSkillSerializer(many=True, read_only=True)

    class Meta:
        model = WorkerProfile
        fields = [
            'id', 'full_name', 'county', 'ward',
            'verification_status', 'is_available',
            'rating_avg', 'rating_count',
            'tasks_completed',
            'skills',
        ]
        read_only_fields = fields


class SubmitRatingSerializer(serializers.Serializer):
    """Used by the ratings endpoint if you don't want to accept the full model shape."""
    score = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(required=False, allow_blank=True, default='')
    task_id = serializers.UUIDField(required=False, allow_null=True)