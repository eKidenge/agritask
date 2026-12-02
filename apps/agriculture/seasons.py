"""
Season helpers. Seeds the current-year long/short rains windows so
farmers can attach observations to a standard, filterable season.
"""
from datetime import date

from .models import Season


def current_season(today=None):
    today = today or date.today()
    return (
        Season.objects
        .filter(starts_on__lte=today, ends_on__gte=today, is_active=True)
        .order_by('-starts_on')
        .first()
    )


def seed_kenya_2026():
    data = [
        ('Long Rains 2026', 'LR', date(2026, 3, 15), date(2026, 6, 30),
         ['Kiambu', 'Nakuru', 'Uasin Gishu', 'Meru', 'Nyeri']),
        ('Short Rains 2026', 'SR', date(2026, 10, 15), date(2027, 1, 15),
         ['Nairobi', 'Machakos', 'Kajiado', 'Meru', 'Embu']),
    ]
    for name, kind, start, end, counties in data:
        Season.objects.update_or_create(
            name=name, starts_on=start,
            defaults={'kind': kind, 'ends_on': end, 'counties': counties,
                      'is_active': True},
        )