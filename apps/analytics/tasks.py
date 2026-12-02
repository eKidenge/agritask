"""
Cron-callable stubs (Celery-ready). All synchronous today.
"""
from django.utils import timezone

from . import services, reports


def rebuild_yesterday():
    today = timezone.localdate()
    return services.rebuild_day(today - timezone.timedelta(days=1)
                                if hasattr(timezone, 'timedelta')
                                else today)


def rebuild_today():
    return services.rebuild_day(timezone.localdate())


def refresh_snapshots():
    return services.refresh_all_snapshots()


def seed_reports():
    return reports.seed_default_reports()