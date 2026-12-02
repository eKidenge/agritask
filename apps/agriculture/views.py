from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.core.permissions import IsAdminRole

from .models import Crop, Location, Season, Observation
from .serializers import (
    CropSerializer, LocationSerializer, SeasonSerializer,
    ObservationSerializer, RecordObservationSerializer,
)
from . import observations as obs_svc


class CropListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Crop.objects.filter(is_active=True)
        cat = request.query_params.get('category')
        if cat:
            qs = qs.filter(category=cat)
        q = request.query_params.get('q')
        if q:
            qs = qs.filter(name__icontains=q)
        return Response(CropSerializer(qs[:200], many=True).data)


class CropDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, slug):
        crop = Crop.objects.filter(slug=slug).first()
        if not crop:
            return Response({'detail': 'Not found.'}, status=404)
        return Response(CropSerializer(crop).data)


class LocationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Location.objects.all()
        county = request.query_params.get('county')
        if county:
            qs = qs.filter(county__iexact=county)
        return Response(LocationSerializer(qs[:500], many=True).data)


class SeasonListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Season.objects.filter(is_active=True).order_by('-starts_on')
        return Response(SeasonSerializer(qs[:50], many=True).data)


class ObservationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Observation.objects.select_related('crop', 'location', 'farm')
        county = request.query_params.get('county')
        if county:
            qs = qs.filter(location__county__iexact=county)
        crop = request.query_params.get('crop')
        if crop:
            qs = qs.filter(crop_id=crop)
        return Response(ObservationSerializer(qs[:200], many=True).data)

    def post(self, request):
        s = RecordObservationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        crop = Crop.objects.filter(pk=d.get('crop')).first() if d.get('crop') else None
        season = Season.objects.filter(pk=d.get('season')).first() if d.get('season') else None
        farm = None
        if d.get('farm'):
            from apps.farmers.models import Farm
            farm = Farm.objects.filter(pk=d['farm'], owner__user=request.user).first()

        obs = obs_svc.record_observation(
            observation_type=d['observation_type'],
            severity=d['severity'],
            crop=crop, season=season, farm=farm,
            reported_by=request.user,
            county=d.get('county', ''), sub_county=d.get('sub_county', ''),
            ward=d.get('ward', ''),
            latitude=d.get('latitude'), longitude=d.get('longitude'),
            description=d.get('description', ''),
            attachments=d.get('attachments', []),
            meta=d.get('meta', {}),
            observed_at=d.get('observed_at'),
        )
        return Response(ObservationSerializer(obs).data, status=201)


class BootstrapView(APIView):
    """Admin-only idempotent seed for crops/seasons/counties."""
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request):
        from .services import bootstrap_all
        bootstrap_all()
        return Response({'detail': 'seeded'})