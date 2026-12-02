from rest_framework import serializers

from .models import AuditLog, AuditedModel, SensitiveRead, AuditAction, AuditSeverity


class AuditLogSerializer(serializers.ModelSerializer):
    actor_phone = serializers.CharField(source='actor.phone', read_only=True, default='')

    class Meta:
        model = AuditLog
        fields = [
            'id', 'occurred_at', 'action', 'severity',
            'model_label', 'object_pk',
            'actor', 'actor_repr', 'actor_phone',
            'before', 'after', 'changed_fields', 'extra',
            'request_id', 'ip', 'user_agent', 'method', 'path',
            'checksum', 'prev_checksum',
        ]
        read_only_fields = fields


class AuditedModelSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditedModel
        fields = ['id', 'model_label', 'enabled', 'skip_fields',
                  'log_reads', 'notes', 'created_at']
        read_only_fields = ['id', 'created_at']


class SensitiveReadSerializer(serializers.ModelSerializer):
    actor_phone = serializers.CharField(source='actor.phone', read_only=True, default='')

    class Meta:
        model = SensitiveRead
        fields = [
            'id', 'occurred_at', 'domain', 'actor', 'actor_phone',
            'resource_id', 'request_id', 'ip', 'detail', 'audit_log',
        ]
        read_only_fields = fields


class VerifyChainResultSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    checked = serializers.IntegerField()
    first_broken = serializers.CharField(allow_null=True, allow_blank=True)
    reason = serializers.CharField(allow_blank=True)