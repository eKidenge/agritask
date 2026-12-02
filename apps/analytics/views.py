from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.core.permissions import IsAdminRole

from .models import (
    EntitySnapshot, EntityType, MetricKey, Dimension,
    ReportDefinition, ReportRun,
)
from .serializers import (
    DailyMetricSerializer, EntitySnapshotSerializer, AnalyticsEventSerializer,
    ReportDefinitionSerializer, ReportRunSerializer,
    BackfillSerializer, RefreshSnapshotSerializer, RunReportSerializer,
)
from . import services, aggregations, dashboards, reports


# ============================================================
# TRENDS / TOTALS
# ============================================================

class TrendView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        key = request.query_params.get('metric')
        if key not in MetricKey.values:
            return Response({'detail': 'unknown metric'}, status=400)
        days = int(request.query_params.get('days', 30))
        dim_type = request.query_params.get('dimension_type', Dimension.GLOBAL)
        dim_id = request.query_params.get('dimension_id', '')
        return Response({
            'metric': key, 'days': days,
            'dimension_type': dim_type, 'dimension_id': dim_id,
            'series': aggregations.trend(key, days=days,
                                         dimension_type=dim_type, dimension_id=dim_id),
        })


class TotalsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from datetime import date
        try:
            start = date.fromisoformat(request.query_params.get('start', ''))
            end = date.fromisoformat(request.query_params.get('end', ''))
        except ValueError:
            return Response({'detail': 'start and end required (YYYY-MM-DD).'}, status=400)
        key = request.query_params.get('metric')
        if key:
            return Response({
                'metric': key, 'start': start, 'end': end,
                'value': aggregations.total(key, start, end),
            })
        return Response(aggregations.all_globals(start, end))


class TopCategoriesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        days = int(request.query_params.get('days', 30))
        limit = int(request.query_params.get('limit', 10))
        return Response(aggregations.top_categories(limit=limit, days=days))


# ============================================================
# DASHBOARDS
# ============================================================

class AdminOverviewView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        days = int(request.query_params.get('days', 30))
        return Response(dashboards.admin_overview(days=days))


class WorkerSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, worker_id):
        return Response(dashboards.worker_summary(worker_id))


class FarmerSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, farmer_id):
        return Response(dashboards.farmer_summary(farmer_id))


# ============================================================
# SNAPSHOTS
# ============================================================

class EntitySnapshotListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = EntitySnapshot.objects.all()
        et = request.query_params.get('entity_type')
        if et:
            qs = qs.filter(entity_type=et)
        qs = qs.order_by('-gross_kes')[: int(request.query_params.get('limit', 50))]
        return Response(EntitySnapshotSerializer(qs, many=True).data)


class RefreshSnapshotView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request):
        s = RefreshSnapshotSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        et = s.validated_data.get('entity_type')
        eid = s.validated_data.get('entity_id')
        if et and eid:
            try:
                snap = services.refresh_entity_snapshot(et, eid)
            except Exception as e:
                return Response({'detail': str(e)}, status=400)
            return Response(EntitySnapshotSerializer(snap).data)
        n = services.refresh_all_snapshots()
        return Response({'refreshed': n})


# ============================================================
# ADMIN — BACKFILL & REPORTS
# ============================================================

class BackfillView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request):
        s = BackfillSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if d.get('from_history'):
            n = services.backfill_from_history(max_days=d['max_days'])
        else:
            if not (d.get('start') and d.get('end')):
                return Response({'detail': 'start and end required.'}, status=400)
            n = services.backfill(d['start'], d['end'])
        return Response({'rows_written': n})


class ReportDefinitionListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        qs = ReportDefinition.objects.filter(is_active=True)
        return Response(ReportDefinitionSerializer(qs, many=True).data)

    def post(self, request):
        s = ReportDefinitionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=201)


class RunReportView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request):
        s = RunReportSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            definition = ReportDefinition.objects.get(pk=s.validated_data['definition'])
        except ReportDefinition.DoesNotExist:
            return Response({'detail': 'definition not found.'}, status=404)
        run = reports.run_report(
            definition, s.validated_data['period_start'],
            s.validated_data['period_end'], user=request.user,
        )
        return Response(ReportRunSerializer(run).data, status=201)


class ReportRunListView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        qs = ReportRun.objects.select_related('definition')[:100]
        return Response(ReportRunSerializer(qs, many=True).data)


class EventListView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        from .models import AnalyticsEvent
        qs = AnalyticsEvent.objects.all()
        name = request.query_params.get('event')
        if name:
            qs = qs.filter(event_name=name)
        return Response(AnalyticsEventSerializer(qs[:200], many=True).data)