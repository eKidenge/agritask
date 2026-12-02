from rest_framework import serializers

from .models import Crop, Location, Season, Observation


class CropSerializer(serializers.ModelSerializer):
    class Meta:
        model = Crop
        fields = [
            'id', 'slug', 'name', 'scientific_name', 'category',
            'common_varieties', 'growing_days_min', 'growing_days_max',
            'suitable_counties', 'notes', 'is_active',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class LocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Location
        fields = [
            'id', 'county', 'sub_county', 'ward', 'county_code',
            'latitude', 'longitude', 'agro_ecological_zone',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class SeasonSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source='get_kind_display', read_only=True)

    class Meta:
        model = Season
        fields = [
            'id', 'name', 'kind', 'kind_display', 'starts_on', 'ends_on',
            'counties', 'is_active', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class ObservationSerializer(serializers.ModelSerializer):
    observation_type_display = serializers.CharField(
        source='get_observation_type_display', read_only=True,
    )
    severity_display = serializers.CharField(
        source='get_severity_display', read_only=True,
    )

    class Meta:
        model = Observation
        fields = [
            'id', 'observation_type', 'observation_type_display',
            'severity', 'severity_display',
            'crop', 'season', 'location', 'farm', 'reported_by',
            'observed_at', 'latitude', 'longitude',
            'description', 'attachments', 'meta',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'reported_by', 'created_at', 'updated_at']


class RecordObservationSerializer(serializers.Serializer):
    observation_type = serializers.ChoiceField(choices=Observation.Type.choices)
    severity = serializers.ChoiceField(
        choices=Observation.Severity.choices, default=Observation.Severity.MODERATE,
    )
    crop = serializers.UUIDField(required=False, allow_null=True)
    season = serializers.UUIDField(required=False, allow_null=True)
    farm = serializers.UUIDField(required=False, allow_null=True)
    county = serializers.CharField(required=False, allow_blank=True, default='')
    sub_county = serializers.CharField(required=False, allow_blank=True, default='')
    ward = serializers.CharField(required=False, allow_blank=True, default='')
    latitude = serializers.DecimalField(max_digits=10, decimal_places=7,
                                        required=False, allow_null=True)
    longitude = serializers.DecimalField(max_digits=10, decimal_places=7,
                                         required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True, default='')
    attachments = serializers.ListField(child=serializers.DictField(),
                                        required=False, default=list)
    meta = serializers.DictField(required=False, default=dict)
    observed_at = serializers.DateTimeField(required=False, allow_null=True)