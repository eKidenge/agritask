from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.accounts.models import Role
from apps.accounts.permissions import (
    IsWorker, IsWorkerOrSupervisor, IsFarmerOrOrganization, IsAdminRole,
)
from .models import WorkerProfile, WorkerSkill, WorkerRating, WorkerAvailability
from .serializers import (
    WorkerProfileSerializer, WorkerSkillSerializer, WorkerRatingSerializer,
    WorkerAvailabilitySerializer, PublicWorkerSerializer,
)


class WorkerProfileView(APIView):
    """
    GET  /workers/me/    — current worker's profile
    POST /workers/me/    — create (only WORKER role)
    PATCH /workers/me/   — update own profile
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            profile = request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return Response({'detail': 'No worker profile. Create one via POST.'}, status=404)
        return Response(WorkerProfileSerializer(profile).data)

    def post(self, request):
        if request.user.role != Role.WORKER:
            return Response({'detail': 'Only WORKER users can create a worker profile.'}, status=403)
        if hasattr(request.user, 'worker_profile'):
            return Response({'detail': 'Profile already exists.'}, status=400)
        serializer = WorkerProfileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(user=request.user)
        return Response(serializer.data, status=201)

    def patch(self, request):
        try:
            profile = request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return Response({'detail': 'No worker profile.'}, status=404)
        serializer = WorkerProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class WorkerSkillListCreateView(APIView):
    """
    GET  /workers/me/skills/   — list own skills
    POST /workers/me/skills/   — add a skill
    """
    permission_classes = [IsAuthenticated, IsWorker]

    def _get_profile(self, request):
        try:
            return request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return None

    def get(self, request):
        profile = self._get_profile(request)
        if not profile:
            return Response({'detail': 'Create a worker profile first.'}, status=400)
        return Response(WorkerSkillSerializer(profile.skills.all(), many=True).data)

    def post(self, request):
        profile = self._get_profile(request)
        if not profile:
            return Response({'detail': 'Create a worker profile first.'}, status=400)
        serializer = WorkerSkillSerializer(data=request.data, context={'worker': profile})
        serializer.is_valid(raise_exception=True)
        serializer.save(worker=profile)
        return Response(serializer.data, status=201)


class WorkerSkillDetailView(APIView):
    """
    DELETE /workers/me/skills/<uuid:pk>/
    PATCH  /workers/me/skills/<uuid:pk>/
    """
    permission_classes = [IsAuthenticated, IsWorker]

    def _get_object(self, request, pk):
        try:
            profile = request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return None, Response({'detail': 'No worker profile.'}, status=404)
        try:
            return profile.skills.get(pk=pk), None
        except WorkerSkill.DoesNotExist:
            return None, Response({'detail': 'Skill not found.'}, status=404)

    def patch(self, request, pk):
        skill, err = self._get_object(request, pk)
        if err:
            return err
        serializer = WorkerSkillSerializer(
            skill, data=request.data, partial=True,
            context={'worker': request.user.worker_profile},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        skill, err = self._get_object(request, pk)
        if err:
            return err
        skill.delete()
        return Response(status=204)


class WorkerAvailabilityListCreateView(APIView):
    """
    GET  /workers/me/availability/
    POST /workers/me/availability/
    """
    permission_classes = [IsAuthenticated, IsWorker]

    def _get_profile(self, request):
        try:
            return request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return None

    def get(self, request):
        profile = self._get_profile(request)
        if not profile:
            return Response({'detail': 'Create a worker profile first.'}, status=400)
        slots = profile.availability_slots.all()
        return Response(WorkerAvailabilitySerializer(slots, many=True).data)

    def post(self, request):
        profile = self._get_profile(request)
        if not profile:
            return Response({'detail': 'Create a worker profile first.'}, status=400)
        serializer = WorkerAvailabilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(worker=profile)
        return Response(serializer.data, status=201)


class WorkerAvailabilityDetailView(APIView):
    """
    DELETE /workers/me/availability/<uuid:pk>/
    PATCH  /workers/me/availability/<uuid:pk>/
    """
    permission_classes = [IsAuthenticated, IsWorker]

    def _get_object(self, request, pk):
        try:
            profile = request.user.worker_profile
        except WorkerProfile.DoesNotExist:
            return None, Response({'detail': 'No worker profile.'}, status=404)
        try:
            return profile.availability_slots.get(pk=pk), None
        except WorkerAvailability.DoesNotExist:
            return None, Response({'detail': 'Slot not found.'}, status=404)

    def patch(self, request, pk):
        slot, err = self._get_object(request, pk)
        if err:
            return err
        serializer = WorkerAvailabilitySerializer(slot, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        slot, err = self._get_object(request, pk)
        if err:
            return err
        slot.delete()
        return Response(status=204)


class WorkerRatingCreateView(APIView):
    """
    POST /workers/<uuid:worker_id>/ratings/
    Only FARMER, ORGANIZATION, FIELD_SUPERVISOR may rate.
    """
    permission_classes = [IsAuthenticated]

    ALLOWED_RATER_ROLES = {Role.FARMER, Role.ORGANIZATION, Role.FIELD_SUPERVISOR, Role.ADMIN}

    def post(self, request, worker_id):
        if request.user.role not in self.ALLOWED_RATER_ROLES and not request.user.is_superuser:
            return Response({'detail': 'Your role cannot rate workers.'}, status=403)
        try:
            worker = WorkerProfile.objects.get(pk=worker_id)
        except WorkerProfile.DoesNotExist:
            return Response({'detail': 'Worker not found.'}, status=404)

        serializer = WorkerRatingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rating = serializer.save(worker=worker, rater=request.user)
        worker.recalculate_rating()
        return Response(WorkerRatingSerializer(rating).data, status=201)


class WorkerRatingListView(APIView):
    """
    GET /workers/<uuid:worker_id>/ratings/
    Public read (no auth required is fine; keep IsAuthenticated for MVP).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, worker_id):
        try:
            worker = WorkerProfile.objects.get(pk=worker_id)
        except WorkerProfile.DoesNotExist:
            return Response({'detail': 'Worker not found.'}, status=404)
        return Response(WorkerRatingSerializer(worker.ratings.all(), many=True).data)


