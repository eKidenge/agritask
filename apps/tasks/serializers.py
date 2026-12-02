from rest_framework import serializers
from .models import (
    TaskCategory, Task, TaskRequirement, TaskAssignment, TaskStatus,
)


class TaskCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskCategory
        fields = ['id', 'name', 'slug', 'description', 'icon', 'is_active', 'created_at']
        read_only_fields = ['id', 'created_at']


class TaskRequirementSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskRequirement
        fields = ['id', 'requirement_type', 'value', 'is_mandatory']
        read_only_fields = ['id']


class TaskAssignmentSerializer(serializers.ModelSerializer):
    worker_phone = serializers.CharField(source='worker.user.phone', read_only=True)

    class Meta:
        model = TaskAssignment
        fields = [
            'id', 'task', 'worker', 'worker_phone', 'assigned_by',
            'assigned_at', 'unassigned_at', 'note',
        ]
        read_only_fields = ['id', 'assigned_at', 'worker_phone']


class TaskListSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)
    assigned_to_phone = serializers.CharField(
        source='assigned_to.user.phone', read_only=True, default=None
    )

    class Meta:
        model = Task
        fields = [
            'id', 'title', 'category', 'category_name', 'status', 'priority',
            'reward_kes', 'estimated_minutes', 'county', 'ward', 'village',
            'available_from', 'due_at', 'created_by_phone', 'assigned_to_phone',
            'created_at',
        ]
        read_only_fields = ['id', 'status', 'created_at']


class TaskDetailSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)
    assigned_to_phone = serializers.CharField(
        source='assigned_to.user.phone', read_only=True, default=None
    )
    requirements = TaskRequirementSerializer(many=True, read_only=True)

    class Meta:
        model = Task
        fields = [
            'id', 'title', 'description', 'category', 'category_name',
            'created_by', 'created_by_phone',
            'latitude', 'longitude', 'county', 'ward', 'village', 'geofence_radius_m',
            'reward_kes', 'estimated_minutes', 'priority',
            'available_from', 'due_at',
            'status', 'rejection_reason',
            'assigned_to', 'assigned_to_phone', 'assigned_at',
            'published_at', 'started_at', 'submitted_at', 'reviewed_at',
            'approved_at', 'paid_at', 'completed_at',
            'requirements',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'created_by', 'status', 'assigned_to', 'assigned_at',
            'published_at', 'started_at', 'submitted_at', 'reviewed_at',
            'approved_at', 'paid_at', 'completed_at',
            'created_at', 'updated_at',
        ]


class TaskCreateUpdateSerializer(serializers.ModelSerializer):
    requirements = TaskRequirementSerializer(many=True, required=False)

    class Meta:
        model = Task
        fields = [
            'title', 'description', 'category',
            'latitude', 'longitude', 'county', 'ward', 'village', 'geofence_radius_m',
            'reward_kes', 'estimated_minutes', 'priority',
            'available_from', 'due_at',
            'requirements',
        ]

    def validate_reward_kes(self, v):
        if v is None or v <= 0:
            raise serializers.ValidationError('Reward must be greater than 0.')
        return v

    def validate(self, attrs):
        due = attrs.get('due_at') or getattr(self.instance, 'due_at', None)
        avail = attrs.get('available_from') or getattr(self.instance, 'available_from', None)
        if due and avail and due <= avail:
            raise serializers.ValidationError('due_at must be after available_from.')
        return attrs

    def create(self, validated_data):
        reqs = validated_data.pop('requirements', [])
        task = Task.objects.create(**validated_data)
        for r in reqs:
            TaskRequirement.objects.create(task=task, **r)
        return task

    def update(self, instance, validated_data):
        reqs = validated_data.pop('requirements', None)
        for k, v in validated_data.items():
            setattr(instance, k, v)
        instance.save()
        if reqs is not None:
            instance.requirements.all().delete()
            for r in reqs:
                TaskRequirement.objects.create(task=instance, **r)
        return instance