"""
Canonical role constants. These MUST mirror `apps.accounts.models.Role`.

`Role` (TextChoices) is the source of truth because it drives the
`choices=` on `User.role`. This module is a convenience re-export for
code that doesn't want to import from `accounts.models`.
"""

ROLE_FARMER = 'FARMER'
ROLE_WORKER = 'WORKER'
ROLE_ORGANIZATION = 'ORGANIZATION'
ROLE_FIELD_SUPERVISOR = 'FIELD_SUPERVISOR'
ROLE_ADMIN = 'ADMIN'
ROLE_ANALYST = 'ANALYST'

ROLES = (
    (ROLE_FARMER, 'Farmer'),
    (ROLE_WORKER, 'Worker'),
    (ROLE_ORGANIZATION, 'Organization'),
    (ROLE_FIELD_SUPERVISOR, 'Field Supervisor'),
    (ROLE_ADMIN, 'Administrator'),
    (ROLE_ANALYST, 'Analyst'),
)

# Roles that may co-exist on one user (dual-role guard).
# ADMIN / ANALYST are standalone.
DUAL_ROLE_COMPATIBLE = {
    ROLE_FARMER,
    ROLE_WORKER,
    ROLE_ORGANIZATION,
    ROLE_FIELD_SUPERVISOR,
}