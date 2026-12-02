from django.db import transaction
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from apps.accounts.models import Role
from apps.workers.models import WorkerProfile
from .models import (
    Task, TaskCategory, TaskRequirement, TaskAssignment, TaskStatus,
)
from .serializers import (
    TaskCategorySerializer, TaskListSerializer, TaskDetailSerializer,
    TaskCreateUpdateSerializer, TaskRequirementSerializer, TaskAssignmentSerializer,
)
from .permissions import IsTaskOwner, CanCreateTask, CanClaimTask, CanReviewTask


# ---------------- Categories ----------------
class TaskCategoryListCreateView(APIView):
    """GET public list; POST admin only."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = TaskCategory.objects.filter(is_active=True)
        return Response(TaskCategorySerializer(qs, many=True).data)

    def post(self, request):
        if not request.user.is_admin_role:
            return Response({'detail': 'Admin only.'}, status=403)
        s = TaskCategorySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=201)


# ---------------- Task CRUD ----------------
class TaskListCreateView(APIView):
    """
    GET  /tasks/                — public list (filters: status, category, county)
    POST /tasks/                — FARMER / ORGANIZATION creates a task (DRAFT)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Task.objects.select_related('category', 'created_by', 'assigned_to__user')
        # Workers only see AVAILABLE tasks (or their own assigned)
        if request.user.role == Role.WORKER:
            qs = qs.filter(status=TaskStatus.AVAILABLE)
        else:
            st = request.query_params.get('status')
            if st:
                qs = qs.filter(status=st)
            if request.user.role in (Role.FARMER, Role.ORGANIZATION):
                qs = qs.filter(created_by=request.user)
        cat = request.query_params.get('category')
        county = request.query_params.get('county')
        if cat:
            qs = qs.filter(category_id=cat)
        if county:
            qs = qs.filter(county__iexact=county)
        return Response(TaskListSerializer(qs, many=True).data)

    def post(self, request):
        if not CanCreateTask().has_permission(request, self):
            return Response({'detail': 'Only farmers/organizations can create tasks.'}, status=403)
        s = TaskCreateUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        task = s.save(created_by=request.user, status=TaskStatus.DRAFT)
        return Response(TaskDetailSerializer(task).data, status=201)


class TaskDetailView(APIView):
    """
    GET    /tasks/<uuid:pk>/    — detail
    PATCH  /tasks/<uuid:pk>/    — owner edits while DRAFT
    DELETE /tasks/<uuid:pk>/    — owner deletes while DRAFT
    """
    permission_classes = [IsAuthenticated, IsTaskOwner]

    def _get(self, pk):
        try:
            return Task.objects.select_related(
                'category', 'created_by', 'assigned_to__user'
            ).get(pk=pk)
        except Task.DoesNotExist:
            return None

    def get(self, request, pk):
        task = self._get(pk)
        if not task:
            return Response({'detail': 'Not found.'}, status=404)
        return Response(TaskDetailSerializer(task).data)

    def patch(self, request, pk):
        task = self._get(pk)
        if not task:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, task)
        if task.status != TaskStatus.DRAFT:
            return Response({'detail': 'Only DRAFT tasks can be edited.'}, status=400)
        s = TaskCreateUpdateSerializer(task, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(TaskDetailSerializer(task).data)

    def delete(self, request, pk):
        task = self._get(pk)
        if not task:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, task)
        if task.status != TaskStatus.DRAFT:
            return Response({'detail': 'Only DRAFT tasks can be deleted.'}, status=400)
        task.delete()
        return Response(status=204)


# ---------------- Lifecycle actions ----------------
class TaskPublishView(APIView):
    """POST /tasks/<uuid:pk>/publish/ — DRAFT → PUBLISHED → AVAILABLE"""
    permission_classes = [IsAuthenticated, IsTaskOwner]

    def post(self, request, pk):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, task)
        if task.status != TaskStatus.DRAFT:
            return Response({'detail': f'Cannot publish from {task.status}.'}, status=400)
        task.transition_to(TaskStatus.PUBLISHED)
        task.transition_to(TaskStatus.AVAILABLE)
        return Response(TaskDetailSerializer(task).data)


class TaskClaimView(APIView):
    """POST /tasks/<uuid:pk>/claim/ — WORKER claims an AVAILABLE task."""
    permission_classes = [IsAuthenticated, CanClaimTask]

    @transaction.atomic
    def post(self, request, pk):
        try:
            task = Task.objects.select_for_update().get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if task.status != TaskStatus.AVAILABLE:
            return Response({'detail': f'Task is {task.status}, cannot claim.'}, status=400)
        try:
            worker = request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return Response({'detail': 'Create a worker profile first.'}, status=400)
        if worker.verification_status != 'verified':
            return Response({'detail': 'Only verified workers can claim tasks.'}, status=403)

        task.assign(worker, actor=request.user)
        TaskAssignment.objects.create(
            task=task, worker=worker, assigned_by=request.user,
            note='Claimed via marketplace',
        )
        return Response(TaskDetailSerializer(task).data)


