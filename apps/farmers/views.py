from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.core.permissions import IsAdminRole

from .models import FarmerProfile, Farm
from .serializers import (
    FarmerProfileSerializer, FarmSerializer, FarmCreateSerializer,
)
from .permissions import IsFarmOwner
from . import services


class MyProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = services.get_or_create_profile(request.user)
        return Response(FarmerProfileSerializer(profile).data)

    def patch(self, request):
        profile = services.get_or_create_profile(request.user)
        s = FarmerProfileSerializer(profile, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        profile = services.update_profile(profile, s.validated_data)
        return Response(FarmerProfileSerializer(profile).data)


class FarmListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = services.get_or_create_profile(request.user)
        qs = Farm.objects.filter(owner=profile)
        county = request.query_params.get('county')
        if county:
            qs = qs.filter(county__iexact=county)
        active = request.query_params.get('active')
        if active in ('true', '1'):
            qs = qs.filter(is_active=True)
        return Response(FarmSerializer(qs, many=True).data)

    def post(self, request):
        s = FarmCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        profile = services.get_or_create_profile(request.user)
        farm = services.create_farm(profile=profile, **s.validated_data)
        return Response(FarmSerializer(farm).data, status=201)


class FarmDetailView(APIView):
    permission_classes = [IsAuthenticated, IsFarmOwner]

    def get_object(self, request, pk):
        try:
            farm = Farm.objects.get(pk=pk)
        except Farm.DoesNotExist:
            return None
        self.check_object_permissions(request, farm)
        return farm

    def get(self, request, pk):
        farm = self.get_object(request, pk)
        if not farm:
            return Response({'detail': 'Not found.'}, status=404)
        return Response(FarmSerializer(farm).data)

    def patch(self, request, pk):
        farm = self.get_object(request, pk)
        if not farm:
            return Response({'detail': 'Not found.'}, status=404)
        s = FarmSerializer(farm, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    def delete(self, request, pk):
        farm = self.get_object(request, pk)
        if not farm:
            return Response({'detail': 'Not found.'}, status=404)
        farm.is_active = False
        farm.save(update_fields=['is_active'])
        return Response(status=204)


class VerifyFarmerView(APIView):
    """Admin: mark a farmer verified/unverified."""
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        try:
            profile = FarmerProfile.objects.get(pk=pk)
        except FarmerProfile.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        verified = bool(request.data.get('verified', True))
        profile = services.mark_verified(profile, verified=verified)
        return Response(FarmerProfileSerializer(profile).data)