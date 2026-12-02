from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from apps.accounts.models import Role
from apps.workers.models import WorkerProfile
from apps.tasks.models import Task, TaskStatus
from .models import Submission, SubmissionFile, SubmissionStatus, SubmissionFileType
from .serializers import (
    SubmissionCreateSerializer, SubmissionListSerializer, SubmissionDetailSerializer,
    SubmissionFileSerializer, SubmissionReviewSerializer,
)
from .services import create_submission, add_file_to_submission, set_submission_status, SubmissionError


def _get_worker_or_error(request):
    try:
        return request.user.worker_profile, None
    except WorkerProfile.DoesNotExist:
        return None, Response({'detail': 'Create a worker profile first.'}, status=400)


class SubmissionListCreateView(APIView):
    """
    GET  /submissions/              — list own (worker) or for own tasks (farmer)
    POST /submissions/              — worker submits (accepts multipart)
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        if request.user.is_worker:
            worker, err = _get_worker_or_error(request)
            if err: return err
            qs = Submission.objects.filter(worker=worker)
        elif request.user.role in (Role.FARMER, Role.ORGANIZATION):
            qs = Submission.objects.filter(task__created_by=request.user)
        elif request.user.is_admin_role or request.user.is_field_supervisor:
            qs = Submission.objects.all()
        else:
            return Response({'detail': 'Not permitted.'}, status=403)
        status_f = request.query_params.get('status')
        if status_f:
            qs = qs.filter(status=status_f)
        return Response(SubmissionListSerializer(qs.select_related('task', 'worker__user'), many=True).data)

    def post(self, request):
        if not request.user.is_worker:
            return Response({'detail': 'Only workers can submit.'}, status=403)
        worker, err = _get_worker_or_error(request)
        if err: return err

        serializer = SubmissionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        v = serializer.validated_data

        try:
            task = Task.objects.get(pk=v['task'])
        except Task.DoesNotExist:
            return Response({'detail': 'Task not found.'}, status=404)

        if task.assigned_to_id != worker.id:
            return Response({'detail': 'This task is not assigned to you.'}, status=403)
        if task.status not in (TaskStatus.IN_PROGRESS, TaskStatus.ASSIGNED):
            return Response({'detail': f'Task is {task.status}; cannot submit.'}, status=400)

        # Files come as request.FILES.getlist('files') if multipart
        files = request.FILES.getlist('files') or v.get('files') or []
        file_types = request.data.getlist('file_types') if hasattr(request.data, 'getlist') else v.get('file_types')
        if not file_types:
            file_types = ['IMAGE'] * len(files)

        try:
            sub, created = create_submission(
                worker=worker,
                task=task,
                payload={
                    'client_uuid': v['client_uuid'],
                    'label_value': v.get('label_value', ''),
                    'notes': v.get('notes', ''),
                    'data': v.get('data') or {},
                    'worker_lat': v.get('worker_lat'),
                    'worker_lng': v.get('worker_lng'),
                    'gps_accuracy_m': v.get('gps_accuracy_m'),
                    'client_created_at': v.get('client_created_at'),
                    'offline_attempts': v.get('offline_attempts', 1),
                },
                files=files,
                file_types=file_types,
                metadata_payload=v.get('metadata'),
            )
        except SubmissionError as e:
            return Response({'detail': str(e)}, status=400)

        # Move task to SUBMITTED (then UNDER_REVIEW) if not already
        if task.status == TaskStatus.IN_PROGRESS:
            task.transition_to(TaskStatus.SUBMITTED)
            task.transition_to(TaskStatus.UNDER_REVIEW)

        return Response(
            SubmissionDetailSerializer(sub, context={'request': request}).data,
            status=201 if created else 200,
        )


class SubmissionDetailView(APIView):
    """GET /submissions/<uuid:pk>/ — worker (own), task owner, supervisor, admin."""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        try:
            sub = Submission.objects.select_related('task', 'worker__user').prefetch_related('files').get(pk=pk)
        except Submission.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if not self._can_view(request, sub):
            return Response({'detail': 'Not permitted.'}, status=403)
        return Response(SubmissionDetailSerializer(sub, context={'request': request}).data)

    def _can_view(self, request, sub):
        if request.user.is_admin_role or request.user.is_field_supervisor:
            return True
        if request.user.is_worker:
            return sub.worker.user_id == request.user.id
        if request.user.role in (Role.FARMER, Role.ORGANIZATION):
            return sub.task.created_by_id == request.user.id
        return False


class SubmissionFileUploadView(APIView):
    """
    POST /submissions/<uuid:pk>/files/   — attach one file post-hoc.
    Accepts multipart: file + file_type.
    Worker (owner) only, while status in SYNCED / INVALID.
    """
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        try:
            sub = Submission.objects.get(pk=pk)
        except Submission.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if sub.worker.user_id != request.user.id:
            return Response({'detail': 'Not your submission.'}, status=403)
        if sub.status not in (SubmissionStatus.SYNCED, SubmissionStatus.INVALID):
            return Response({'detail': f'Cannot add files when {sub.status}.'}, status=400)

        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({'detail': 'file required.'}, status=400)
        file_type = request.data.get('file_type', SubmissionFileType.IMAGE)
        if file_type not in SubmissionFileType.values:
            return Response({'detail': 'Invalid file_type.'}, status=400)

        try:
            sf = add_file_to_submission(submission=sub, file_obj=file_obj, file_type=file_type)
        except SubmissionError as e:
            return Response({'detail': str(e)}, status=400)
        return Response(SubmissionFileSerializer(sf, context={'request': request}).data, status=201)


class SubmissionFileDeleteView(APIView):
    """DELETE /submissions/<uuid:pk>/files/<uuid:file_id>/ — owner, SYNCED/INVALID only."""
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk, file_id):
        try:
            sub = Submission.objects.get(pk=pk)
        except Submission.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if sub.worker.user_id != request.user.id:
            return Response({'detail': 'Not your submission.'}, status=403)
        if sub.status not in (SubmissionStatus.SYNCED, SubmissionStatus.INVALID):
            return Response({'detail': f'Cannot delete files when {sub.status}.'}, status=400)
        try:
            sf = sub.files.get(pk=file_id)
        except SubmissionFile.DoesNotExist:
            return Response({'detail': 'File not found.'}, status=404)
        sf.file.delete(save=False)
        sf.delete()
        return Response(status=204)


class SubmissionOfflineSyncView(APIView):
    """
    POST /submissions/sync/  — batch offline sync.
    Body (JSON):
    {
      "submissions": [
        { "client_uuid": "...", "task": "...", "label_value": "...",
          "worker_lat": ..., "worker_lng": ..., "client_created_at": "...",
          "metadata": {...}, "files_base64": [...] }
      ]
    }
    Returns per-item result: created / duplicate / error.
    For hackathon simplicity, files must be uploaded separately via /files/
    after batch sync (we only accept metadata here).
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not request.user.is_worker:
            return Response({'detail': 'Only workers can sync.'}, status=403)
        worker, err = _get_worker_or_error(request)
        if err: return err

        items = request.data.get('submissions', [])
        if not isinstance(items, list):
            return Response({'detail': 'submissions must be a list.'}, status=400)

        results = []
        for raw in items:
            s = SubmissionCreateSerializer(data=raw)
            if not s.is_valid():
                results.append({
                    'client_uuid': raw.get('client_uuid'),
                    'result': 'error',
                    'errors': s.errors,
                })
                continue
            v = s.validated_data
            try:
                task = Task.objects.get(pk=v['task'])
            except Task.DoesNotExist:
                results.append({'client_uuid': v['client_uuid'], 'result': 'error', 'errors': 'task not found'})
                continue
            if task.assigned_to_id != worker.id:
                results.append({'client_uuid': v['client_uuid'], 'result': 'error', 'errors': 'not assigned to you'})
                continue
            try:
                sub, created = create_submission(
                    worker=worker, task=task,
                    payload={
                        'client_uuid': v['client_uuid'],
                        'label_value': v.get('label_value', ''),
                        'notes': v.get('notes', ''),
                        'data': v.get('data') or {},
                        'worker_lat': v.get('worker_lat'),
                        'worker_lng': v.get('worker_lng'),
                        'gps_accuracy_m': v.get('gps_accuracy_m'),
                        'client_created_at': v.get('client_created_at'),
                        'offline_attempts': v.get('offline_attempts', 1),
                    },
                    metadata_payload=v.get('metadata'),
                )
            except SubmissionError as e:
                results.append({'client_uuid': v['client_uuid'], 'result': 'error', 'errors': str(e)})
                continue
            results.append({
                'client_uuid': str(v['client_uuid']),
                'result': 'created' if created else 'duplicate',
                'submission_id': str(sub.id),
            })
        return Response({'results': results}, status=200)


class SubmissionReviewView(APIView):
    """
    POST /submissions/<uuid:pk>/review/  — supervisor/admin
    Body: {"action": "accept"|"reject"|"flag", "reason": "..."}
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        if not (request.user.is_field_supervisor or request.user.is_admin_role):
            return Response({'detail': 'Supervisor or admin only.'}, status=403)
        try:
            sub = Submission.objects.get(pk=pk)
        except Submission.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)

        s = SubmissionReviewSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        action = s.validated_data['action']
        reason = s.validated_data.get('reason', '')

        mapping = {
            'accept': SubmissionStatus.ACCEPTED,
            'reject': SubmissionStatus.REJECTED,
            'flag': SubmissionStatus.UNDER_REVIEW,
        }
        set_submission_status(sub, mapping[action], reason=reason)
        return Response(SubmissionDetailSerializer(sub, context={'request': request}).data)