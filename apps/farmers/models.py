"""
FarmerProfile 1:1 with User (auto-created by accounts signal).
Farm: physical parcel; owner FK, optional primary crop, lat/lng, geojson.
"""
from decimal import Decimal

from django.db import models

from apps.accounts.models import User
from apps.agriculture.models import Crop, Location
from apps.core.models import BaseModel


class FarmerProfile(BaseModel):
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='farmer_profile',
    )

    county = models.CharField(max_length=60, blank=True)
    sub_county = models.CharField(max_length=60, blank=True)
    ward = models.CharField(max_length=60, blank=True)
    location = models.ForeignKey(
        Location, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='farmer_profiles',
    )

    farming_experience_years = models.PositiveSmallIntegerField(default=0)
    primary_crops = models.JSONField(default=list, blank=True)
    total_land_acres = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal('0.00'),
    )

    is_verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        db_table = 'farmers_profile'
        indexes = [
            models.Index(fields=['county', 'sub_county']),
            models.Index(fields=['is_verified']),
        ]

    def __str__(self):
        return f'Farmer<{self.user_id} {self.county or "?"}>'


class Farm(BaseModel):
    owner = models.ForeignKey(
        FarmerProfile, on_delete=models.CASCADE, related_name='farms',
    )
    name = models.CharField(max_length=120)
    county = models.CharField(max_length=60)
    sub_county = models.CharField(max_length=60, blank=True)
    ward = models.CharField(max_length=60, blank=True)
    location = models.ForeignKey(
        Location, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='farms',
    )

    size_acres = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal('0.00'),
    )
    latitude = models.DecimalField(max_digits=10, decimal_places=7,
                                   null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7,
                                    null=True, blank=True)
    boundary_geojson = models.JSONField(default=dict, blank=True)

    primary_crop = models.ForeignKey(
        Crop, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='primary_farms',
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'farmers_farm'
        ordering = ['name']
        indexes = [models.Index(fields=['owner', 'is_active'])]

    def __str__(self):
        return f'Farm<{self.name} of {self.owner_id}>'