class WorkerDirectoryView(APIView):
    """
    GET /workers/?county=&ward=&skill=&available=
    Farmers and organizations browse workers.
    """
    permission_classes = [IsAuthenticated, IsFarmerOrOrganization]

    def get(self, request):
        qs = WorkerProfile.objects.filter(verification_status='verified')
        county = request.query_params.get('county')
        ward = request.query_params.get('ward')
        skill = request.query_params.get('skill')
        available = request.query_params.get('available')

        if county:
            qs = qs.filter(county__iexact=county)
        if ward:
            qs = qs.filter(ward__iexact=ward)
        if skill:
            qs = qs.filter(skills__category=skill).distinct()
        if available is not None:
            qs = qs.filter(is_available=available.lower() == 'true')

        return Response(PublicWorkerSerializer(qs, many=True).data)


class WorkerVerificationActionView(APIView):
    """
    POST /workers/<uuid:worker_id>/verify/   — approve
    POST /workers/<uuid:worker_id>/reject/   — reject
    Admin or FIELD_SUPERVISOR only.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, worker_id, action):
        if not (request.user.is_admin_role or request.user.is_field_supervisor):
            return Response({'detail': 'Not permitted.'}, status=403)
        try:
            worker = WorkerProfile.objects.get(pk=worker_id)
        except WorkerProfile.DoesNotExist:
            return Response({'detail': 'Worker not found.'}, status=404)

        if action == 'verify':
            worker.verification_status = 'verified'
        elif action == 'reject':
            worker.verification_status = 'rejected'
        else:
            return Response({'detail': 'Invalid action.'}, status=400)

        worker.save(update_fields=['verification_status'])
        return Response(WorkerProfileSerializer(worker).data)