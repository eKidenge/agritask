from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.accounts.models import Role
from apps.submissions.models import Submission
from .models import QualityCheck, QualityScore, QualityReview, QualityRule, CheckType
from .serializers import (
    QualityCheckSerializer, QualityScoreSerializer, QualityReviewSerializer,
    QualityRuleSerializer, SubmissionQualityReportSerializer,
)
from .services import run_quality_pipeline


def _can_view(request, sub):
    if request.user.is_admin_role or request.user.is_field_supervisor:
        return True
    if request.user.is_worker:
        return sub.worker.user_id == request.user.id
    if request.user.role in (Role.FARMER, Role.ORGANIZATION):
        return sub.task.created_by_id == request.user.id
    return False


class SubmissionQualityReportView(APIView):
    """
    GET  /quality/<uuid:submission_id>/         — full report
    POST /quality/<uuid:submission_id>/         — run pipeline (worker, owner, supervisor, admin)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id):
        try:
            sub = Submission.objects.get(pk=submission_id)
        except Submission.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if not _can_view(request, sub):
            return Response({'detail': 'Not permitted.'}, status=403)

        score = getattr(sub, 'quality_score', None)
        if not score:
            return Response({'detail': 'Quality not yet run.'}, status=404)

        payload = {
            'submission_id': sub.id,
            'status': sub.status,
            'score': QualityScoreSerializer(score).data,
            'checks': QualityCheckSerializer(sub.quality_checks.all(), many=True).data,
            'manual_reviews': QualityReviewSerializer(sub.manual_reviews.all(), many=True).data,
        }
        return Response(payload)

    def post(self, request, submission_id):
        try:
            sub = Submission.objects.get(pk=submission_id)
        except Submission.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if not _can_view(request, sub):
            return Response({'detail': 'Not permitted.'}, status=403)
        if sub.files.count() == 0:
            return Response({'detail': 'Submission has no files.'}, status=400)

        score = run_quality_pipeline(sub)
        return Response({
            'submission_id': sub.id,
            'status': sub.status,
            'score': QualityScoreSerializer(score).data,
            'checks': QualityCheckSerializer(sub.quality_checks.all(), many=True).data,
        })


class SubmissionQualityChecksView(APIView):
    """GET /quality/<uuid:submission_id>/checks/ — just the checks list."""
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id):
        try:
            sub = Submission.objects.get(pk=submission_id)
        except Submission.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if not _can_view(request, sub):
            return Response({'detail': 'Not permitted.'}, status=403)
        return Response(QualityCheckSerializer(sub.quality_checks.all(), many=True).data)


class QualityReviewCreateView(APIView):
    """
    POST /quality/<uuid:submission_id>/review/   — manual override.
    Supervisor/admin only. Body: {decision, notes}.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, submission_id):
        if not (request.user.is_field_supervisor or request.user.is_admin_role):
            return Response({'detail': 'Supervisor or admin only.'}, status=403)
        try:
            sub = Submission.objects.get(pk=submission_id)
        except Submission.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)

        s = QualityReviewSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        review = s.save(submission=sub, reviewer=request.user)

        # Apply decision to submission status
        from apps.submissions.models import SubmissionStatus
        if review.decision == 'approve':
            sub.status = SubmissionStatus.ACCEPTED
        elif review.decision == 'reject':
            sub.status = SubmissionStatus.REJECTED
            sub.rejection_reason = review.notes or 'Rejected by reviewer'
        elif review.decision == 'request_redo':
            sub.status = SubmissionStatus.INVALID
            sub.rejection_reason = review.notes or 'Redo requested'
        sub.save(update_fields=['status', 'rejection_reason', 'updated_at'])

        return Response(QualityReviewSerializer(review).data, status=201)


class QualityRuleListCreateView(APIView):
    """
    GET  /quality/rules/          — list (any authenticated)
    POST /quality/rules/          — admin only
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = QualityRule.objects.select_related('category')
        cat = request.query_params.get('category')
        if cat:
            qs = qs.filter(category_id=cat)
        return Response(QualityRuleSerializer(qs, many=True).data)

    def post(self, request):
        if not request.user.is_admin_role:
            return Response({'detail': 'Admin only.'}, status=403)
        s = QualityRuleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=201)


class QualityRuleDetailView(APIView):
    """PATCH/DELETE /quality/rules/<uuid:pk>/ — admin only."""
    permission_classes = [IsAuthenticated]

    def _require_admin(self, request):
        if not request.user.is_admin_role:
            return Response({'detail': 'Admin only.'}, status=403)
        return None

    def patch(self, request, pk):
        err = self._require_admin(request)
        if err: return err
        try:
            rule = QualityRule.objects.get(pk=pk)
        except QualityRule.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        s = QualityRuleSerializer(rule, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    def delete(self, request, pk):
        err = self._require_admin(request)
        if err: return err
        try:
            rule = QualityRule.objects.get(pk=pk)
        except QualityRule.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        rule.delete()
        return Response(status=204)


class QualityDashboardView(APIView):
    """
    GET /quality/dashboard/ — admin/supervisor aggregate stats.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not (request.user.is_admin_role or request.user.is_field_supervisor):
            return Response({'detail': 'Not permitted.'}, status=403)
        from django.db.models import Avg, Count, Q
        agg = QualityScore.objects.aggregate(
            total=Count('id'),
            passed=Count('id', filter=Q(is_passed=True)),
            failed=Count('id', filter=Q(is_passed=False)),
            avg_score=Avg('total_score'),
        )
        return Response(agg)