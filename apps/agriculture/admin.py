from django.contrib import admin
from .models import Crop, Location, Season, Observation


@admin.register(Crop)
class CropAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'category', 'growing_days_min',
                    'growing_days_max', 'is_active')
    list_filter = ('category', 'is_active')
    search_fields = ('name', 'slug', 'scientific_name')
    prepopulated_fields = {'slug': ('name',)}
    readonly_fields = ('id', 'created_at', 'updated_at')


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ('county', 'sub_county', 'ward', 'county_code',
                    'agro_ecological_zone')
    list_filter = ('county',)
    search_fields = ('county', 'sub_county', 'ward')


@admin.register(Season)
class SeasonAdmin(admin.ModelAdmin):
    list_display = ('name', 'kind', 'starts_on', 'ends_on', 'is_active')
    list_filter = ('kind', 'is_active')


@admin.register(Observation)
class ObservationAdmin(admin.ModelAdmin):
    list_display = ('observation_type', 'severity', 'crop', 'location',
                    'reported_by', 'observed_at')
    list_filter = ('observation_type', 'severity', 'crop')
    search_fields = ('description', 'location__county')
    readonly_fields = ('id', 'created_at', 'updated_at')
    date_hierarchy = 'observed_at'