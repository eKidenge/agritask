"""
Read-only REST surface for the audit trail.

Every endpoint here requires admin. Nothing is writable.
Mutating audit rows is impossible even via these views.
"""
from datetime import datetime, timedelta

from django.utils import timezone
from django.utils.dateparse import parse_datetime, parse_date
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.core.permissions import IsAdminRole

from .models import AuditLog, AuditedModel, SensitiveRead, AuditAction, AuditSeverity
from .serializers import (
    AuditLogSerializer, AuditedModelSerializer, SensitiveReadSerializer,
    VerifyChainResultSerializer,
)
from . import services


# ============================================================
# AUDIT LOG — READS
# ============================================================

class AuditLogListView(APIView):
    """
    GET /api/v1/audit/

    Filters (all optional, all additive):
      action=CREATE|UPDATE|DELETE|READ|LOGIN|LOGOUT|EXPORT|CONSENT|CUSTOM
      severity=INFO|WARN|CRITICAL
      model_label=tasks.Task
      object_pk=<id>
      actor=<uuid>
      request_id=<uuid>
      ip=<addr>
      since=2026-01-01T00:00:00Z
      until=2026-01-31T23:59:59Z
      q=<free text over model_label, object_pk, actor_repr>
      limit=200
    """
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        qs = AuditLog.objects.select_related('actor')

        # Enum filters
        for f in ('action', 'severity', 'model_label'):
            v = request.query_params.get(f)
            if v:
                qs = qs.filter(**{f: v})
        if request.query_params.get('action') and \
           request.query_params['action'] not in AuditAction.values:
            return Response({'detail': 'invalid action'}, status=400)
        if request.query_params.get('severity') and \
           request.query_params['severity'] not in AuditSeverity.values:
            return Response({'detail': 'invalid severity'}, status=400)

        # Identifier filters
        for f in ('object_pk', 'actor', 'request_id', 'ip'):
            v = request.query_params.get(f)
            if v:
                qs = qs.filter(**{f: v})

        # Time window
        since = request.query_params.get('since')
        until = request.query_params.get('until')
        if since:
            dt = parse_datetime(since)
            if not dt:
                return Response({'detail': 'since must be ISO datetime'}, status=400)
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, timezone.get_current_timezone())
            qs = qs.filter(occurred_at__gte=dt)
        if until:
            dt = parse_datetime(until)
            if not dt:
                return Response({'detail': 'until must be ISO datetime'}, status=400)
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, timezone.get_current_timezone())
            qs = qs.filter(occurred_at__lte=dt)

        # Free text
        q = request.query_params.get('q')
        if q:
            from django.db.models import Q
            qs = qs.filter(
                Q(model_label__icontains=q)
                | Q(object_pk__icontains=q)
                | Q(actor_repr__icontains=q)
                | Q(path__icontains=q)
            )

        limit = min(int(request.query_params.get('limit', 200)), 1000)
        data = AuditLogSerializer(qs[:limit], many=True).data
        return Response({'count': len(data), 'results': data})


class AuditLogDetailView(APIView):
    """GET /api/v1/audit/<uuid:pk>/"""
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request, pk):
        try:
            log = AuditLog.objects.select_related('actor').get(pk=pk)
        except AuditLog.DoesNotExist:
            return Response({'detail': 'not found'}, status=404)
        return Response(AuditLogSerializer(log).data)


class AuditTraceView(APIView):
    """
    GET /api/v1/audit/trace/?model_label=tasks.Task&object_pk=<id>

    Full chronological history of one object. Useful for
    "who changed this task and when" in the admin console.
    """
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        label = request.query_params.get('model_label')
        pk = request.query_params.get('object_pk')
        if not (label and pk):
            return Response({'detail': 'model_label and object_pk required'}, status=400)
        qs = (
            AuditLog.objects
            .filter(model_label=label, object_pk=str(pk))
            .select_related('actor')
            .order_by('occurred_at')
        )
        return Response(AuditLogSerializer(qs, many=True).data)


class AuditByRequestView(APIView):
    """
    GET /api/v1/audit/by-request/<uuid:request_id>/

    Every audit row from one HTTP request. Correlates a multi-model
    write (e.g. task approval + payment + payout) into one view.
    """
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request, request_id):
        qs = AuditLog.objects.filter(request_id=request_id).order_by('occurred_at')
        return Response(AuditLogSerializer(qs, many=True).data)


