from rest_framework.permissions import BasePermission
from apps.accounts.models import Role


class IsTaskOwner(BasePermission):
    """Object-level: only the task creator (or admin) may modify."""
    def has_object_permission(self, request, view, obj):
        if request.user.is_admin_role:
            return True
        return obj.created_by_id == request.user.id


class CanCreateTask(BasePermission):
    """FARMER or ORGANIZATION (or admin) can create tasks."""
    def has_permission(self, request, view):
        u = request.user
        return bool(
            u and u.is_authenticated
            and (u.is_farmer or u.is_organization or u.is_admin_role)
        )


class CanClaimTask(BasePermission):
    """WORKER only."""
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_worker)


class CanReviewTask(BasePermission):
    """FIELD_SUPERVISOR or ADMIN."""
    def has_permission(self, request, view):
        u = request.user
        return bool(
            u and u.is_authenticated
            and (u.is_field_supervisor or u.is_admin_role)
        )