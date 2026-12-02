from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.submissions.models import Submission
from apps.accounts.models import Role

from .models import (
    Advisory, AdvisoryTemplate, AdvisoryTranslation, AdvisoryFeedback,
    WeatherSnapshot, RiskAssessment, AdvisoryGenerationRun,
    AdvisoryStatus, FeedbackOutcome,
)
from .serializers import (
    AdvisoryTemplateSerializer, AdvisorySerializer, AdvisoryFeedbackSerializer,
    FeedbackSubmitSerializer, WeatherSnapshotSerializer, WeatherAlertSerializer,
    RiskAssessmentSerializer, AdvisoryGenerationRunSerializer,
    GenerateAdvisorySerializer, CropHealthVerdictSerializer,
    AdvisoryTranslationSerializer,
)
from .permissions import IsAdvisoryContentManager, CanViewAdvisory
from .services import (
    generate_for_submission, mark_delivered, mark_actioned, dismiss,
    record_feedback, bulk_weather_for_county,
)
from .crop_health import verdict_for_submission
from .weather import get_snapshot, forecast_window


# ============================================================
# TEMPLATES (admin-managed content library)
# ============================================================
class AdvisoryTemplateListCreateView(APIView):
    """GET /advisory/templates/ — list (auth). POST — manager only."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = AdvisoryTemplate.objects.filter(is_active=True)
        category = request.query_params.get('category')
        crop = request.query_params.get('crop')
        if category:
            qs = qs.filter(category=category)
        if crop:
            qs = qs.filter(crop__iexact=crop)
        return Response(AdvisoryTemplateSerializer(qs, many=True).data)

    def post(self, request):
        if not IsAdvisoryContentManager().has_permission(request, self):
            return Response({'detail': 'Manager only.'}, status=403)
        s = AdvisoryTemplateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=201)


class AdvisoryTemplateDetailView(APIView):
    """GET/PATCH/DELETE /advisory/templates/<uuid:pk>/"""
    permission_classes = [IsAuthenticated]

    def _get(self, pk):
        try:
            return AdvisoryTemplate.objects.get(pk=pk)
        except AdvisoryTemplate.DoesNotExist:
            return None

    def get(self, request, pk):
        obj = self._get(pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=404)
        return Response(AdvisoryTemplateSerializer(obj).data)

    def patch(self, request, pk):
        if not IsAdvisoryContentManager().has_permission(request, self):
            return Response({'detail': 'Manager only.'}, status=403)
        obj = self._get(pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=404)
        s = AdvisoryTemplateSerializer(obj, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    def delete(self, request, pk):
        if not request.user.is_admin_role:
            return Response({'detail': 'Admin only.'}, status=403)
        obj = self._get(pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=404)
        obj.delete()
        return Response(status=204)


class AdvisoryTranslationListCreateView(APIView):
    """GET/POST /advisory/templates/<uuid:pk>/translations/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            tmpl = AdvisoryTemplate.objects.get(pk=pk)
        except AdvisoryTemplate.DoesNotExist:
            return Response({'detail': 'Template not found.'}, status=404)
        return Response(AdvisoryTranslationSerializer(tmpl.translations.all(), many=True).data)

    def post(self, request, pk):
        if not IsAdvisoryContentManager().has_permission(request, self):
            return Response({'detail': 'Manager only.'}, status=403)
        try:
            tmpl = AdvisoryTemplate.objects.get(pk=pk)
        except AdvisoryTemplate.DoesNotExist:
            return Response({'detail': 'Template not found.'}, status=404)
        s = AdvisoryTranslationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save(template=tmpl)
        return Response(s.data, status=201)


