"""
High-level crop operations: get-or-create from slug, list active crops,
compute varieties and suitability. All read/write paths go through here
so crops.py stays the only place that touches the Crop table directly.
"""
from django.db import transaction
from django.db.models import Q

from .models import Crop


def get_or_create_crop(*, slug, defaults=None):
    """
    Idempotent. `defaults` may carry name/category/growing_days_*.
    """
    obj, _ = Crop.objects.get_or_create(slug=slug, defaults=defaults or {})
    return obj


def list_active(*, category=None, county=None, search=None):
    qs = Crop.objects.filter(is_active=True)
    if category:
        qs = qs.filter(category=category)
    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(slug__icontains=search))
    if county:
        # JSON contains isn't portable across DBs; do a Python-side filter.
        qs = [c for c in qs if not c.suitable_counties or county in c.suitable_counties]
    return qs


@transaction.atomic
def seed_staples():
    """
    Minimal idempotent seed: the crops the demo datasets expect.
    """
    staples = [
        ('maize', 'Maize', 'CEREAL', 90, 150, ['Hybrid 614', 'DK 8031']),
        ('beans', 'Beans', 'LEGUME', 60, 100, ['KK8', 'Rosecoco']),
        ('kale', 'Kale (Sukuma Wiki)', 'VEGETABLE', 45, 75, ['Thousand Headed']),
        ('potato', 'Irish Potato', 'TUBER', 75, 120, ['Shangi', 'Tigoni']),
        ('coffee', 'Coffee (Arabica)', 'CASH', 365, 365, ['SL28', 'Ruiru 11']),
        ('napier', 'Napier Grass', 'FODDER', 60, 90, []),
    ]
    for slug, name, cat, gmin, gmax, varieties in staples:
        Crop.objects.update_or_create(
            slug=slug,
            defaults={
                'name': name, 'category': cat,
                'growing_days_min': gmin, 'growing_days_max': gmax,
                'common_varieties': varieties,
                'is_active': True,
            },
        )