# ============================================================
# SENSITIVE READS
# ============================================================

class SensitiveReadListView(APIView):
    """
    GET /api/v1/audit/sensitive-reads/
      domain=PAYMENTS|CONSENT|DATASETS|ADVISORY|LEDGER
      actor=<uuid>
      resource_id=<id>
      days=30
    """
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        qs = SensitiveRead.objects.select_related('actor')
        domain = request.query_params.get('domain')
        if domain:
            qs = qs.filter(domain=domain)
        actor = request.query_params.get('actor')
        if actor:
            qs = qs.filter(actor_id=actor)
        resource_id = request.query_params.get('resource_id')
        if resource_id:
            qs = qs.filter(resource_id=resource_id)
        days = int(request.query_params.get('days', 30))
        since = timezone.now() - timedelta(days=days)
        qs = qs.filter(occurred_at__gte=since)
        return Response(SensitiveReadSerializer(qs[:500], many=True).data)


# ============================================================
# REGISTRY
# ============================================================

class AuditedModelListView(APIView):
    """
    GET /api/v1/audit/models/
    PATCH /api/v1/audit/models/<uuid:pk>/
      Body: {enabled?: bool, skip_fields?: list, log_reads?: bool, notes?: str}

    Admin can turn auditing on/off per model at runtime. Off = no writes
    to AuditLog for that model going forward.
    """
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        qs = AuditedModel.objects.all()
        enabled = request.query_params.get('enabled')
        if enabled in ('true', '1'):
            qs = qs.filter(enabled=True)
        elif enabled in ('false', '0'):
            qs = qs.filter(enabled=False)
        return Response(AuditedModelSerializer(qs, many=True).data)


class AuditedModelDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request, pk):
        try:
            obj = AuditedModel.objects.get(pk=pk)
        except AuditedModel.DoesNotExist:
            return Response({'detail': 'not found'}, status=404)
        return Response(AuditedModelSerializer(obj).data)

    def patch(self, request, pk):
        try:
            obj = AuditedModel.objects.get(pk=pk)
        except AuditedModel.DoesNotExist:
            return Response({'detail': 'not found'}, status=404)
        s = AuditedModelSerializer(obj, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)


# ============================================================
# INTEGRITY
# ============================================================

class VerifyChainView(APIView):
    """
    POST /api/v1/audit/verify-chain/
      Body (optional): {since?: "2026-01-01T00:00:00Z"}

    Walks the chain. Returns {ok, checked, first_broken, reason}.
    """
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request):
        since_raw = request.data.get('since')
        since = None
        if since_raw:
            since = parse_datetime(since_raw)
            if not since:
                return Response({'detail': 'since must be ISO datetime'}, status=400)
            if timezone.is_naive(since):
                since = timezone.make_aware(since, timezone.get_current_timezone())
        result = services.verify_chain(since=since)
        return Response(result)


# ============================================================
# SUMMARY (dashboard KPI)
# ============================================================

class AuditSummaryView(APIView):
    """
    GET /api/v1/audit/summary/?days=7

    Aggregated counters for an admin dashboard:
      - total rows, by action, by severity
      - busiest models
      - failed logins
      - sensitive reads by domain
    """
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        days = int(request.query_params.get('days', 7))
        since = timezone.now() - timedelta(days=days)
        qs = AuditLog.objects.filter(occurred_at__gte=since)

        from django.db.models import Count
        by_action = list(
            qs.values('action').annotate(n=Count('id')).order_by('-n')
        )
        by_severity = list(
            qs.values('severity').annotate(n=Count('id')).order_by('-n')
        )
        busiest_models = list(
            qs.exclude(model_label='')
            .values('model_label')
            .annotate(n=Count('id'))
            .order_by('-n')[:10]
        )
        failed_logins = qs.filter(action=AuditAction.LOGIN_FAILED).count()
        by_domain = list(
            SensitiveRead.objects.filter(occurred_at__gte=since)
            .values('domain').annotate(n=Count('id')).order_by('-n')
        )
        return Response({
            'period_days': days,
            'total': qs.count(),
            'by_action': by_action,
            'by_severity': by_severity,
            'busiest_models': busiest_models,
            'failed_logins': failed_logins,
            'sensitive_reads_by_domain': by_domain,
        })