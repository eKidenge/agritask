from rest_framework.permissions import BasePermission


class IsAdvisoryContentManager(BasePermission):
    """Admins and field supervisors can manage templates & translations."""
    def has_permission(self, request, view):
        u = request.user
        return bool(
            u and u.is_authenticated
            and (u.is_admin_role or u.is_field_supervisor)
        )


class CanViewAdvisory(BasePermission):
    """
    Object-level: worker who submitted, farmer who owns the task,
    supervisor, or admin.
    """
    def has_object_permission(self, request, view, obj):
        u = request.user
        if u.is_admin_role or u.is_field_supervisor:
            return True
        if u.is_worker and obj.submission.worker.user_id == u.id:
            return True
        if getattr(u, 'is_farmer', False) or getattr(u, 'is_organization', False):
            return obj.submission.task and obj.submission.task.created_by_id == u.id
        return False