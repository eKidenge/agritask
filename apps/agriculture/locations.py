"""
Location lookup helpers. Keeps Location rows normalized so farms and
observations can join against stable county/sub-county/ward triples
regardless of how a farmer types them.
"""
from django.db import transaction

from .models import Location


def get_or_create_location(*, county, sub_county='', ward='',
                           county_code='', defaults=None):
    county = (county or '').strip()
    sub_county = (sub_county or '').strip()
    ward = (ward or '').strip()
    if not county:
        return None
    obj, _ = Location.objects.get_or_create(
        county=county, sub_county=sub_county, ward=ward,
        defaults={
            'county_code': county_code,
            **(defaults or {}),
        },
    )
    return obj


def find_by_county(county):
    return Location.objects.filter(county__iexact=county)


def normalize_for_farmer(county, sub_county='', ward=''):
    """
    Best-effort resolution from free-text fields farmers type.
    """
    if not county:
        return None
    qs = Location.objects.filter(county__iexact=county)
    if sub_county:
        qs = qs.filter(sub_county__iexact=sub_county)
    if ward:
        qs = qs.filter(ward__iexact=ward)
    return qs.first()


@transaction.atomic
def seed_common_counties():
    counties = [
        ('Nairobi', '001', -1.286389, 36.817223),
        ('Kiambu', '022', -1.171389, 36.835556),
        ('Nakuru', '032', -0.303099, 36.080025),
        ('Kisumu', '042', -0.091702, 34.768017),
        ('Uasin Gishu', '040', 0.514277, 35.269779),
        ('Meru', '012', 0.050000, 37.650000),
        ('Machakos', '016', -1.517684, 37.263416),
    ]
    for county, code, lat, lng in counties:
        Location.objects.get_or_create(
            county=county, sub_county='', ward='',
            defaults={'county_code': code, 'latitude': lat, 'longitude': lng},
        )