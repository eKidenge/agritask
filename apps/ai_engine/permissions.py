from rest_framework.permissions import BasePermission


class IsAdminOrSupervisor(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(
            u and u.is_authenticated
            and (u.is_admin_role or u.is_field_supervisor)
        )


class IsAdminOnly(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_admin_role)