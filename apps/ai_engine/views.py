from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.submissions.models import Submission

from .models import (
    MLModel, ModelVersion, ModelStatus,
    InferenceJob, InferenceStatus,
    ActiveLearningSample, ALStatus, ConfidenceThreshold,
)
from .serializers import (
    MLModelSerializer, ModelVersionSerializer, InferenceJobSerializer,
    InferenceResultSerializer, ConfidenceThresholdSerializer,
    ActiveLearningSampleSerializer, LabelSampleSerializer, RunInferenceSerializer,
)
from .permissions import IsAdminOrSupervisor, IsAdminOnly
from .inference import enqueue_job, run_job
from .services import run_inference_now
from .active_learning import stats_by_model


# ---------------- Model registry ----------------
class MLModelListCreateView(APIView):
    """GET /ai/models/ — list; POST /ai/models/ — admin creates."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = MLModel.objects.all()
        task_type = request.query_params.get('task_type')
        crop = request.query_params.get('crop')
        if task_type:
            qs = qs.filter(task_type=task_type)
        if crop:
            qs = qs.filter(crop__iexact=crop)
        return Response(MLModelSerializer(qs, many=True).data)

    def post(self, request):
        if not request.user.is_admin_role:
            return Response({'detail': 'Admin only.'}, status=403)
        s = MLModelSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=201)


class MLModelDetailView(APIView):
    """GET/PATCH/DELETE /ai/models/<uuid:pk>/"""
    permission_classes = [IsAuthenticated]

    def _get(self, pk):
        try:
            return MLModel.objects.get(pk=pk)
        except MLModel.DoesNotExist:
            return None

    def get(self, request, pk):
        obj = self._get(pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=404)
        return Response(MLModelSerializer(obj).data)

    def patch(self, request, pk):
        if not request.user.is_admin_role:
            return Response({'detail': 'Admin only.'}, status=403)
        obj = self._get(pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=404)
        s = MLModelSerializer(obj, data=request.data, partial=True)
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


class ModelVersionListCreateView(APIView):
    """GET/POST /ai/models/<uuid:model_id>/versions/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, model_id):
        try:
            MLModel.objects.get(pk=model_id)
        except MLModel.DoesNotExist:
            return Response({'detail': 'Model not found.'}, status=404)
        qs = ModelVersion.objects.filter(model_id=model_id)
        return Response(ModelVersionSerializer(qs, many=True).data)

    def post(self, request, model_id):
        if not request.user.is_admin_role:
            return Response({'detail': 'Admin only.'}, status=403)
        try:
            model = MLModel.objects.get(pk=model_id)
        except MLModel.DoesNotExist:
            return Response({'detail': 'Model not found.'}, status=404)
        s = ModelVersionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save(model=model)
        return Response(s.data, status=201)


class ModelVersionActivateView(APIView):
    """POST /ai/versions/<uuid:pk>/activate/ — admin only."""
    permission_classes = [IsAuthenticated, IsAdminOnly]

    def post(self, request, pk):
        try:
            mv = ModelVersion.objects.get(pk=pk)
        except ModelVersion.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        mv.activate()
        return Response(ModelVersionSerializer(mv).data)


# ---------------- Inference ----------------
class InferenceJobListCreateView(APIView):
    """
    GET  /ai/jobs/  — list (filter by status/submission)
    POST /ai/jobs/  — enqueue a job {submission, task_type?, crop?}
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = InferenceJob.objects.select_related(
            'submission__task', 'model_version__model'
        )
        if request.user.is_worker:
            qs = qs.filter(submission__worker__user=request.user)
        elif request.user.role in ('FARMER', 'ORGANIZATION'):
            qs = qs.filter(submission__task__created_by=request.user)
        status_f = request.query_params.get('status')
        if status_f:
            qs = qs.filter(status=status_f)
        submission_id = request.query_params.get('submission')
        if submission_id:
            qs = qs.filter(submission_id=submission_id)
        return Response(InferenceJobSerializer(qs, many=True).data)

    def post(self, request):
        s = RunInferenceSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            submission = Submission.objects.get(pk=s.validated_data['submission'])
        except Submission.DoesNotExist:
            return Response({'detail': 'Submission not found.'}, status=404)
        result = run_inference_now(
            submission,
            task_type=s.validated_data.get('task_type'),
            crop=s.validated_data.get('crop', ''),
        )
        if result.get('error'):
            return Response({'detail': result['error']}, status=400)
        return Response(result, status=201)


class InferenceJobDetailView(APIView):
    """GET /ai/jobs/<uuid:pk>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            job = InferenceJob.objects.select_related(
                'submission__task', 'model_version__model'
            ).get(pk=pk)
        except InferenceJob.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if not self._can_view(request, job):
            return Response({'detail': 'Not permitted.'}, status=403)
        return Response(InferenceJobSerializer(job).data)

    def _can_view(self, request, job):
        if request.user.is_admin_role or request.user.is_field_supervisor:
            return True
        if request.user.is_worker:
            return job.submission.worker.user_id == request.user.id
        if request.user.role in ('FARMER', 'ORGANIZATION'):
            return job.submission.task.created_by_id == request.user.id
        return False


