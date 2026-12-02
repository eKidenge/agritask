from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError

from .models import User, UserSession
from .serializers import (
    RegisterSerializer, LoginSerializer, UserSerializer, UserSessionSerializer,
)
from .permissions import IsAdminRole


def _issue_tokens(user, request):
    """Create JWT pair + persist session row for revocation."""
    refresh = RefreshToken.for_user(user)
    UserSession.objects.create(
        user=user,
        refresh_token_jti=str(refresh['jti']),
        device_info=request.META.get('HTTP_USER_AGENT', '')[:255],
        ip_address=request.META.get('REMOTE_ADDR'),
    )
    return {
        'access': str(refresh.access_token),
        'refresh': str(refresh),
        'user': UserSerializer(user).data,
    }


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(_issue_tokens(user, request), status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        user.last_login_ip = request.META.get('REMOTE_ADDR')
        user.save(update_fields=['last_login_ip'])
        return Response(_issue_tokens(user, request), status=status.HTTP_200_OK)


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh_token = request.data.get('refresh')
        if not refresh_token:
            return Response({'detail': 'refresh token required.'}, status=400)
        try:
            token = RefreshToken(refresh_token)
            jti = str(token['jti'])
            UserSession.objects.filter(user=request.user, refresh_token_jti=jti).update(
                is_active=False, revoked_at=__import__('django.utils.timezone', fromlist=['now']).now()
            )
            token.blacklist()
        except TokenError:
            return Response({'detail': 'Invalid or expired token.'}, status=400)
        return Response({'detail': 'Logged out.'}, status=200)


class ProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        # phone + role are read-only; allow email/full_name updates
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class SessionListView(APIView):
    """User can see their own active sessions (devices)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sessions = UserSession.objects.filter(user=request.user).order_by('-created_at')
        return Response(UserSessionSerializer(sessions, many=True).data)


class RevokeSessionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, session_id):
        try:
            session = UserSession.objects.get(id=session_id, user=request.user)
        except UserSession.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        session.is_active = False
        session.save(update_fields=['is_active'])
        return Response({'detail': 'Session revoked.'})


class AdminUserListView(APIView):
    """Admin-only: list all users."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        role = request.query_params.get('role')
        qs = User.objects.all()
        if role:
            qs = qs.filter(role=role)
        return Response(UserSerializer(qs, many=True).data)


class AdminUserToggleView(APIView):
    """Admin-only: activate/deactivate a user."""
    permission_classes = [IsAdminRole]

    def post(self, request, user_id):
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=404)
        user.is_active = not user.is_active
        user.save(update_fields=['is_active'])
        return Response(UserSerializer(user).data)