# ============================================================
# GENERATION
# ============================================================
class GenerateAdvisoryView(APIView):
    """
    POST /advisory/generate/ — {submission, crop?, language?}
    Runs rule engine end-to-end and returns advisories + risk + verdict.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        s = GenerateAdvisorySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            sub = Submission.objects.get(pk=s.validated_data['submission'])
        except Submission.DoesNotExist:
            return Response({'detail': 'Submission not found.'}, status=404)

        # Permission: worker who submitted or farmer who owns the task or admin
        u = request.user
        allowed = (
            u.is_admin_role or u.is_field_supervisor
            or (u.is_worker and sub.worker.user_id == u.id)
            or ((u.is_farmer or u.is_organization) and sub.task and sub.task.created_by_id == u.id)
        )
        if not allowed:
            return Response({'detail': 'Not permitted.'}, status=403)

        out = generate_for_submission(
            sub,
            crop=s.validated_data.get('crop', ''),
            language=s.validated_data.get('language', 'en'),
        )
        return Response({
            'advisories': AdvisorySerializer(out['advisories'], many=True).data,
            'generation_run': AdvisoryGenerationRunSerializer(out['generation_run']).data if out['generation_run'] else None,
            'risk': RiskAssessmentSerializer(out['risk']).data if out['risk'] else None,
            'verdict': out['verdict'],
        }, status=201)


# ============================================================
# ADVISORY LIFECYCLE
# ============================================================
class AdvisoryListView(APIView):
    """
    GET /advisory/ — list advisories the user can see.
    Filters: status, category, severity, submission, crop
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        u = request.user
        qs = Advisory.objects.select_related('submission__task', 'submission__worker__user')

        if u.is_admin_role or u.is_field_supervisor:
            pass
        elif u.is_worker:
            qs = qs.filter(submission__worker__user=u)
        elif u.is_farmer or u.is_organization:
            qs = qs.filter(submission__task__created_by=u)
        else:
            return Response([], status=200)

        for f in ('status', 'category', 'severity', 'crop'):
            v = request.query_params.get(f)
            if v:
                qs = qs.filter(**{f: v})
        sub_id = request.query_params.get('submission')
        if sub_id:
            qs = qs.filter(submission_id=sub_id)

        return Response(AdvisorySerializer(qs[:200], many=True).data)


class AdvisoryDetailView(APIView):
    """GET /advisory/<uuid:pk>/"""
    permission_classes = [IsAuthenticated, CanViewAdvisory]

    def get(self, request, pk):
        try:
            obj = Advisory.objects.get(pk=pk)
        except Advisory.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, obj)
        return Response(AdvisorySerializer(obj).data)


class AdvisoryDeliverView(APIView):
    """POST /advisory/<uuid:pk>/deliver/ — marks delivered (called after SMS/push)."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            obj = Advisory.objects.get(pk=pk)
        except Advisory.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if not (request.user.is_admin_role or request.user.is_field_supervisor):
            return Response({'detail': 'Not permitted.'}, status=403)
        mark_delivered(obj.id)
        return Response(AdvisorySerializer(obj).data)


class AdvisoryActionedView(APIView):
    """POST /advisory/<uuid:pk>/actioned/ — worker/farmer marks as actioned."""
    permission_classes = [IsAuthenticated, CanViewAdvisory]

    def post(self, request, pk):
        try:
            obj = Advisory.objects.get(pk=pk)
        except Advisory.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, obj)
        mark_actioned(obj.id)
        return Response(AdvisorySerializer(obj).data)


class AdvisoryDismissView(APIView):
    """POST /advisory/<uuid:pk>/dismiss/"""
    permission_classes = [IsAuthenticated, CanViewAdvisory]

    def post(self, request, pk):
        try:
            obj = Advisory.objects.get(pk=pk)
        except Advisory.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, obj)
        dismiss(obj.id)
        return Response(AdvisorySerializer(obj).data)


class AdvisoryFeedbackView(APIView):
    """POST /advisory/<uuid:pk>/feedback/ — {outcome, rating?, comment?}"""
    permission_classes = [IsAuthenticated, CanViewAdvisory]

    def post(self, request, pk):
        try:
            obj = Advisory.objects.get(pk=pk)
        except Advisory.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, obj)
        s = FeedbackSubmitSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        fb = record_feedback(
            obj, request.user,
            outcome=s.validated_data['outcome'],
            rating=s.validated_data.get('rating'),
            comment=s.validated_data.get('comment', ''),
        )
        return Response(AdvisoryFeedbackSerializer(fb).data, status=201)


# ============================================================
# CROP HEALTH / VERDICT
# ============================================================
class SubmissionVerdictView(APIView):
    """GET /advisory/submissions/<uuid:pk>/verdict/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            sub = Submission.objects.get(pk=pk)
        except Submission.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)

        u = request.user
        allowed = (
            u.is_admin_role or u.is_field_supervisor
            or (u.is_worker and sub.worker.user_id == u.id)
            or ((u.is_farmer or u.is_organization) and sub.task and sub.task.created_by_id == u.id)
        )
        if not allowed:
            return Response({'detail': 'Not permitted.'}, status=403)
        return Response(verdict_for_submission(sub))


