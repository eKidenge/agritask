from rest_framework.permissions import BasePermission


class IsFarmOwner(BasePermission):
    """
    Object permission for Farm and FarmerProfile views:
      - admin
      - owner user (FarmerProfile.user) or Farm.owner.user
    """

    def has_object_permission(self, request, view, obj):
        u = request.user
        if getattr(u, 'is_admin_role', False):
            return True
        if hasattr(obj, 'user'):
            return obj.user_id == u.id
        if hasattr(obj, 'owner'):
            return obj.owner.user_id == u.id
        return False