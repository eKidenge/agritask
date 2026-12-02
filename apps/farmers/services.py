"""
Farmer-side domain operations. All writes go through here so any
Location-resolution or verification side effects stay consistent.
"""
from django.db import transaction

from apps.agriculture.locations import normalize_for_farmer
from apps.agriculture.models import Crop

from .models import FarmerProfile, Farm


def get_or_create_profile(user):
    profile, _ = FarmerProfile.objects.get_or_create(user=user)
    return profile


@transaction.atomic
def create_farm(*, profile, name, county, sub_county='', ward='',
                size_acres=0, latitude=None, longitude=None,
                boundary_geojson=None, primary_crop_id=None):
    location = normalize_for_farmer(county, sub_county, ward)
    crop = None
    if primary_crop_id:
        crop = Crop.objects.filter(pk=primary_crop_id).first()

    return Farm.objects.create(
        owner=profile, name=name,
        county=county, sub_county=sub_county, ward=ward,
        location=location,
        size_acres=size_acres,
        latitude=latitude, longitude=longitude,
        boundary_geojson=boundary_geojson or {},
        primary_crop=crop,
    )


@transaction.atomic
def update_profile(profile, data):
    for field, value in data.items():
        if hasattr(profile, field):
            setattr(profile, field, value)
    if profile.county:
        profile.location = normalize_for_farmer(
            profile.county, profile.sub_county, profile.ward,
        )
    profile.save()
    return profile


@transaction.atomic
def mark_verified(profile, *, verified=True):
    from django.utils import timezone
    profile.is_verified = verified
    profile.verified_at = timezone.now() if verified else None
    profile.save(update_fields=['is_verified', 'verified_at'])
    return profile