# ============================================================
# RISK
# ============================================================
class RiskAssessmentListView(APIView):
    """GET /advisory/risk/ — list risk assessments (supervisor/admin, or own)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = RiskAssessment.objects.all()
        u = request.user
        if u.is_worker:
            qs = qs.filter(submission__worker__user=u)
        elif u.is_farmer or u.is_organization:
            qs = qs.filter(task__created_by=u)
        county = request.query_params.get('county')
        severity = request.query_params.get('severity')
        if county:
            qs = qs.filter(county__iexact=county)
        if severity:
            qs = qs.filter(severity=severity)
        return Response(RiskAssessmentSerializer(qs[:200], many=True).data)


class RiskAssessmentDetailView(APIView):
    """GET /advisory/risk/<uuid:pk>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            obj = RiskAssessment.objects.get(pk=pk)
        except RiskAssessment.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        u = request.user
        allowed = (
            u.is_admin_role or u.is_field_supervisor
            or (obj.submission and u.is_worker and obj.submission.worker.user_id == u.id)
            or (obj.task and (u.is_farmer or u.is_organization) and obj.task.created_by_id == u.id)
        )
        if not allowed:
            return Response({'detail': 'Not permitted.'}, status=403)
        return Response(RiskAssessmentSerializer(obj).data)


# ============================================================
# WEATHER
# ============================================================
class WeatherForecastView(APIView):
    """
    GET /advisory/weather/?lat=&lng=&county=&ward=&days=3
    Cached snapshot(s), regenerating if stale.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            lat = float(request.query_params.get('lat'))
            lng = float(request.query_params.get('lng'))
        except (TypeError, ValueError):
            return Response({'detail': 'lat and lng required as floats.'}, status=400)
        county = request.query_params.get('county', '')
        ward = request.query_params.get('ward', '')
        days = min(7, max(1, int(request.query_params.get('days', 3))))
        snaps = forecast_window(lat, lng, county=county, ward=ward, days=days)
        return Response(WeatherSnapshotSerializer(snaps, many=True).data)


class WeatherByCountyView(APIView):
    """GET /advisory/weather/county/<str:county>/?days=3"""
    permission_classes = [IsAuthenticated]

    def get(self, request, county):
        days = min(7, max(1, int(request.query_params.get('days', 3))))
        snaps = bulk_weather_for_county(county, days=days)
        return Response(WeatherSnapshotSerializer(snaps, many=True).data)


# ============================================================
# GENERATION RUNS (audit)
# ============================================================
class GenerationRunListView(APIView):
    """GET /advisory/runs/?submission= — admin/supervisor audit."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not (request.user.is_admin_role or request.user.is_field_supervisor):
            return Response({'detail': 'Not permitted.'}, status=403)
        qs = AdvisoryGenerationRun.objects.select_related('submission').all()
        sub_id = request.query_params.get('submission')
        if sub_id:
            qs = qs.filter(submission_id=sub_id)
        return Response(AdvisoryGenerationRunSerializer(qs[:100], many=True).data)