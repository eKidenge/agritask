from rest_framework.permissions import BasePermission


class IsNotificationsAdmin(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_admin_role)


class OwnsNotification(BasePermission):
    def has_object_permission(self, request, view, obj):
        return request.user.is_admin_role or obj.user_id == request.user.id