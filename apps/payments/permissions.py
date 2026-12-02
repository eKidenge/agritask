from rest_framework.permissions import BasePermission


class IsFinanceAdmin(BasePermission):
    """Admins only — full ledger & reconciliation access."""
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_admin_role)


class CanManageOwnPayments(BasePermission):
    """Users can read/write their own wallet & payments."""
    def has_object_permission(self, request, view, obj):
        u = request.user
        if u.is_admin_role:
            return True
        owner = getattr(obj, 'user', None) or getattr(obj, 'submitted_by', None)
        return owner == u