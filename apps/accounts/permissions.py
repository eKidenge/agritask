"""
Account-level permission classes.

Re-exports the shared permissions from `apps.core.permissions` and adds
account-specific composites used by `apps.workers.views`, `apps.farmers`,
`apps.tasks`, and other views.

Names that MUST stay available (imported elsewhere):
  IsWorker, IsWorkerOrSupervisor, IsFarmerOrOrganization, IsAdminRole
  IsFarmerRole, IsWorkerRole, IsOrganizationRole, IsFieldSupervisorRole
  IsAnalystRole, IsOwnerOrAdmin
"""
from rest_framework.permissions import BasePermission

from apps.core.permissions import (
    IsAdminRole,
    IsFarmerRole,
    IsWorkerRole,
    IsOrganizationRole,
    IsFieldSupervisorRole,
    IsAnalystRole,
    IsOwnerOrAdmin,
    ReadOnlyOrAdmin,
)


def _is_authed(request):
    u = getattr(request, 'user', None)
    return bool(u and u.is_authenticated)


def _has_role(user, *roles):
    if hasattr(user, 'has_role'):
        return user.has_role(*roles)
    return getattr(user, 'role', '') in roles


# ============================================================
# Aliases for backwards-compatibility with views that import the short names
# ============================================================

IsFarmer = IsFarmerRole
IsWorker = IsWorkerRole
IsOrganization = IsOrganizationRole
IsFieldSupervisor = IsFieldSupervisorRole
IsAnalyst = IsAnalystRole


# ============================================================
# Composite permissions
# ============================================================

class IsFarmerOrOrganization(BasePermission):
    """Allow FARMER or ORGANIZATION (or admin)."""

    def has_permission(self, request, view):
        if not _is_authed(request):
            return False
        u = request.user
        if getattr(u, 'is_admin_role', False):
            return True
        return _has_role(u, 'FARMER', 'ORGANIZATION')


class IsWorkerOrSupervisor(BasePermission):
    """Allow WORKER or FIELD_SUPERVISOR (or admin)."""

    def has_permission(self, request, view):
        if not _is_authed(request):
            return False
        u = request.user
        if getattr(u, 'is_admin_role', False):
            return True
        return _has_role(u, 'WORKER', 'FIELD_SUPERVISOR')


class IsAnyWorkerOrFarmer(BasePermission):
    """Allow FARMER, WORKER, ORGANIZATION, or FIELD_SUPERVISOR (or admin)."""

    def has_permission(self, request, view):
        if not _is_authed(request):
            return False
        u = request.user
        if getattr(u, 'is_admin_role', False):
            return True
        return _has_role(u, 'FARMER', 'WORKER', 'ORGANIZATION', 'FIELD_SUPERVISOR')