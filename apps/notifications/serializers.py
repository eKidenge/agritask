from rest_framework import serializers
from .models import (
    NotificationTemplate, NotificationPreference, QuietHours, Notification,
    DeviceToken, DigestRun, DigestPreference, Channel, EventType, Priority,
)


class NotificationTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationTemplate
        fields = [
            'id', 'event_type', 'channel', 'language',
            'title', 'subject', 'body', 'body_html', 'push_payload',
            'priority', 'is_active', 'version', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ['id', 'event_type', 'channel', 'enabled', 'updated_at']
        read_only_fields = ['id', 'updated_at']


class QuietHoursSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuietHours
        fields = ['enabled', 'start_time', 'end_time', 'allow_critical', 'timezone']


class NotificationSerializer(serializers.ModelSerializer):
    event_display = serializers.CharField(source='get_event_type_display', read_only=True)
    channel_display = serializers.CharField(source='get_channel_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = Notification
        fields = [
            'id', 'event_type', 'event_display', 'channel', 'channel_display',
            'priority', 'status', 'status_display',
            'title', 'subject', 'body', 'payload',
            'to_address', 'sent_at', 'delivered_at', 'failure_reason',
            'retry_count', 'context_type', 'context_id',
            'scheduled_for', 'quiet_hours_applied',
            'created_at', 'updated_at',
        ]
        read_only_fields = fields


class NotificationMarkSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=['delivered', 'cancelled'])


class DeviceTokenSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceToken
        fields = ['id', 'token', 'platform', 'is_active', 'last_seen_at', 'created_at']
        read_only_fields = ['id', 'last_seen_at', 'created_at']


class DeviceTokenRegisterSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=500)
    platform = serializers.ChoiceField(choices=['android', 'ios', 'web'])


class DigestPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = DigestPreference
        fields = ['enabled', 'frequency', 'send_time', 'channel']


class DigestRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = DigestRun
        fields = [
            'id', 'period_start', 'period_end', 'notification_count',
            'channel', 'status', 'sent_at', 'failure_reason', 'created_at',
        ]
        read_only_fields = fields


class DispatchSerializer(serializers.Serializer):
    """Admin/debug entry point to fire an event manually."""
    event_type = serializers.ChoiceField(choices=EventType.choices)
    recipients = serializers.ListField(child=serializers.UUIDField())
    context = serializers.DictField(required=False)
    priority = serializers.ChoiceField(choices=Priority.choices, default=Priority.NORMAL)
    dedup_suffix = serializers.CharField(required=False, allow_blank=True)
    context_type = serializers.CharField(required=False, allow_blank=True)
    context_id = serializers.CharField(required=False, allow_blank=True)