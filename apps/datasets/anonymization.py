"""
Anonymization policies. Every export must pass through one of these.

  NONE            passthrough (only allowed for INTERNAL tier)
  PSEUDONYMIZE    replace direct identifiers with stable hashes.
                  Keeps cross-row linkage (user X is always hash(X)).
  STRIP_PII       drop identifiers entirely (no linkage).
  FULL            aggregate rollup; rows are counts, not individuals.

Deterministic hashing uses a per-dataset salt stored in settings
or a hash of the dataset slug. Never store raw PII downstream.
"""
import hashlib
import logging
import re

from django.conf import settings

logger = logging.getLogger(__name__)

# Columns that are *always* considered direct identifiers.
PHONE_KEYS = {'phone', 'phone_number', 'msisdn'}
EMAIL_KEYS = {'email', 'email_address'}
NAME_KEYS = {'full_name', 'first_name', 'last_name', 'name'}
ID_KEYS = {'user_id', 'worker_id', 'farmer_id', 'national_id'}
GPS_KEYS = {'latitude', 'longitude', 'gps_lat', 'gps_lng', 'lat', 'lng'}
FREE_TEXT_KEYS = {'notes', 'description', 'body'}

DIRECT_KEYS = PHONE_KEYS | EMAIL_KEYS | NAME_KEYS | ID_KEYS

# Very conservative free-text scrubber (phone-shaped + email-shaped runs).
_EMAIL_RE = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
_PHONE_RE = re.compile(r'\+?\d[\d\s\-]{8,14}\d')


def _salt_for(dataset_slug):
    base = getattr(settings, 'DATASET_HASH_SALT', '') or 'agritask'
    return f"{base}:{dataset_slug}"


def pseudonym(value, *, dataset_slug):
    if value is None or value == '':
        return value
    raw = f"{_salt_for(dataset_slug)}:{value}".encode('utf-8')
    return 'ps_' + hashlib.sha256(raw).hexdigest()[:24]


def _coarsen_gps(lat, lng, decimals=3):
    """
    3 decimal places ≈ ~111 m granularity. Good enough for
    agro-ecological analysis without pinpointing a farm.
    """
    try:
        return round(float(lat), decimals), round(float(lng), decimals)
    except (TypeError, ValueError):
        return None, None


def _scrub_free_text(text):
    if not text:
        return text
    t = _EMAIL_RE.sub('[email]', text)
    t = _PHONE_RE.sub('[phone]', t)
    return t


def apply_row(row, *, level, dataset_slug, policy=None):
    """
    Apply anonymization to a single dict row. Returns a new dict.
    `policy` can carry overrides:
        {'gps_decimals': 3, 'extra_drop': ['some_field']}
    """
    policy = policy or {}
    out = dict(row)

    if level == 'NONE':
        return out

    if level == 'PSEUDONYMIZE':
        for k in list(out.keys()):
            lk = k.lower()
            if lk in DIRECT_KEYS:
                out[k] = pseudonym(out[k], dataset_slug=dataset_slug)
            elif lk in GPS_KEYS:
                # handled as a pair below
                pass
            elif lk in FREE_TEXT_KEYS:
                out[k] = _scrub_free_text(out[k])
        # GPS pair coarsen
        lat_key = next((k for k in out if k.lower() in ('latitude', 'lat', 'gps_lat')), None)
        lng_key = next((k for k in out if k.lower() in ('longitude', 'lng', 'gps_lng')), None)
        if lat_key and lng_key:
            lat, lng = _coarsen_gps(out[lat_key], out[lng_key],
                                    decimals=policy.get('gps_decimals', 3))
            out[lat_key], out[lng_key] = lat, lng
        for k in policy.get('extra_drop', []):
            out.pop(k, None)
        return out

    if level == 'STRIP_PII':
        for k in list(out.keys()):
            lk = k.lower()
            if lk in DIRECT_KEYS:
                out.pop(k, None)
            elif lk in GPS_KEYS:
                out.pop(k, None)
            elif lk in FREE_TEXT_KEYS:
                out[k] = _scrub_free_text(out[k])
        for k in policy.get('extra_drop', []):
            out.pop(k, None)
        return out

    if level == 'FULL':
        # Caller is expected to pre-aggregate; still strip any identifiers
        # that slip through.
        for k in list(out.keys()):
            lk = k.lower()
            if lk in DIRECT_KEYS or lk in GPS_KEYS:
                out.pop(k, None)
        return out

    raise ValueError(f'unknown anonymization level: {level}')


def apply_rows(rows, *, level, dataset_slug, policy=None):
    return [apply_row(r, level=level, dataset_slug=dataset_slug, policy=policy)
            for r in rows]


def policy_is_allowed(level, access_tier):
    """
    Guardrail: PUBLIC releases must be at least STRIP_PII.
    PARTNER at least PSEUDONYMIZE.
    """
    order = {'NONE': 0, 'PSEUDONYMIZE': 1, 'STRIP_PII': 2, 'FULL': 3}
    minimum = {
        'INTERNAL': 0,
        'PARTNER': 1,
        'PUBLIC': 2,
    }[access_tier]
    return order[level] >= minimum