class TaskStartView(APIView):
    """POST /tasks/<uuid:pk>/start/ — worker marks IN_PROGRESS."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if not request.user.is_worker:
            return Response({'detail': 'Only workers.'}, status=403)
        try:
            worker = request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return Response({'detail': 'No worker profile.'}, status=400)
        if task.assigned_to_id != worker.id:
            return Response({'detail': 'Not your task.'}, status=403)
        if task.status != TaskStatus.ASSIGNED:
            return Response({'detail': f'Cannot start from {task.status}.'}, status=400)
        task.transition_to(TaskStatus.IN_PROGRESS)
        return Response(TaskDetailSerializer(task).data)


class TaskSubmitView(APIView):
    """
    POST /tasks/<uuid:pk>/submit/
    Worker marks work as submitted. The `submissions` app will create the
    actual Submission row; this just moves the task status.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        try:
            worker = request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return Response({'detail': 'No worker profile.'}, status=400)
        if task.assigned_to_id != worker.id:
            return Response({'detail': 'Not your task.'}, status=403)
        if task.status != TaskStatus.IN_PROGRESS:
            return Response({'detail': f'Cannot submit from {task.status}.'}, status=400)
        task.transition_to(TaskStatus.SUBMITTED)
        task.transition_to(TaskStatus.UNDER_REVIEW)
        return Response(TaskDetailSerializer(task).data)


class TaskApproveView(APIView):
    """POST /tasks/<uuid:pk>/approve/ — SUPERVISOR/ADMIN, UNDER_REVIEW → APPROVED."""
    permission_classes = [IsAuthenticated, CanReviewTask]

    def post(self, request, pk):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if task.status != TaskStatus.UNDER_REVIEW:
            return Response({'detail': f'Cannot approve from {task.status}.'}, status=400)
        task.transition_to(TaskStatus.APPROVED)
        task.transition_to(TaskStatus.PAYMENT_PENDING)
        return Response(TaskDetailSerializer(task).data)


class TaskRejectView(APIView):
    """POST /tasks/<uuid:pk>/reject/ — SUPERVISOR/ADMIN, body: {reason}"""
    permission_classes = [IsAuthenticated, CanReviewTask]

    def post(self, request, pk):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if task.status != TaskStatus.UNDER_REVIEW:
            return Response({'detail': f'Cannot reject from {task.status}.'}, status=400)
        reason = request.data.get('reason', '')
        task.transition_to(TaskStatus.REJECTED, reason=reason)
        # free the worker to try another task
        old_worker = task.assigned_to
        task.assigned_to = None
        task.assigned_at = None
        task.save(update_fields=['assigned_to', 'assigned_at'])
        if old_worker:
            TaskAssignment.objects.filter(task=task, worker=old_worker, unassigned_at__isnull=True).update(
                unassigned_at=timezone.now(), note=reason or 'Rejected'
            )
        # return to marketplace
        task.transition_to(TaskStatus.AVAILABLE)
        return Response(TaskDetailSerializer(task).data)


class TaskMarkPaidView(APIView):
    """POST /tasks/<uuid:pk>/mark-paid/ — ADMIN/supervisor, PAYMENT_PENDING → PAID → COMPLETED"""
    permission_classes = [IsAuthenticated, CanReviewTask]

    def post(self, request, pk):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        if task.status != TaskStatus.PAYMENT_PENDING:
            return Response({'detail': f'Cannot mark paid from {task.status}.'}, status=400)
        task.transition_to(TaskStatus.PAID)
        task.transition_to(TaskStatus.COMPLETED)
        return Response(TaskDetailSerializer(task).data)


class TaskCancelView(APIView):
    """POST /tasks/<uuid:pk>/cancel/ — owner cancels any non-terminal status."""
    permission_classes = [IsAuthenticated, IsTaskOwner]

    def post(self, request, pk):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, task)
        if task.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.PAID):
            return Response({'detail': f'Cannot cancel from {task.status}.'}, status=400)
        task.transition_to(TaskStatus.CANCELLED)
        return Response(TaskDetailSerializer(task).data)


class TaskRequirementView(APIView):
    """POST/DELETE requirements on a DRAFT task (owner only)."""
    permission_classes = [IsAuthenticated, IsTaskOwner]

    def post(self, request, pk):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, task)
        if task.status != TaskStatus.DRAFT:
            return Response({'detail': 'Only DRAFT tasks can be modified.'}, status=400)
        s = TaskRequirementSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save(task=task)
        return Response(s.data, status=201)

    def delete(self, request, pk, req_id):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, task)
        try:
            req = TaskRequirement.objects.get(pk=req_id, task=task)
        except TaskRequirement.DoesNotExist:
            return Response({'detail': 'Requirement not found.'}, status=404)
        req.delete()
        return Response(status=204)


class MyAssignedTasksView(APIView):
    """GET /tasks/me/assigned/ — worker's tasks."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_worker:
            return Response({'detail': 'Only workers.'}, status=403)
        try:
            worker = request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return Response([])
        qs = Task.objects.filter(assigned_to=worker).select_related('category')
        return Response(TaskListSerializer(qs, many=True).data)


class TaskAssignmentHistoryView(APIView):
    """GET /tasks/<uuid:pk>/history/ — owner or admin."""
    permission_classes = [IsAuthenticated, IsTaskOwner]

    def get(self, request, pk):
        try:
            task = Task.objects.get(pk=pk)
        except Task.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, task)
        return Response(TaskAssignmentSerializer(task.assignment_history.all(), many=True).data)