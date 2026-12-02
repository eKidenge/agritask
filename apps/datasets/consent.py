"""
Consent primitives. Everything downstream (datasets, exports) must
call these before touching a user's data.

Design:
  - One ConsentRecord per (user, purpose, version).
  - `grant`, `revoke`, `check`, `bulk_check`.
  - Filters in `consented_user_ids(purpose)` return the set of user IDs
    allowed under that purpose *right now* (respects revocation + expiry).
"""
import hashlib
import logging
from datetime import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import User

from .models import ConsentRecord, ConsentPurpose, ConsentStatus

logger = logging.getLogger(__name__)


# ============================================================
# WRITES
# ============================================================

@transaction.atomic
def grant(user, purpose, *, version='v1', evidence=None, expires_at=None,
          statement_text=''):
    """
    Record consent. Idempotent if the (user, purpose, version) already exists
    and is GRANTED — returns the existing row.
    """
    existing = ConsentRecord.objects.filter(
        user=user, purpose=purpose, version=version,
    ).first()
    if existing and existing.status == ConsentStatus.GRANTED:
        return existing

    ev = dict(evidence or {})
    if statement_text:
        ev['statement_sha256'] = hashlib.sha256(
            statement_text.encode('utf-8')
        ).hexdigest()
    ev.setdefault('granted_via', 'api')

    obj, _ = ConsentRecord.objects.update_or_create(
        user=user, purpose=purpose, version=version,
        defaults={
            'status': ConsentStatus.GRANTED,
            'granted_at': timezone.now(),
            'revoked_at': None,
            'expires_at': expires_at,
            'evidence': ev,
        },
    )
    return obj


@transaction.atomic
def revoke(user, purpose, *, version=None, reason=''):
    """
    Revoke consent. If version is None, revokes every active version.
    """
    qs = ConsentRecord.objects.filter(user=user, purpose=purpose)
    if version:
        qs = qs.filter(version=version)
    qs = qs.filter(status=ConsentStatus.GRANTED)
    n = 0
    for r in qs:
        r.revoke(reason=reason)
        n += 1
    return n


def expire_stale():
    """Sweep consent rows past expiry. Returns count updated."""
    now = timezone.now()
    n = ConsentRecord.objects.filter(
        status=ConsentStatus.GRANTED, expires_at__isnull=False, expires_at__lte=now,
    ).update(status=ConsentStatus.EXPIRED, updated_at=now)
    return n


# ============================================================
# READS
# ============================================================

def check(user, purpose):
    """
    True if user currently has active consent for purpose under any
    version.
    """
    if user is None:
        return False
    now = timezone.now()
    return ConsentRecord.objects.filter(
        user=user, purpose=purpose, status=ConsentStatus.GRANTED,
    ).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)
    ).exists()


def bulk_check(user_ids, purpose):
    """Return the subset of user_ids that currently consent to `purpose`."""
    now = timezone.now()
    granted = set(
        ConsentRecord.objects.filter(
            user_id__in=list(user_ids), purpose=purpose,
            status=ConsentStatus.GRANTED,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        ).values_list('user_id', flat=True)
    )
    return {uid for uid in user_ids if uid in granted}


def consented_user_ids(purpose, *, as_of=None):
    """
    Every user ID currently granted for `purpose` (as_of defaults to now).
    """
    as_of = as_of or timezone.now()
    return set(
        ConsentRecord.objects.filter(
            purpose=purpose, status=ConsentStatus.GRANTED,
        ).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=as_of)
        ).values_list('user_id', flat=True)
    )


def consent_matrix_for_user(user):
    """
    Dict {purpose: {version: status}} for one user, useful for account UI.
    """
    out = {}
    for r in ConsentRecord.objects.filter(user=user):
        out.setdefault(r.purpose, {})[r.version] = {
            'status': r.status,
            'granted_at': r.granted_at.isoformat() if r.granted_at else None,
            'expires_at': r.expires_at.isoformat() if r.expires_at else None,
        }
    return out


# ============================================================
# HELPERS FOR DATASET FILTERS
# ============================================================

def dataset_user_filter_q(purposes):
    """
    Return a Q() that matches users who have ACTIVE consent for
    EVERY purpose in `purposes`. Used inside querysets like
    User.objects.filter(consent.dataset_user_filter_q(...)).
    """
    if not purposes:
        return Q(pk__in=[])
    now = timezone.now()
    q = Q()
    for purpose in purposes:
        q &= Q(
            consent_records__purpose=purpose,
            consent_records__status=ConsentStatus.GRANTED,
        ) & (
            Q(consent_records__expires_at__isnull=True)
            | Q(consent_records__expires_at__gt=now)
        )
    return q