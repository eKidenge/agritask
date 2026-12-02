"""
Observation recording. One entry point so the QA and analytics paths
all see the same canonical records.
"""
from django.utils import timezone

from .models import Observation
from .locations import normalize_for_farmer


def record_observation(*, observation_type, reported_by=None, crop=None,
                       season=None, farm=None, severity='MODERATE',
                       description='', latitude=None, longitude=None,
                       attachments=None, meta=None, observed_at=None,
                       county=None, sub_county='', ward=''):
    """
    Create an Observation. If `farm` is None and county is provided,
    resolve to a Location and attach it.
    """
    location = None
    if farm is not None:
        location = normalize_for_farmer(
            farm.county, farm.sub_county, farm.ward,
        )
    elif county:
        location = normalize_for_farmer(county, sub_county, ward)

    return Observation.objects.create(
        observation_type=observation_type,
        severity=severity,
        crop=crop, season=season, location=location, farm=farm,
        reported_by=reported_by,
        observed_at=observed_at or timezone.now(),
        latitude=latitude, longitude=longitude,
        description=description,
        attachments=attachments or [],
        meta=meta or {},
    )


def recent_for_county(county, *, days=30, limit=100):
    from datetime import timedelta
    since = timezone.now() - timedelta(days=days)
    return (
        Observation.objects
        .filter(location__county__iexact=county, observed_at__gte=since)
        .order_by('-observed_at')[:limit]
    )