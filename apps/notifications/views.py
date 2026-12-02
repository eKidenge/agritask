from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from apps.accounts.models import User

from .models import (
    Notification, NotificationTemplate, NotificationPreference, QuietHours,
    DeviceToken, DigestPreference, DigestRun, NotificationStatus,
)
from .serializers import (
    NotificationTemplateSerializer, NotificationPreferenceSerializer,
    QuietHoursSerializer, NotificationSerializer, NotificationMarkSerializer,
    DeviceTokenSerializer, DeviceTokenRegisterSerializer,
    DigestPreferenceSerializer, DigestRunSerializer, DispatchSerializer,
)
from .permissions import IsNotificationsAdmin, OwnsNotification
from .services import dispatch, send_queued, retry_failed
from .digest import run_all_digests
from .preferences import default_channels


# ============================================================
# TEMPLATES (admin)
# ============================================================

class NotificationTemplateListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = NotificationTemplate.objects.filter(is_active=True)
        for f in ('event_type', 'channel', 'language'):
            v = request.query_params.get(f)
            if v:
                qs = qs.filter(**{f: v})
        return Response(NotificationTemplateSerializer(qs, many=True).data)

    def post(self, request):
        if not IsNotificationsAdmin().has_permission(request, self):
            return Response({'detail': 'Admin only.'}, status=403)
        s = NotificationTemplateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data, status=201)


class NotificationTemplateDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get(self, pk):
        try:
            return NotificationTemplate.objects.get(pk=pk)
        except NotificationTemplate.DoesNotExist:
            return None

    def get(self, request, pk):
        obj = self._get(pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=404)
        return Response(NotificationTemplateSerializer(obj).data)

    def patch(self, request, pk):
        if not IsNotificationsAdmin().has_permission(request, self):
            return Response({'detail': 'Admin only.'}, status=403)
        obj = self._get(pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=404)
        s = NotificationTemplateSerializer(obj, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)

    def delete(self, request, pk):
        if not IsNotificationsAdmin().has_permission(request, self):
            return Response({'detail': 'Admin only.'}, status=403)
        obj = self._get(pk)
        if not obj:
            return Response({'detail': 'Not found.'}, status=404)
        obj.delete()
        return Response(status=204)


# ============================================================
# MY NOTIFICATIONS
# ============================================================

class MyNotificationsListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Notification.objects.filter(user=request.user)
        status_f = request.query_params.get('status')
        event_f = request.query_params.get('event_type')
        channel_f = request.query_params.get('channel')
        if status_f:
            qs = qs.filter(status=status_f)
        if event_f:
            qs = qs.filter(event_type=event_f)
        if channel_f:
            qs = qs.filter(channel=channel_f)
        qs = qs.order_by('-created_at')[:200]
        return Response(NotificationSerializer(qs, many=True).data)


class MyUnreadInAppView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Notification.objects.filter(
            user=request.user,
            channel='IN_APP',
            status__in=[NotificationStatus.SENT, NotificationStatus.DELIVERED],
        ).order_by('-created_at')[:100]
        return Response(NotificationSerializer(qs, many=True).data)


class NotificationDetailView(APIView):
    permission_classes = [IsAuthenticated, OwnsNotification]

    def get(self, request, pk):
        try:
            obj = Notification.objects.get(pk=pk)
        except Notification.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, obj)
        return Response(NotificationSerializer(obj).data)


class NotificationMarkView(APIView):
    """POST /notifications/<uuid:pk>/mark/  {action: delivered|cancelled}"""
    permission_classes = [IsAuthenticated, OwnsNotification]

    def post(self, request, pk):
        try:
            obj = Notification.objects.get(pk=pk)
        except Notification.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        self.check_object_permissions(request, obj)
        s = NotificationMarkSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        if s.validated_data['action'] == 'delivered':
            obj.mark_delivered()
        else:
            obj.mark_cancelled()
        return Response(NotificationSerializer(obj).data)


# ============================================================
# PREFERENCES
# ============================================================

