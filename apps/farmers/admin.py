from django.contrib import admin
from django.utils.html import format_html

from .models import FarmerProfile, Farm


@admin.register(FarmerProfile)
class FarmerProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'county', 'sub_county',
                    'farming_experience_years', 'verified_badge', 'created_at')
    list_filter = ('is_verified', 'county')
    search_fields = ('user__phone', 'user__full_name', 'county', 'sub_county')
    readonly_fields = ('id', 'created_at', 'updated_at', 'verified_at')
    list_select_related = ('user',)

    def verified_badge(self, obj):
        color = '#16a34a' if obj.is_verified else '#9ca3af'
        label = 'Verified' if obj.is_verified else 'Unverified'
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:10px;font-size:11px;">{}</span>', color, label,
        )
    verified_badge.short_description = 'Status'


@admin.register(Farm)
class FarmAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'county', 'sub_county', 'size_acres',
                    'primary_crop', 'is_active')
    list_filter = ('county', 'is_active', 'primary_crop')
    search_fields = ('name', 'owner__user__phone', 'county')
    list_select_related = ('owner__user', 'primary_crop')
    readonly_fields = ('id', 'created_at', 'updated_at')