class InferenceRunNowView(APIView):
    """POST /ai/jobs/<uuid:pk>/run/ — admin/supervisor triggers sync run."""
    permission_classes = [IsAuthenticated, IsAdminOrSupervisor]

    def post(self, request, pk):
        try:
            job = InferenceJob.objects.get(pk=pk)
        except InferenceJob.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        result = run_job(job.id)
        job.refresh_from_db()
        data = InferenceJobSerializer(job).data
        if result is None and job.status == InferenceStatus.FAILED:
            return Response(data, status=500)
        return Response(data)


# ---------------- Thresholds ----------------
class ConfidenceThresholdListCreateView(APIView):
    """GET/POST /ai/thresholds/ — admin writes."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = ConfidenceThreshold.objects.select_related('model')
        model_id = request.query_params.get('model')
        if model_id:
            qs = qs.filter(model_id=model_id)
        return Response(ConfidenceThresholdSerializer(qs, many=True).data)

    def post(self, request):
        if not request.user.is_admin_role:
            return Response({'detail': 'Admin only.'}, status=403)
        s = ConfidenceThresholdSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=201)


class ConfidenceThresholdDetailView(APIView):
    """PATCH/DELETE /ai/thresholds/<uuid:pk>/"""
    permission_classes = [IsAuthenticated, IsAdminOnly]

    def patch(self, request, pk):
        try:
            obj = ConfidenceThreshold.objects.get(pk=pk)
        except ConfidenceThreshold.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        s = ConfidenceThresholdSerializer(obj, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    def delete(self, request, pk):
        try:
            obj = ConfidenceThreshold.objects.get(pk=pk)
        except ConfidenceThreshold.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        obj.delete()
        return Response(status=204)


# ---------------- Active learning ----------------
class ActiveLearningListView(APIView):
    """GET /ai/active-learning/ — pending queue (admin/supervisor)."""
    permission_classes = [IsAuthenticated, IsAdminOrSupervisor]

    def get(self, request):
        qs = ActiveLearningSample.objects.select_related(
            'submission__task', 'model_version__model', 'labeled_by'
        )
        status_f = request.query_params.get('status', ALStatus.PENDING)
        if status_f:
            qs = qs.filter(status=status_f)
        model_version_id = request.query_params.get('model_version')
        if model_version_id:
            qs = qs.filter(model_version_id=model_version_id)
        return Response(ActiveLearningSampleSerializer(qs[:200], many=True).data)


class ActiveLearningLabelView(APIView):
    """POST /ai/active-learning/<uuid:pk>/label/ — {label, note?}"""
    permission_classes = [IsAuthenticated, IsAdminOrSupervisor]

    def post(self, request, pk):
        try:
            sample = ActiveLearningSample.objects.get(pk=pk)
        except ActiveLearningSample.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        s = LabelSampleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        sample.label(s.validated_data['label'], user=request.user,
                     note=s.validated_data.get('note', ''))
        return Response(ActiveLearningSampleSerializer(sample).data)


class ActiveLearningStatsView(APIView):
    """GET /ai/active-learning/stats/"""
    permission_classes = [IsAuthenticated, IsAdminOrSupervisor]

    def get(self, request):
        return Response({'by_model_status': list(stats_by_model())})