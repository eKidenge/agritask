from rest_framework import serializers

from .models import FarmerProfile, Farm


class FarmSerializer(serializers.ModelSerializer):
    primary_crop_name = serializers.CharField(
        source='primary_crop.name', read_only=True, default='',
    )

    class Meta:
        model = Farm
        fields = [
            'id', 'owner', 'name', 'county', 'sub_county', 'ward',
            'location', 'size_acres', 'latitude', 'longitude',
            'boundary_geojson', 'primary_crop', 'primary_crop_name',
            'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'owner', 'created_at', 'updated_at']


class FarmerProfileSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source='user.phone', read_only=True)
    full_name = serializers.CharField(source='user.full_name', read_only=True)
    farm_count = serializers.SerializerMethodField()

    class Meta:
        model = FarmerProfile
        fields = [
            'id', 'user', 'phone', 'full_name',
            'county', 'sub_county', 'ward', 'location',
            'farming_experience_years', 'primary_crops', 'total_land_acres',
            'is_verified', 'verified_at', 'notes',
            'farm_count', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'user', 'is_verified', 'verified_at',
                            'created_at', 'updated_at']

    def get_farm_count(self, obj):
        return obj.farms.filter(is_active=True).count()


class FarmCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    county = serializers.CharField(max_length=60)
    sub_county = serializers.CharField(max_length=60, allow_blank=True, default='')
    ward = serializers.CharField(max_length=60, allow_blank=True, default='')
    size_acres = serializers.DecimalField(max_digits=10, decimal_places=2, default=0)
    latitude = serializers.DecimalField(max_digits=10, decimal_places=7,
                                        required=False, allow_null=True)
    longitude = serializers.DecimalField(max_digits=10, decimal_places=7,
                                         required=False, allow_null=True)
    boundary_geojson = serializers.DictField(required=False, default=dict)
    primary_crop = serializers.UUIDField(required=False, allow_null=True)