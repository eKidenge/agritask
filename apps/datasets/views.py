from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from django.http import FileResponse
from django.shortcuts import get_object_or_404

from apps.core.permissions import IsAdminRole

from .models import (
    ConsentRecord, Dataset, DatasetVersion, ExportJob,
    ProvenanceNode, DatasetAccessLog, ConsentPurpose,
)
from .serializers import (
    ConsentRecordSerializer, GrantConsentSerializer, RevokeConsentSerializer,
    DatasetSerializer, DatasetVersionSerializer, ProvenanceNodeSerializer,
    BuildVersionSerializer, ExportJobSerializer, RequestExportSerializer,
    DatasetAccessLogSerializer,
)
from . import services, consent


# ============================================================
# CONSENT (account-scoped)
# ============================================================

class MyConsentView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = ConsentRecord.objects.filter(user=request.user)
        return Response(ConsentRecordSerializer(qs, many=True).data)

    def post(self, request):
        s = GrantConsentSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        obj = consent.grant(
            request.user, s.validated_data['purpose'],
            version=s.validated_data.get('version', 'v1'),
            expires_at=s.validated_data.get('expires_at'),
            statement_text=s.validated_data.get('statement_text', ''),
            evidence={'ip': request.META.get('REMOTE_ADDR', '')},
        )
        return Response(ConsentRecordSerializer(obj).data, status=201)


class RevokeConsentView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        s = RevokeConsentSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        n = consent.revoke(
            request.user, s.validated_data['purpose'],
            version=s.validated_data.get('version') or None,
            reason=s.validated_data.get('reason', ''),
        )
        return Response({'revoked': n})


class ConsentMatrixView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(consent.consent_matrix_for_user(request.user))


# ============================================================
# DATASETS
# ============================================================

class DatasetListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Dataset.objects.all()
        tier = request.query_params.get('tier')
        if tier:
            qs = qs.filter(access_tier=tier)
        if not getattr(request.user, 'is_admin_role', False):
            qs = qs.exclude(access_tier='INTERNAL')
        return Response(DatasetSerializer(qs[:200], many=True).data)

    def post(self, request):
        if not getattr(request.user, 'is_admin_role', False):
            return Response({'detail': 'admin only'}, status=403)
        s = DatasetSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        obj = s.save(owner=request.user)
        return Response(DatasetSerializer(obj).data, status=201)


class DatasetDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, slug):
        ds = get_object_or_404(Dataset, slug=slug)
        if not services.can_access_dataset(request.user, ds):
            return Response({'detail': 'forbidden'}, status=403)
        services.log_view(
            ds, user=request.user,
            ip=request.META.get('REMOTE_ADDR'),
            user_agent=request.META.get('HTTP_USER_AGENT', ''),
        )
        data = DatasetSerializer(ds).data
        data['versions'] = DatasetVersionSerializer(
            ds.versions.order_by('-number')[:20], many=True,
        ).data
        return Response(data)


class BuildVersionView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, slug):
        ds = get_object_or_404(Dataset, slug=slug)
        s = BuildVersionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            v = services.build_submissions_dataset(
                ds, built_by=request.user,
                start=s.validated_data.get('start'),
                end=s.validated_data.get('end'),
                notes=s.validated_data.get('notes', ''),
            )
        except Exception as e:
            return Response({'detail': str(e)}, status=400)
        return Response(DatasetVersionSerializer(v).data, status=201)


class VersionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        v = get_object_or_404(DatasetVersion, pk=pk)
        if not services.can_access_dataset(request.user, v.dataset):
            return Response({'detail': 'forbidden'}, status=403)
        data = DatasetVersionSerializer(v).data
        data['provenance'] = ProvenanceNodeSerializer(
            v.provenance_nodes.order_by('created_at'), many=True,
        ).data
        data['exports'] = ExportJobSerializer(
            v.exports.order_by('-created_at')[:20], many=True,
            context={'request': request},
        ).data
        return Response(data)


class FreezeVersionView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        v = get_object_or_404(DatasetVersion, pk=pk)
        v.freeze()
        return Response(DatasetVersionSerializer(v).data)


# ============================================================
# EXPORTS
# ============================================================

class RequestExportView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        v = get_object_or_404(DatasetVersion, pk=pk)
        s = RequestExportSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            job = services.request_export(
                v,
                fmt=s.validated_data['format'],
                level=s.validated_data.get('anonymization') or None,
                requested_by=request.user,
            )
        except Exception as e:
            return Response({'detail': str(e)}, status=400)
        return Response(
            ExportJobSerializer(job, context={'request': request}).data,
            status=201,
        )


class ExportDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        job = get_object_or_404(ExportJob, pk=pk)
        if not services.can_access_dataset(request.user, job.version.dataset):
            return Response({'detail': 'forbidden'}, status=403)
        return Response(ExportJobSerializer(job, context={'request': request}).data)


class ExportDownloadView(APIView):
    permission_classes = [AllowAny]  # internal guard inside services

    def get(self, request, pk):
        job = get_object_or_404(ExportJob, pk=pk)
        try:
            path, name = services.download_export(
                job,
                user=request.user if request.user.is_authenticated else None,
                ip=request.META.get('REMOTE_ADDR'),
                user_agent=request.META.get('HTTP_USER_AGENT', ''),
            )
        except Exception as e:
            return Response({'detail': str(e)}, status=403)
        return FileResponse(open(path, 'rb'), as_attachment=True, filename=name)


class MyExportsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = ExportJob.objects.filter(requested_by=request.user)[:50]
        return Response(ExportJobSerializer(qs, many=True,
                                            context={'request': request}).data)


# ============================================================
# ACCESS LOG (admin)
# ============================================================

class AccessLogListView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        qs = DatasetAccessLog.objects.all()[:200]
        return Response(DatasetAccessLogSerializer(qs, many=True).data)