class MyPreferencesView(APIView):
    """GET/PUT /notifications/preferences/ — bulk upsert per (event, channel)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        prefs = NotificationPreference.objects.filter(user=request.user)
        return Response(NotificationPreferenceSerializer(prefs, many=True).data)

    def put(self, request):
        items = request.data if isinstance(request.data, list) else [request.data]
        out = []
        for raw in items:
            s = NotificationPreferenceSerializer(data=raw)
            s.is_valid(raise_exception=True)
            v = s.validated_data
            pref, _ = NotificationPreference.objects.update_or_create(
                user=request.user,
                event_type=v['event_type'],
                channel=v['channel'],
                defaults={'enabled': v.get('enabled', True)},
            )
            out.append(pref)
        return Response(NotificationPreferenceSerializer(out, many=True).data)


class MyQuietHoursView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qh, _ = QuietHours.objects.get_or_create(user=request.user)
        return Response(QuietHoursSerializer(qh).data)

    def put(self, request):
        qh, _ = QuietHours.objects.get_or_create(user=request.user)
        s = QuietHoursSerializer(qh, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(QuietHoursSerializer(qh).data)


class MyDigestPreferenceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        dp, _ = DigestPreference.objects.get_or_create(user=request.user)
        return Response(DigestPreferenceSerializer(dp).data)

    def put(self, request):
        dp, _ = DigestPreference.objects.get_or_create(user=request.user)
        s = DigestPreferenceSerializer(dp, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(DigestPreferenceSerializer(dp).data)


# ============================================================
# DEVICE TOKENS
# ============================================================

class RegisterDeviceTokenView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        s = DeviceTokenRegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        token = s.validated_data['token']
        platform = s.validated_data['platform']
        obj, created = DeviceToken.objects.update_or_create(
            token=token,
            defaults={
                'user': request.user,
                'platform': platform,
                'is_active': True,
                'last_seen_at': __import__('django.utils.timezone', fromlist=['now']).now(),
            },
        )
        return Response(DeviceTokenSerializer(obj).data, status=201 if created else 200)


class MyDeviceTokensView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = DeviceToken.objects.filter(user=request.user)
        return Response(DeviceTokenSerializer(qs, many=True).data)


class DeactivateDeviceTokenView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            tok = DeviceToken.objects.get(pk=pk, user=request.user)
        except DeviceToken.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        tok.is_active = False
        tok.save(update_fields=['is_active'])
        return Response(DeviceTokenSerializer(tok).data)


# ============================================================
# ADMIN — dispatch, queue, digest, templates list
# ============================================================

class AdminDispatchView(APIView):
    """POST /notifications/admin/dispatch/ — fire an event manually."""
    permission_classes = [IsAuthenticated, IsNotificationsAdmin]

    def post(self, request):
        s = DispatchSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        v = s.validated_data
        users = list(User.objects.filter(id__in=v['recipients']))
        created = dispatch(
            event_type=v['event_type'],
            context=v.get('context') or {},
            recipients=users,
            priority=v.get('priority', 'NORMAL'),
            dedup_suffix=v.get('dedup_suffix', ''),
            context_type=v.get('context_type', ''),
            context_id=v.get('context_id', ''),
        )
        return Response({'created': NotificationSerializer(created, many=True).data}, status=201)


class AdminFlushQueueView(APIView):
    permission_classes = [IsAuthenticated, IsNotificationsAdmin]

    def post(self, request):
        sent = send_queued()
        return Response({'sent': NotificationSerializer(sent, many=True).data})


class AdminRetryFailedView(APIView):
    permission_classes = [IsAuthenticated, IsNotificationsAdmin]

    def post(self, request):
        count = retry_failed()
        return Response({'requeued': count})


class AdminRunDigestView(APIView):
    permission_classes = [IsAuthenticated, IsNotificationsAdmin]

    def post(self, request):
        runs = run_all_digests()
        return Response({'runs': DigestRunSerializer(runs, many=True).data})


class AdminNotificationListView(APIView):
    permission_classes = [IsAuthenticated, IsNotificationsAdmin]

    def get(self, request):
        qs = Notification.objects.select_related('user')
        for f in ('event_type', 'channel', 'status', 'user'):
            v = request.query_params.get(f)
            if v:
                if f == 'user':
                    qs = qs.filter(user_id=v)
                else:
                    qs = qs.filter(**{f: v})
        return Response(NotificationSerializer(qs[:200], many=True).data)


class AdminTemplateFromEventView(APIView):
    """GET /notifications/admin/default-channels/<event_type>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, event_type):
        return Response({'channels': default_channels(event_type)})