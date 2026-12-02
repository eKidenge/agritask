"""
Shared DRF permissions used across apps.

Conventions:
  - user.role in {FARMER, WORKER, ORGANIZATION, FIELD_SUPERVISOR, ADMIN, ANALYST}
  - user.has_role(*roles) checks the dual-role `roles` array (falls back to `role`)
"""
from rest_framework.permissions import BasePermission, SAFE_METHODS


def _is_authed(request):
    u = getattr(request, 'user', None)
    return bool(u and u.is_authenticated)


def _has_role(user, *roles):
    if hasattr(user, 'has_role'):
        return user.has_role(*roles)
    return getattr(user, 'role', '') in roles


class IsAdminRole(BasePermission):
    def has_permission(self, request, view):
        return _is_authed(request) and (
            getattr(request.user, 'is_admin_role', False)
            or _has_role(request.user, 'ADMIN')
        )


class IsFarmerRole(BasePermission):
    def has_permission(self, request, view):
        return _is_authed(request) and _has_role(request.user, 'FARMER')


class IsWorkerRole(BasePermission):
    def has_permission(self, request, view):
        return _is_authed(request) and _has_role(request.user, 'WORKER')


class IsOrganizationRole(BasePermission):
    def has_permission(self, request, view):
        return _is_authed(request) and _has_role(request.user, 'ORGANIZATION')


class IsFieldSupervisorRole(BasePermission):
    def has_permission(self, request, view):
        return _is_authed(request) and _has_role(request.user, 'FIELD_SUPERVISOR')


class IsAnalystRole(BasePermission):
    def has_permission(self, request, view):
        return _is_authed(request) and _has_role(request.user, 'ANALYST', 'ADMIN')


class IsOwnerOrAdmin(BasePermission):
    def has_object_permission(self, request, view, obj):
        if getattr(request.user, 'is_admin_role', False):
            return True
        owner = getattr(obj, 'created_by', None) or getattr(obj, 'user', None)
        return owner == request.user


class ReadOnlyOrAdmin(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return _is_authed(request)
        return _is_authed(request) and getattr(request.user, 'is_admin_role', False)