import django_filters
from .models import Farm


class FarmFilter(django_filters.FilterSet):
    county = django_filters.CharFilter(lookup_expr='iexact')
    active = django_filters.BooleanFilter(field_name='is_active')

    class Meta:
        model = Farm
        fields = ['county', 'sub_county', 'is_active', 'primary_crop']